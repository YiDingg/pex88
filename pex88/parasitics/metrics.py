"""Net-level metrics, coupling aggregation and RC topology helpers.

This module is pure: it reads a :class:`ParsedDspf` and returns JSON-safe
dicts.  Keeping it separate from the file reader makes the metric definitions
easy to test with tiny hand-built nets.
"""

import heapq
import math

GROUND_NAMES = {"0", "vss", "gnd", "ground", "vsub"}


def resolve_net(parsed, node):
    if not node:
        return ""
    if node in parsed.node_net:
        return parsed.node_net[node]
    if node in parsed.nets:
        return node
    prefix = node.split(":", 1)[0]
    if prefix in parsed.nets:
        return prefix
    return ""


def is_ground(parsed, node):
    if not node:
        return False
    ground = (parsed.meta.ground_net or "").strip()
    if ground and (node == ground or resolve_net(parsed, node) == ground):
        return True
    return node.lower() in GROUND_NAMES


def _split_caps(parsed, net):
    """Return (ground farads, coupling farads, coupling partner records)."""
    ground = 0.0
    coupling = 0.0
    partners = []
    for a, b, value, kind in net.capacitors:
        if b is None or kind == "ground" or is_ground(parsed, b):
            ground += value
            continue
        partner = resolve_net(parsed, b)
        if partner and partner != net.name and not is_ground(parsed, partner):
            coupling += value
            partners.append((partner, value, a, b))
        else:
            # A coupling cap to an unresolved node is still coupling: the
            # extractor saw two signal nodes even if our node map is sparse.
            coupling += value
            if partner and partner != net.name:
                partners.append((partner, value, a, b))
    return ground, coupling, partners


def _adjacency(net):
    graph = {}
    for a, b, r in net.resistors:
        if r <= 0:
            continue
        graph.setdefault(a, []).append((b, r))
        graph.setdefault(b, []).append((a, r))
    return graph


def _dijkstra(graph, start):
    dist = {start: 0.0}
    heap = [(0.0, start)]
    while heap:
        d, node = heapq.heappop(heap)
        if d != dist.get(node):
            continue
        for other, r in graph.get(node, ()):
            nd = d + r
            if nd < dist.get(other, float("inf")):
                dist[other] = nd
                heapq.heappush(heap, (nd, other))
    return dist


def _choose_terminals(net, graph, limit=64):
    terms = []
    for node in net.terminals:
        if node in graph and node not in terms:
            terms.append(node)
    if not terms:
        ranked = sorted(graph, key=lambda n: len(graph[n]), reverse=True)
        terms = ranked[:2]
    if len(terms) > limit:
        # Keep high-degree nodes plus coordinate extremes.  Power nets can
        # have hundreds of terminals; the ranking only needs a representative
        # upper bound, not every pair.
        def rank(node):
            return len(graph.get(node, ()))
        terms = sorted(terms, key=rank, reverse=True)[:limit]
    return terms


def _dijkstra_int(adjacency, start):
    """Shortest-path distances using integer node ids (faster than dicts)."""
    n = len(adjacency)
    dist = [float("inf")] * n
    dist[start] = 0.0
    heap = [(0.0, start)]
    while heap:
        d, node = heapq.heappop(heap)
        if d != dist[node]:
            continue
        for other, r in adjacency[node]:
            nd = d + r
            if nd < dist[other]:
                dist[other] = nd
                heapq.heappush(heap, (nd, other))
    return dist


def path_upper_bound(net):
    """Maximum shortest-path resistance between sampled terminals (ohms).

    Uses a two-sweep approximation for nets with more than two terminals:
    pick the farthest terminal from one seed, then measure from it.  This is
    exact for a tree (the common case) and a useful upper-bound sample for a
    mesh; it avoids running one Dijkstra per terminal on very large nets.
    """
    graph = _adjacency(net)
    if not graph:
        return 0.0
    terms = _choose_terminals(net, graph)
    if not terms:
        return 0.0
    nodes = list(graph)
    index = {name: i for i, name in enumerate(nodes)}
    adjacency = [[] for _ in nodes]
    for name, edges in graph.items():
        i = index[name]
        for other, r in edges:
            adjacency[i].append((index[other], r))
    term_ids = [index[name] for name in terms if name in index]
    if not term_ids:
        return 0.0
    if len(term_ids) == 1:
        dist = _dijkstra_int(adjacency, term_ids[0])
        finite = [d for d in dist if d < float("inf")]
        return max(finite) if finite else 0.0

    dist = _dijkstra_int(adjacency, term_ids[0])
    seed = max(term_ids, key=lambda i: dist[i])
    dist = _dijkstra_int(adjacency, seed)
    return max(dist[i] for i in term_ids if dist[i] < float("inf"))


