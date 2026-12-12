"""Terminal-level RC reduction and the 1-Cg + K-CC + pin-R synthesis."""

import re
from dataclasses import dataclass, field
from typing import List

from ..parasitics.model import DspfPin
from . import linalg

MAX_DENSE_NODES = 600


class TooLarge(ValueError):
    pass


class UnsafeNet(ValueError):
    """A net that reduction cannot represent faithfully; keep it as-is."""


@dataclass
class NetReduction:
    name: str
    star: str
    terminals: List[str]
    branch_r: List[float]
    c_ground: float
    total_c: float
    r_path: float
    r_matrix: List[List[float]]
    c_matrix: List[List[float]]
    external_caps: List[tuple]
    pins: List[tuple] = field(default_factory=list)
    couplings: List[tuple] = field(default_factory=list)
    warnings: List[str] = field(default_factory=list)
    r_error: float = 0.0
    reduced_nodes: int = 1
    aliases: List[tuple] = field(default_factory=list)
    topology: str = "star"
    r_edges: List[tuple] = field(default_factory=list)
    c_nodes: dict = field(default_factory=dict)
    source_nodes: int = 0
    source_r: int = 0
    source_c: int = 0
    source_c_total: float = 0.0
    source_r_path: float = 0.0
    source_rc: float = 0.0
    # "measured": r_error comes from a terminal-R comparison; "claimed": the
    # algorithm preserves the terminal DC matrix by construction (TICER) and
    # no independent error was computed.
    r_error_kind: str = "measured"
    preprocess: dict = field(default_factory=dict)
    boundary_caps: List[tuple] = field(default_factory=list)

    def as_dict(self):
        return {
            "name": self.name,
            "star": self.star,
            "terminals": self.terminals,
            "aliases": [{"node": a, "rep": b} for a, b in self.aliases],
            "branch_r": self.branch_r,
            "c_ground": self.c_ground,
            "total_c": self.total_c,
            "r_path": self.r_path,
            "r_error": self.r_error,
            "r_error_kind": self.r_error_kind,
            "preprocess": self.preprocess,
            "external_caps": [
                {"node": a, "other": b, "c": c} for a, b, c in self.external_caps
            ],
            "couplings": [
                {"other": other, "c": c} for other, c in self.couplings
            ],
            "boundary_caps": [
                {"node": a, "remote_node": b, "c": c, "other": other}
                for a, b, c, other in self.boundary_caps
            ],
            "topology": self.topology,
            "r_edges": [{"a": a, "b": b, "r": r} for a, b, r in self.r_edges],
            "c_nodes": self.c_nodes,
            "reduced_nodes": self.reduced_nodes,
            "reduced_r": (len(self.r_edges) if self.r_edges
                          else len(self.branch_r)),
            "reduced_c": len(self.c_nodes) + len(self.couplings),
            "source_nodes": self.source_nodes,
            "source_r": self.source_r,
            "source_c": self.source_c,
            "source_c_total": self.source_c_total,
            "source_r_path": self.source_r_path,
            "source_rc": self.source_rc,
            "pins": [{"node": p.node, "instance": p.instance, "pin": p.pin,
                      "x": p.x, "y": p.y} for p in self.pins],
            "warnings": self.warnings,
        }

    @classmethod
    def from_dict(cls, data):
        """Rebuild a reduction from its persisted ``as_dict`` form."""
        pins = []
        for pin in data.get("pins") or []:
            pins.append(DspfPin(node=pin.get("node", ""),
                                instance=pin.get("instance", ""),
                                pin=pin.get("pin", ""),
                                x=pin.get("x"), y=pin.get("y")))
        return cls(
            name=data["name"], star=data["star"],
            terminals=list(data.get("terminals") or []),
            branch_r=[float(v) for v in data.get("branch_r") or []],
            c_ground=float(data.get("c_ground") or 0.0),
            total_c=float(data.get("total_c") or 0.0),
            r_path=float(data.get("r_path") or 0.0),
            r_matrix=data.get("r_matrix") or [],
            c_matrix=data.get("c_matrix") or [],
            external_caps=[(v["node"], v["other"], float(v["c"]))
                           for v in data.get("external_caps") or []],
            pins=pins,
            couplings=[(v["other"], float(v["c"]))
                       for v in data.get("couplings") or []],
            warnings=list(data.get("warnings") or []),
            r_error=float(data.get("r_error") or 0.0),
            reduced_nodes=int(data.get("reduced_nodes") or 1),
            aliases=[(v["node"], v["rep"]) for v in data.get("aliases") or []],
            topology=data.get("topology") or "star",
            r_edges=[(v["a"], v["b"], float(v["r"]))
                     for v in data.get("r_edges") or []],
            c_nodes={k: float(v) for k, v in (data.get("c_nodes") or {}).items()},
            source_nodes=int(data.get("source_nodes") or 0),
            source_r=int(data.get("source_r") or 0),
            source_c=int(data.get("source_c") or 0),
            source_c_total=float(data.get("source_c_total") or 0.0),
            source_r_path=float(data.get("source_r_path") or 0.0),
            source_rc=float(data.get("source_rc") or 0.0),
            r_error_kind=data.get("r_error_kind") or "measured",
            preprocess=dict(data.get("preprocess") or {}),
            boundary_caps=[(v["node"], v["remote_node"], float(v["c"]), v["other"])
                           for v in data.get("boundary_caps") or []],
        )