def effective_resistance(net, node_a, node_b, max_nodes=120):
    """Solve the resistor Laplacian between two nodes.

    Returns ``None`` when the net is too large or disconnected.  The solve is
    intentionally small and dependency-free; it is used for the optional
    "two terminal" readout in the detail drawer.
    """
    graph = _adjacency(net)
    if node_a not in graph or node_b not in graph or node_a == node_b:
        return None
    nodes = sorted(graph)
    if len(nodes) > max_nodes:
        return None
    index = {name: i for i, name in enumerate(nodes)}
    n = len(nodes)
    matrix = [[0.0] * n for _ in range(n)]
    for a, b, r in net.resistors:
        if r <= 0 or a not in index or b not in index:
            continue
        i, j = index[a], index[b]
        g = 1.0 / r
        matrix[i][i] += g
        matrix[j][j] += g
        matrix[i][j] -= g
        matrix[j][i] -= g

    sink = index[node_b]
    keep = [i for i in range(n) if i != sink]
    size = len(keep)
    reduced = [[matrix[i][j] for j in keep] for i in keep]
    rhs = [0.0] * size
    source = index[node_a]
    if source not in keep:
        return 0.0
    rhs[keep.index(source)] = 1.0

    voltage = _gaussian_solve(reduced, rhs)
    if voltage is None:
        return None
    return voltage[keep.index(source)]


def _gaussian_solve(matrix, rhs):
    """Gaussian elimination with partial pivoting; None when singular."""
    n = len(rhs)
    a = [row[:] + [rhs[i]] for i, row in enumerate(matrix)]
    for col in range(n):
        pivot = max(range(col, n), key=lambda r: abs(a[r][col]))
        if abs(a[pivot][col]) < 1e-18:
            return None
        if pivot != col:
            a[col], a[pivot] = a[pivot], a[col]
        div = a[col][col]
        for j in range(col, n + 1):
            a[col][j] /= div
        for r in range(n):
            if r == col:
                continue
            factor = a[r][col]
            if not factor:
                continue
            for j in range(col, n + 1):
                a[r][j] -= factor * a[col][j]
    return [a[i][n] for i in range(n)]


def _net_summary(parsed, net, report=None):
    total = net.total_c
    ground, parsed_coupling, partners = _split_caps(parsed, net)
    used_report = False
    if total > 0:
        if report and report.get("pct_coupled") is not None:
            # Calibre's pex.report is authoritative for the ground/coupling
            # split; the DSPF itself may represent substrate capacitance as
            # coupling.
            pct = max(0.0, min(100.0, float(report["pct_coupled"])))
            coupling = total * pct / 100.0
            ground = max(0.0, total - coupling)
            used_report = True
        else:
            # A DSPF may list each physical coupling capacitor only in one
            # net section.  The *|NET total already includes both sides, so
            # ground is the reliable local sum and coupling is the remainder.
            ground = min(max(0.0, ground), total)
            coupling = max(0.0, total - ground)
    else:
        total = ground + parsed_coupling
        coupling = parsed_coupling
    if ground < 1e-24:
        ground = 0.0
    if coupling < 1e-24:
        coupling = 0.0
    if total < 1e-24:
        total = 0.0
    ratio = coupling / total if total > 0 else 0.0
    r_path = path_upper_bound(net)
    data = {
        "name": net.name,
        "c_total": total,
        "c_ground": ground,
        "c_coupling": coupling,
        "coupling_ratio": ratio,
        "fanout": len(set(net.terminals)),
        "nodes": len(set(net.node_names())),
        "r_edges": len(net.resistors),
        "c_edges": len(net.capacitors),
        "r_path": r_path,
        "rc": r_path * total,
        "split_source": "report" if used_report else "dspf",
    }
    if report:
        data["reported"] = {k: report[k] for k in
                            ("r_upper", "c", "pct_coupled", "rc_upper")
                            if report.get(k) is not None}
    return data, partners