def _star_name(net_name):
    safe = re.sub(r"[^A-Za-z0-9_.$]", "_", net_name or "net")
    return "RC_%s_STAR" % safe


def _sub(a, b):
    return [[x - y for x, y in zip(ra, rb)] for ra, rb in zip(a, b)]


def _schur(g, c, terminal_idx):
    t = len(terminal_idx)
    internal = [i for i in range(len(g)) if i not in set(terminal_idx)]
    tt = [[g[i][j] for j in terminal_idx] for i in terminal_idx]
    ct = [[c[i][j] for j in terminal_idx] for i in terminal_idx]
    if not internal:
        return tt, ct

    g_ii = [[g[i][j] for j in internal] for i in internal]
    g_it = [[g[i][j] for j in terminal_idx] for i in internal]
    g_ti = linalg.transpose(g_it)
    c_ii = [[c[i][j] for j in internal] for i in internal]
    c_it = [[c[i][j] for j in terminal_idx] for i in internal]
    c_ti = linalg.transpose(c_it)

    x = linalg.solve_regularized(g_ii, g_it)
    g_eff = _sub(tt, linalg.matmul(g_ti, x))
    c_eff = _sub(_sub(ct, linalg.matmul(c_ti, x)),
                 linalg.matmul(linalg.transpose(x), c_it))
    c_eff = [[c_eff[i][j] + v for j, v in enumerate(row)]
             for i, row in enumerate(linalg.matmul(
                 linalg.matmul(linalg.transpose(x), c_ii), x))]
    # numerical symmetrization
    for i in range(t):
        for j in range(i + 1, t):
            value = 0.5 * (g_eff[i][j] + g_eff[j][i])
            g_eff[i][j] = g_eff[j][i] = value
            value = 0.5 * (c_eff[i][j] + c_eff[j][i])
            c_eff[i][j] = c_eff[j][i] = value
    return g_eff, c_eff


def _group_terminals(r_matrix, names, rel_tol=1e-4):
    """Merge terminals that are effectively shorted (R_ij ~ 0).

    A five-pin net often contains two pairs of pins tied by a 0.01 ohm
    extraction artifact.  A star cannot represent a zero-resistance pair
    while both pins also have a finite path to the hub, so those pins are
    grouped before the least-squares fit.
    """
    t = len(names)
    parent = list(range(t))

    def find(i):
        while parent[i] != i:
            parent[i] = parent[parent[i]]
            i = parent[i]
        return i

    max_r = max((abs(r_matrix[i][j]) for i in range(t) for j in range(i + 1, t)),
                default=0.0)
    tol = max(1e-9, rel_tol * max_r)
    for i in range(t):
        for j in range(i + 1, t):
            if abs(r_matrix[i][j]) <= tol:
                parent[find(i)] = find(j)

    groups = {}
    for i in range(t):
        groups.setdefault(find(i), []).append(i)
    reps = []
    aliases = []
    group_r = []
    group_index = {}
    for root in sorted(groups):
        members = groups[root]
        rep_idx = members[0]
        reps.append(names[rep_idx])
        group_index[rep_idx] = len(group_r)
        for idx in members[1:]:
            aliases.append((names[idx], names[rep_idx]))
    for i_rep in reps:
        src = names.index(i_rep)
        row = []
        for j_rep in reps:
            dst = names.index(j_rep)
            row.append(max(0.0, 0.5 * (r_matrix[src][dst] + r_matrix[dst][src])))
        group_r.append(row)
    return reps, aliases, group_r