def build_summary(parsed, reports=None, top_n=20):
    """Build the JSON-safe summary used by the API and the cache."""
    reports = reports or {}
    nets = []
    all_pairs = {}
    warnings = list(parsed.warnings)
    highly_coupled = 0

    for net in parsed.nets.values():
        report = reports.get(net.name)
        data, partners = _net_summary(parsed, net, report)
        nets.append(data)

        if data["c_total"] > 0 and data["coupling_ratio"] >= 0.98 and data["c_ground"] <= 1e-18:
            highly_coupled += 1

        for partner, value, node_a, node_b in partners:
            if not partner or partner == net.name:
                continue
            low, high = sorted((net.name, partner))
            # A DSPF may list the same physical coupling capacitor in both
            # net sections.  The exact node pair + value is the dedupe key.
            cap_key = (min(node_a, node_b), max(node_a, node_b), round(value, 18))
            pair = all_pairs.setdefault((low, high), {"a": low, "b": high,
                                                      "c": 0.0, "_caps": set()})
            if cap_key not in pair["_caps"]:
                pair["_caps"].add(cap_key)
                pair["c"] += value

    if highly_coupled:
        warnings.append("%d net(s) report >=98%% coupling and ~0 ground C; "
                        "check whether the substrate/shared net is counted as coupling."
                        % highly_coupled)

    totals_by_name = {n["name"]: n["c_total"] for n in nets}
    for pair in all_pairs.values():
        pair.pop("_caps", None)
        pair["a_total"] = totals_by_name.get(pair["a"], 0.0)
        pair["b_total"] = totals_by_name.get(pair["b"], 0.0)
        pair["ratio_a"] = pair["c"] / pair["a_total"] if pair["a_total"] > 0 else 0.0
        pair["ratio_b"] = pair["c"] / pair["b_total"] if pair["b_total"] > 0 else 0.0
    pairs = sorted(all_pairs.values(), key=lambda p: p["c"], reverse=True)[:5000]

    totals = {
        "c_total": sum(n["c_total"] for n in nets),
        "c_ground": sum(n["c_ground"] for n in nets),
        "c_coupling": sum(n["c_coupling"] for n in nets),
        "r_elements": sum(n["r_edges"] for n in nets),
        "c_elements": sum(n["c_edges"] for n in nets),
        "nodes": sum(n["nodes"] for n in nets),
        "nets": len(nets),
    }
    if totals["c_total"] > 0:
        totals["coupling_ratio"] = totals["c_coupling"] / totals["c_total"]
    else:
        totals["coupling_ratio"] = 0.0

    top = {}
    for key, field in (("c", "c_total"), ("coupling", "c_coupling"),
                       ("ground", "c_ground"), ("r", "r_path"), ("rc", "rc")):
        top[key] = sorted(nets, key=lambda n: n[field], reverse=True)[:top_n]

    # The scatter plot wants every net, but very large designs should not
    # serialize 100k rows into the overview response.
    scatter = sorted(nets, key=lambda n: n["c_total"], reverse=True)[:5000]

    return {
        "meta": {
            "design": parsed.meta.design,
            "vendor": parsed.meta.vendor,
            "program": parsed.meta.program,
            "version": parsed.meta.version,
            "date": parsed.meta.date,
            "ground_net": parsed.meta.ground_net,
            "temp_nominal": parsed.meta.temp_nominal,
            "temp_circuit": parsed.meta.temp_circuit,
            "net_count": len(nets),
            "resistor_count": sum(n["r_edges"] for n in nets),
            "capacitor_count": sum(len(n.capacitors) for n in parsed.nets.values()),
            "source_lines": parsed.line_count,
            "source_bytes": parsed.bytes,
        },
        "totals": totals,
        "nets": nets,
        "top": top,
        "scatter": scatter,
        "coupling_pairs": pairs,
        "warnings": warnings,
    }