def _star_resistances(r_matrix):
    """Least-squares branch resistances for a star at the net center."""
    t = len(r_matrix)
    if t <= 1:
        return [0.0] * t
    if t == 2:
        r = max(0.0, 0.5 * max(r_matrix[0][1], r_matrix[1][0]))
        return [r, r]

    rows = []
    targets = []
    for i in range(t):
        for j in range(i + 1, t):
            row = [0.0] * t
            row[i] = 1.0
            row[j] = 1.0
            rows.append(row)
            targets.append(max(0.0, 0.5 * (r_matrix[i][j] + r_matrix[j][i])))
    normal = linalg.matmul(linalg.transpose(rows), rows)
    rhs = linalg.matmul(linalg.transpose(rows), [[v] for v in targets])
    return _solve_nonnegative(normal, rhs, t)


def _solve_nonnegative(normal, rhs, size):
    active = list(range(size))
    values = [0.0] * size
    for _ in range(4):
        if not active:
            break
        sub = [[normal[i][j] for j in active] for i in active]
        sub_rhs = [[rhs[i][0]] for i in active]
        try:
            sol = linalg.solve_regularized(sub, sub_rhs)
        except Exception:
            break
        candidate = [row[0] for row in sol]
        negative = [active[k] for k, value in enumerate(candidate)
                    if value < -1e-12]
        for k, idx in enumerate(active):
            values[idx] = max(0.0, candidate[k])
        if not negative:
            return values
        # Drop the worst negative coordinate and resolve the remaining ones.
        active = [idx for idx in active if idx not in set(negative)]
    return [max(0.0, value) for value in values]


def _node_elmore(graph, c_diag, total_c):
    g = graph.g_matrix()
    caps = {i: c_diag[i] for i in range(len(c_diag))}
    return linalg.elmore_resistance(g, caps, total_c)


MAX_TREE_TERMINALS = 4000
KSTAR_PINS_PER_HUB = 8
KSTAR_MAX_HUBS = 16

ALGORITHMS = ("auto", "star", "tree", "kstar", "ticer_sparse", "ticer")
GROUND_MODES = ("rc", "rc_sparse", "ideal")


def _terminal_model(graph):
    """Dense Schur model shared by the star, tree and k-star syntheses."""
    c = graph.c_matrix()
    total_c = graph.source_total_c
    if total_c <= 0:
        total_c = sum(sum(row) for row in c)
    external_total = sum(v for _, _, v in graph.external_caps)
    local_total = max(0.0, total_c - external_total)
    idx = [graph.index[name] for name in graph.terminals]
    g_eff, c_eff = _schur(graph.g_matrix(), c, idx)
    r_matrix = linalg.effective_resistance_matrix(g_eff, len(idx))
    reps, aliases, group_r = _group_terminals(r_matrix, list(graph.terminals))
    return {
        "total_c": total_c,
        "local_total": local_total,
        "c_eff": c_eff,
        "reps": reps,
        "aliases": aliases,
        "group_r": group_r,
    }


def _tree_error(edges, group_r, reps, limit=400):
    """Worst relative error of tree path R against the effective R matrix.

    The denominator is floored at 1 % of the largest terminal-to-terminal R,
    so a near-zero extraction artifact does not inflate the error to 1000 %.
    """
    n = len(reps)
    if n <= 1:
        return 0.0
    floor = 0.01 * max((group_r[i][j] for i in range(n)
                        for j in range(i + 1, n)), default=0.0)
    if n > limit:
        sample = [0] + list(range(1, n, max(1, n // limit)))[:limit]
    else:
        sample = list(range(n))
    adj = {name: [] for name in reps}
    for a, b, r in edges:
        if a in adj and b in adj:
            adj[a].append((b, r))
            adj[b].append((a, r))
    worst = 0.0
    for src in sample:
        dist = {reps[src]: 0.0}
        stack = [reps[src]]
        while stack:
            node = stack.pop()
            for nxt, r in adj.get(node, []):
                if nxt not in dist:
                    dist[nxt] = dist[node] + r
                    stack.append(nxt)
        for dst in range(n):
            target = group_r[src][dst]
            if target <= 1e-12 or reps[dst] not in dist:
                continue
            worst = max(worst, abs(dist[reps[dst]] - target)
                        / max(target, floor, 1e-12))
    return worst


def _scale_tree(edges, group_r, reps, limit=200):
    """Least-squares global scale that makes tree paths match pairwise R."""
    n = len(reps)
    if n <= 1 or not edges:
        return edges
    if n > limit:
        sample = [0] + list(range(1, n, max(1, n // limit)))[:limit]
    else:
        sample = list(range(n))
    adj = {name: [] for name in reps}
    for a, b, r in edges:
        if a in adj and b in adj:
            adj[a].append((b, r))
            adj[b].append((a, r))
    numerator = denominator = 0.0
    for src in sample:
        dist = {reps[src]: 0.0}
        stack = [reps[src]]
        while stack:
            node = stack.pop()
            for nxt, r in adj.get(node, []):
                if nxt not in dist:
                    dist[nxt] = dist[node] + r
                    stack.append(nxt)
        for dst in range(n):
            if reps[dst] not in dist:
                continue
            path_r = dist[reps[dst]]
            target = group_r[src][dst]
            if path_r <= 1e-12 or target <= 1e-12:
                continue
            numerator += path_r * target
            denominator += path_r * path_r
    if denominator <= 0:
        return edges
    scale = min(20.0, max(0.05, numerator / denominator))
    return [(a, b, max(0.001, r * scale)) for a, b, r in edges]


def _mst_edges(names, resistances):
    """Prim MST over ``names`` using a pairwise resistance matrix."""
    n = len(names)
    if n <= 1:
        return []
    inside = {0}
    edges = []
    while len(inside) < n:
        best = None
        for i in inside:
            for j in range(n):
                if j in inside:
                    continue
                r = resistances[i][j]
                if best is None or r < best[2]:
                    best = (i, j, r)
        i, j, r = best
        edges.append((names[i], names[j], max(0.001, r)))
        inside.add(j)
    return edges



def _tree_reduction(graph, model):
    """Terminal-to-terminal tree; R count is pins - 1 plus one C tie."""
    reps = model["reps"]
    group_r = model["group_r"]
    total_c = model["total_c"]
    local_total = model["local_total"]
    star = _star_name(graph.name)
    tree = _scale_tree(_mst_edges(reps, group_r), group_r, reps)
    edges = list(tree) + [(reps[0], star, 0.001)]
    r_path = max((group_r[i][j] for i in range(len(reps))
                  for j in range(i + 1, len(reps))), default=0.0)
    return NetReduction(
        name=graph.name, star=star, terminals=list(reps),
        branch_r=[], c_ground=local_total, total_c=total_c,
        r_path=r_path, r_matrix=group_r, c_matrix=model["c_eff"],
        external_caps=list(graph.external_caps), pins=list(graph.pins),
        warnings=list(graph.warnings),
        r_error=_tree_error(tree, group_r, reps),
        reduced_nodes=len(reps) + 1, aliases=list(model["aliases"]),
        topology="tree", r_edges=edges,
        c_nodes={star: local_total} if local_total > 0 else {},
    )


def _kstar_reduction(graph, model):
    """Cluster terminals into a few stars joined by a hub backbone."""
    reps = model["reps"]
    group_r = model["group_r"]
    t = len(reps)
    total_c = model["total_c"]
    local_total = model["local_total"]
    star = _star_name(graph.name)
    hubs = max(2, min(KSTAR_MAX_HUBS,
                      (t + KSTAR_PINS_PER_HUB - 1) // KSTAR_PINS_PER_HUB))
    hubs = min(hubs, t)
    # Farthest-point sampling gives well-spread hubs without coordinates.
    centers = [0]
    while len(centers) < hubs:
        best = max((i for i in range(t) if i not in centers),
                   key=lambda i: min(group_r[i][c] for c in centers))
        centers.append(best)
    assign = {i: min(centers, key=lambda c: group_r[i][c]) for i in range(t)}
    edges = []
    for center in centers:
        members = [i for i in range(t) if assign[i] == center and i != center]
        if not members:
            continue
        sub = [[group_r[i][j] for j in members] for i in members]
        branches = _star_resistances(sub)
        for k, idx in enumerate(members):
            edges.append((reps[idx], reps[center], max(0.001, branches[k])))
    edges.extend(_mst_edges([reps[c] for c in centers], group_r))
    edges = _scale_tree(edges, group_r, reps)
    edges.append((reps[0], star, 0.001))
    r_path = max((group_r[i][j] for i in range(t) for j in range(i + 1, t)),
                 default=0.0)
    return NetReduction(
        name=graph.name, star=star, terminals=list(reps),
        branch_r=[], c_ground=local_total, total_c=total_c,
        r_path=r_path, r_matrix=group_r, c_matrix=model["c_eff"],
        external_caps=list(graph.external_caps), pins=list(graph.pins),
        warnings=list(graph.warnings) + [
            "k-star: %d hubs for %d pins" % (len(centers), t)],
        r_error=_tree_error(edges[:-1], group_r, reps),
        reduced_nodes=t + len(centers) + 1,
        aliases=list(model["aliases"]), topology="kstar", r_edges=edges,
        c_nodes={star: local_total} if local_total > 0 else {},
    )


def _ideal_ground(graph):
    """Tie every pin to one net star through 1 mohm; keep the lumped C."""
    terminals = list(graph.terminals)
    if not terminals:
        return None
    c = graph.c_matrix()
    total_c = graph.source_total_c
    if total_c <= 0:
        total_c = sum(sum(row) for row in c)
    external_total = sum(v for _, _, v in graph.external_caps)
    local_total = max(0.0, total_c - external_total)
    star = _star_name(graph.name)
    return NetReduction(
        name=graph.name, star=star, terminals=terminals,
        branch_r=[], c_ground=local_total, total_c=total_c,
        r_path=0.0, r_matrix=[[0.0] * len(terminals) for _ in terminals],
        c_matrix=[], external_caps=list(graph.external_caps),
        pins=list(graph.pins),
        warnings=list(graph.warnings) + ["ideal ground: no RC network"],
        reduced_nodes=len(terminals) + 1, topology="ideal",
        r_edges=[(term, star, 0.001) for term in terminals],
        c_nodes={star: local_total} if local_total > 0 else {},
    )


def _auto_algorithm(graph, max_nodes):
    """Conservative default: small nets star, medium nets TICER-sparse,
    many-pin nets a tree with a measured-error fallback."""
    nodes = len(graph.nodes)
    pins = len(graph.terminals)
    if nodes > max_nodes:
        return "ticer_sparse"
    if pins <= 8:
        return "star"
    if pins <= 32:
        return "ticer_sparse"
    return "tree"


def reduce_graph(graph, kcc=3, max_nodes=MAX_DENSE_NODES, max_r_error=0.25,
                 tick=None, algorithm="auto", ground_mode="rc", is_ground=False,
                 negative_policy="skip", ticer_degree=0):
    """Reduce one net using the selected synthesis algorithm."""
    if is_ground:
        if ground_mode == "ideal":
            return _ideal_ground(graph)
    if graph.negative_r and negative_policy == "skip":
        # graph.build drops r <= 0, so a net with negative resistors is no
        # longer the net that Calibre wrote.  Keep the source net unreduced.
        raise UnsafeNet(
            "%s has %d negative resistor(s); kept unreduced" % (
                graph.name, graph.negative_r))
    if is_ground:
        if ground_mode == "rc_sparse":
            if len(graph.nodes) > max_nodes:
                from . import ticer
                return ticer.reduce_ticer(graph, tick=tick, max_degree=ticer_degree)
            return _tree_reduction(graph, _terminal_model(graph))
        return _reduce_legacy(graph, kcc=kcc, max_nodes=max_nodes,
                              max_r_error=max_r_error, tick=tick,
                              ticer_degree=ticer_degree)
    if graph.negative_r and negative_policy == "signed":
        # Kron elimination with signed conductances: the terminal DC matrix is
        # preserved for a net Calibre wrote with negative resistors, instead of
        # keeping the whole net unreduced.
        from . import ticer
        return ticer.reduce_ticer(graph, tick=tick, max_degree=ticer_degree,
                                  signed=True)
    auto = algorithm == "auto"
    if auto:
        algorithm = _auto_algorithm(graph, max_nodes)
    if algorithm == "star":
        return _reduce_legacy(graph, kcc=kcc, max_nodes=max_nodes,
                              max_r_error=max_r_error, tick=tick,
                              ticer_degree=ticer_degree)
    if algorithm == "ticer_sparse":
        from . import ticer
        return ticer.reduce_ticer(graph, tick=tick, max_degree=ticer_degree)
    if len(graph.nodes) > max_nodes:
        from . import ticer
        return ticer.reduce_ticer(graph, tick=tick, max_degree=ticer_degree)
    model = _terminal_model(graph)
    if not model["reps"]:
        return None
    if algorithm == "tree":
        result = _tree_reduction(graph, model)
        if auto and result.r_error > 0.5:
            from . import ticer
            return ticer.reduce_ticer(graph, tick=tick, max_degree=ticer_degree)
        return result
    if algorithm == "kstar":
        return _kstar_reduction(graph, model)
    return _reduce_legacy(graph, kcc=kcc, max_nodes=max_nodes,
                          max_r_error=max_r_error, tick=tick,
                          ticer_degree=ticer_degree)


def _reduce_legacy(graph, kcc=3, max_nodes=MAX_DENSE_NODES, max_r_error=0.25,
                   tick=None, ticer_degree=0):
    """Reduce one net; returns ``None`` when there is nothing to do."""
    t = len(graph.terminals)
    n = len(graph.nodes)
    warnings = list(graph.warnings)
    if n == 0:
        return None
    if n > max_nodes:
        from . import ticer
        return ticer.reduce_ticer(graph, tick=tick, max_degree=ticer_degree)
    if t == 0:
        warnings.append("no terminals")
        return None

    c = graph.c_matrix()
    total_c = graph.source_total_c
    if total_c <= 0:
        total_c = sum(sum(row) for row in c)
    if total_c <= 0:
        warnings.append("no capacitance")
        return None
    external_total = sum(v for _, _, v in graph.external_caps)
    local_total = max(0.0, total_c - external_total)

    terminal_idx = [graph.index[name] for name in graph.terminals]
    star = _star_name(graph.name)
    if t == 1:
        c_diag = [sum(row) for row in c]
        r_eq = _node_elmore(graph, c_diag, total_c)
        return NetReduction(
            name=graph.name, star=star, terminals=list(graph.terminals),
            branch_r=[max(0.0, r_eq)], c_ground=local_total, total_c=total_c,
            r_path=max(0.0, r_eq), r_matrix=[[0.0]], c_matrix=[[local_total]],
            external_caps=list(graph.external_caps), pins=list(graph.pins),
            warnings=warnings, reduced_nodes=1, topology="single",
            r_edges=[(graph.terminals[0], star, max(0.0, r_eq))],
            c_nodes={star: local_total} if local_total > 0 else {},
        )

    g_eff, c_eff = _schur(graph.g_matrix(), c, terminal_idx)
    r_matrix = linalg.effective_resistance_matrix(g_eff, t)
    reps, aliases, group_r = _group_terminals(r_matrix, list(graph.terminals))
    groups = len(reps)
    if groups == 1:
        # Every pin collapsed to one electrical node; use the single-pin model.
        r_eq = _node_elmore(graph, [sum(row) for row in c], total_c)
        return NetReduction(
            name=graph.name, star=star, terminals=reps,
            branch_r=[max(0.0, r_eq)], aliases=aliases,
            c_ground=local_total, total_c=total_c, r_path=max(0.0, r_eq),
            r_matrix=[[0.0]], c_matrix=[[local_total]],
            external_caps=list(graph.external_caps), pins=list(graph.pins),
            warnings=warnings, reduced_nodes=1 + groups, topology="single",
            r_edges=[(reps[0], star, max(0.0, r_eq))] if reps else [],
            c_nodes={star: local_total} if local_total > 0 else {},
        )
    branches = _star_resistances(group_r)
    worst = 0.0
    for i in range(groups):
        for j in range(i + 1, groups):
            target = max(group_r[i][j], 1e-12)
            worst = max(worst, abs(branches[i] + branches[j] - group_r[i][j]) / target)
    if worst > max_r_error:
        from . import ticer
        try:
            return ticer.reduce_ticer(graph, tick=tick, max_degree=ticer_degree)
        except Exception:
            warnings.append("star R mismatch %.0f%%; TICER fallback failed" %
                            (worst * 100.0))
    c_ground = local_total
    if c_ground < 0:
        warnings.append("negative total capacitance; clamped")
        c_ground = 0.0
    r_path = 0.0
    for i in range(groups):
        for j in range(i + 1, groups):
            r_path = max(r_path, group_r[i][j])
    return NetReduction(
        name=graph.name, star=star, terminals=reps,
        branch_r=branches, aliases=aliases, c_ground=c_ground,
        total_c=total_c, r_path=r_path, r_matrix=group_r, c_matrix=c_eff,
        external_caps=list(graph.external_caps), pins=list(graph.pins),
        warnings=warnings, r_error=worst, reduced_nodes=1 + groups,
        topology="star",
        # Keep zero-length branches: a pin sitting at the star centre gets a
        # 0 ohm branch, and dropping it would leave that pin floating.
        r_edges=[(term, star, branch) for term, branch in zip(reps, branches)],
        c_nodes={star: c_ground} if c_ground > 0 else {},
    )