def topology(net, limit=300, extra_nodes=None):
    """Return a compact graph for the net topology SVG."""
    node_caps = {}
    for a, b, value, kind in net.capacitors:
        node_caps[a] = node_caps.get(a, 0.0) + value
        if b:
            node_caps[b] = node_caps.get(b, 0.0) + value
    graph = _adjacency(net)
    all_nodes = set(graph) | set(node_caps) | set(net.terminals)
    if not all_nodes:
        return {"nodes": [], "edges": [], "terminals": [], "simplified": False}

    def coordinate(name, index):
        coord = net.coords.get(name)
        if coord:
            return coord
        # Place uncoordinated nodes on a small deterministic ring so the
        # front-end still gets a usable picture instead of all at (0, 0).
        angle = 2 * math.pi * index / max(1, len(all_nodes))
        return (math.cos(angle), math.sin(angle))

    selected = all_nodes
    simplified = False
    if len(all_nodes) > limit:
        simplified = True
        # Keep a representative set of terminals, not all 300+ pads of a
        # power net; the detail drawer's terminal picker still has the full
        # list for path selection.
        keep = set(net.terminals[:64])
        keep.update(sorted(node_caps, key=lambda n: node_caps[n], reverse=True)[:100])
        if extra_nodes:
            keep.update(extra_nodes)
        if len(keep) < 2:
            keep.update(sorted(graph, key=lambda n: len(graph[n]), reverse=True)[:2])
        selected = keep

    nodes = []
    for index, name in enumerate(sorted(selected)):
        x, y = coordinate(name, index)
        nodes.append({"name": name, "x": x, "y": y,
                      "c": node_caps.get(name, 0.0),
                      "terminal": name in net.terminals})
    edges = []
    for a, b, r in net.resistors:
        if a in selected and b in selected:
            edges.append({"a": a, "b": b, "r": r})
    return {"nodes": nodes, "edges": edges,
            "terminals": [n for n in net.terminals if n in selected],
            "simplified": simplified}


def _path_between(net, node_a, node_b):
    graph = _adjacency(net)
    if node_a not in graph or node_b not in graph:
        return None
    dist = {node_a: 0.0}
    prev = {}
    heap = [(0.0, node_a)]
    while heap:
        d, node = heapq.heappop(heap)
        if d != dist.get(node):
            continue
        if node == node_b:
            break
        for other, r in graph.get(node, ()):
            nd = d + r
            if nd < dist.get(other, float("inf")):
                dist[other] = nd
                prev[other] = (node, r)
                heapq.heappush(heap, (nd, other))
    if node_b not in dist:
        return None
    nodes = [node_b]
    edges = []
    cur = node_b
    while cur != node_a:
        parent, r = prev[cur]
        edges.append([parent, cur, r])
        nodes.append(parent)
        cur = parent
    nodes.reverse()
    edges.reverse()
    return {"nodes": nodes, "edges": edges, "r": dist[node_b]}


def net_detail(parsed, name, node_a=None, node_b=None, element_limit=2000,
               report=None):
    net = parsed.nets.get(name)
    if net is None:
        return None
    data, partners = _net_summary(parsed, net, report)
    partner_map = {}
    for partner, value, a, b in partners:
        if not partner or partner == name:
            continue
        rec = partner_map.setdefault(partner, {"name": partner, "c": 0.0, "count": 0})
        rec["c"] += value
        rec["count"] += 1
    coupling = sorted(partner_map.values(), key=lambda p: p["c"], reverse=True)

    resistors = sorted(net.resistors, key=lambda item: item[2], reverse=True)
    caps = []
    for a, b, value, kind in sorted(net.capacitors, key=lambda item: item[2], reverse=True):
        partner = resolve_net(parsed, b) if b else ""
        caps.append({"a": a, "b": b or "", "c": value, "kind": kind,
                     "partner": partner})

    path = None
    if node_a and node_b:
        path = _path_between(net, node_a, node_b)
    topo = topology(net, extra_nodes=(path or {}).get("nodes"))

    result = {
        "net": data,
        "coupling": coupling,
        "terminals": list(dict.fromkeys(net.terminals)),
        "topology": topo,
        "elements": {
            "resistors": [{"a": a, "b": b, "r": r} for a, b, r in resistors[:element_limit]],
            "capacitors": caps[:element_limit],
            "resistor_total": len(resistors),
            "capacitor_total": len(caps),
            "truncated": len(resistors) > element_limit or len(caps) > element_limit,
        },
        "warnings": parsed.warnings,
    }

    if node_a and node_b:
        result["path"] = path
        result["r_eff"] = effective_resistance(net, node_a, node_b)
    return result
