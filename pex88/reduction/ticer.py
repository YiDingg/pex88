"""Sparse TICER-style node elimination for nets that a star cannot fit.

Only non-terminal nodes are eliminated.  A star-mesh transformation replaces
the eliminated node by pairwise conductances between its neighbours and
distributes its capacitance by neighbour conductance, preserving DC and total
capacitance.  This is the fallback for multi-terminal nets such as VBG/OUT.
"""

from .core import NetReduction, TooLarge

MAX_TICER_INPUT = 100000
MAX_TICER_OUTPUT = 240
# Above this node count, degree-2 non-terminal nodes are merged before the
# heap loop.  A long wire chain collapses to one edge per segment, which keeps
# 100k-node power grids inside the TICER input limit.
PRE_SIMPLIFY_NODES = 10000


def _build_local(graph, signed=False):
    nodes = list(graph.nodes)
    edges = {}
    source = graph.signed_r_edges if signed and graph.signed_r_edges else graph.r_edges
    for a, b, r in source:
        if r == 0:
            continue
        key = tuple(sorted((nodes[a], nodes[b])))
        edges[key] = edges.get(key, 0.0) + 1.0 / r
    caps = {node: 0.0 for node in nodes}
    for a, value in graph.c_ground:
        caps[nodes[a]] += value
    for a, b, value in graph.c_couple:
        caps[nodes[a]] += value / 2.0
        caps[nodes[b]] += value / 2.0
    external = sum(v for _, _, v in graph.external_caps)
    target = max(0.0, graph.source_total_c - external)
    current = sum(caps.values())
    if current > 0:
        factor = target / current
        caps = {node: value * factor for node, value in caps.items()}
    elif current <= 0 and target > 0 and graph.terminals:
        # All local capacitance was expressed as cross-net coupling; keep the
        # non-external part on the first terminal so the net still has a Cg.
        caps[graph.terminals[0]] = target
    return nodes, edges, caps


def _edge_key(a, b):
    return (a, b) if a < b else (b, a)


def _sparsify(edges, max_degree):
    """Keep each node's strongest edges plus a spanning tree."""
    if max_degree <= 0 or not edges:
        return edges
    adjacency = {}
    for (a, b), value in edges.items():
        adjacency.setdefault(a, []).append((b, value))
        adjacency.setdefault(b, []).append((a, value))
    keep = set()
    for node, items in adjacency.items():
        items.sort(key=lambda item: -abs(item[1]))
        for other, _ in items[:max_degree]:
            keep.add(tuple(sorted((node, other))))
    # Sparsification can disconnect a terminal; add a maximum-spanning-tree
    # backbone so every surviving node still has a DC path.
    parent = {}

    def find(x):
        parent.setdefault(x, x)
        while parent[x] != x:
            parent[x] = parent[parent[x]]
            x = parent[x]
        return x

    def union(a, b):
        ra, rb = find(a), find(b)
        if ra == rb:
            return False
        parent[ra] = rb
        return True

    for (a, b), _ in sorted(edges.items(), key=lambda item: -abs(item[1])):
        if union(a, b):
            keep.add((a, b))
    return {key: edges[key] for key in keep}


def _merge_series(nodes, edges, caps, terminal_set):
    """Fold degree-2 non-terminal nodes into one edge per chain.

    The merged resistance is the series sum; the node capacitance splits
    between the two neighbours by conductance, which preserves the first
    moment seen from either side.  Nodes are removed from ``nodes``, ``caps``
    and ``edges`` in place; the number of merged nodes is returned.
    """
    adjacency = {node: set() for node in nodes}
    for a, b in edges:
        adjacency[a].add(b)
        adjacency[b].add(a)
    queue = [node for node in nodes
             if node not in terminal_set and len(adjacency[node]) == 2]
    merged = 0
    while queue:
        node = queue.pop()
        if node in terminal_set or node not in adjacency:
            continue
        neigh = adjacency[node]
        if len(neigh) != 2:
            continue
        a, b = tuple(neigh)
        if a == b:
            continue
        g_a = edges.get(_edge_key(node, a), 0.0)
        g_b = edges.get(_edge_key(node, b), 0.0)
        if g_a <= 0 or g_b <= 0:
            continue
        r_a = 1.0 / g_a
        r_b = 1.0 / g_b
        key = _edge_key(a, b)
        edges[key] = edges.get(key, 0.0) + 1.0 / (r_a + r_b)
        charge = caps.pop(node, 0.0)
        if charge > 0:
            caps[a] = caps.get(a, 0.0) + charge * r_b / (r_a + r_b)
            caps[b] = caps.get(b, 0.0) + charge * r_a / (r_a + r_b)
        edges.pop(_edge_key(node, a), None)
        edges.pop(_edge_key(node, b), None)
        adjacency[a].discard(node)
        adjacency[b].discard(node)
        adjacency[a].add(b)
        adjacency[b].add(a)
        adjacency.pop(node, None)
        merged += 1
        for other in (a, b):
            if other not in terminal_set and len(adjacency[other]) == 2:
                queue.append(other)
    nodes[:] = [node for node in nodes if node in adjacency]
    return merged


def _node_score(node, adjacency, edges, caps):
    """(degree, local time constant, node): lower is eliminated first."""
    gsum = 0.0
    for other in adjacency[node]:
        gsum += edges.get(_edge_key(node, other), 0.0)
    tau = caps.get(node, 0.0) / gsum if gsum > 0 else float("inf")
    return len(adjacency[node]), tau, node



def _path_bound(r_edges, terminals):
    """Two-sweep Dijkstra over the reduced resistor graph, in ohms.

    ``max(r_edges)`` reports the largest single element, which after a
    star-mesh elimination is often a weak fill link rather than a path.  The
    plan table and the RC summary need the worst path between terminals, so
    measure it on the reduced graph itself.
    """
    import heapq

    adjacency = {}
    for a, b, r in r_edges:
        if r == 0:
            continue
        weight = abs(r)
        adjacency.setdefault(a, []).append((b, weight))
        adjacency.setdefault(b, []).append((a, weight))
    seeds = [t for t in terminals if t in adjacency]
    if not adjacency or not seeds:
        return max((r for _, _, r in r_edges), default=0.0)

    def distances(src):
        dist = {src: 0.0}
        queue = [(0.0, src)]
        while queue:
            du, u = heapq.heappop(queue)
            if du > dist.get(u, float("inf")):
                continue
            for v, w in adjacency.get(u, ()):
                nd = du + w
                if nd < dist.get(v, float("inf")):
                    dist[v] = nd
                    heapq.heappush(queue, (nd, v))
        return dist

    first = distances(seeds[0])
    far = max(seeds, key=lambda t: first.get(t, float("inf")))
    second = distances(far)
    reachable = [second[t] for t in seeds
                 if second.get(t, float("inf")) < float("inf")]
    return max(reachable) if reachable else 0.0

def reduce_ticer(graph, max_nodes=MAX_TICER_OUTPUT, tick=None, max_degree=0,
                 signed=False):
    """Eliminate internal nodes low-degree first, using a lazy heap.

    The old loop rescored every remaining internal node on every step
    (O(n^2) for a 10k-node net such as VBP).  Degrees and local time
    constants only change for the neighbours of the eliminated node, so a
    heap plus per-node versions keeps the same order at O((n + E) log n).
    """
    import heapq

    nodes, edges, caps = _build_local(graph, signed=signed)
    input_nodes = len(nodes)
    terminals = [n for n in graph.terminals if n in set(nodes)]
    terminal_set = set(terminals)
    series_merged = 0
    if len(nodes) > PRE_SIMPLIFY_NODES:
        series_merged = _merge_series(nodes, edges, caps, terminal_set)
    if len(nodes) > MAX_TICER_INPUT:
        raise TooLarge("%s has %d nodes (TICER input limit %d)" %
                       (graph.name, len(nodes), MAX_TICER_INPUT))
    if not terminals:
        raise TooLarge("%s has no terminals for TICER" % graph.name)
    adjacency = {n: set() for n in nodes}
    for a, b in edges:
        adjacency[a].add(b)
        adjacency[b].add(a)
    internal = {n for n in nodes if n not in terminal_set}

    # For a small terminal set, eliminate every internal node; for a large
    # pin count, stop at a bounded graph so the reduced netlist stays usable.
    eliminate_all = len(terminals) <= 64
    initial_nodes = len(nodes)
    alive = len(adjacency)
    removed = 0
    blocked = 0
    next_tick = 250

    # Fill budget.  Exact star-mesh densifies without bound when a net has more
    # terminals than max_nodes: ``alive`` can never fall below the terminal
    # count, so the loop would otherwise eliminate every internal node and turn
    # a ground net into a near-dense mesh (summer VSS: 3 065 -> 74 544 edges).
    # Stop once the fill doubles the edge count and keep what is left.
    fill_budget = max(2 * len(edges), len(edges) + 1000)
    filled_out = False

    version = {}
    heap = [_node_score(node, adjacency, edges, caps) + (0,)
            for node in internal]
    heapq.heapify(heap)

    def refresh(node):
        version[node] = version.get(node, 0) + 1
        heapq.heappush(heap, _node_score(node, adjacency, edges, caps)
                       + (version[node],))

    def drop(node):
        nonlocal alive
        adjacency.pop(node, None)
        internal.discard(node)
        caps.pop(node, None)
        alive -= 1

    while internal and (eliminate_all or alive > max_nodes):
        picked = None
        while heap:
            degree, tau, node, ver = heapq.heappop(heap)
            if node in internal and version.get(node, 0) == ver:
                picked = node
                break
        if picked is None:
            break
        node = picked
        neigh = list(adjacency[node])
        conductances = {x: edges.get(_edge_key(node, x), 0.0) for x in neigh}
        gsum = sum(conductances.values())
        if signed:
            scale = max((abs(g) for g in conductances.values()), default=0.0)
            if scale <= 0 or abs(gsum) <= 1e-9 * scale:
                # Signed elimination divides by G; a near-cancelling star
                # would explode the fill.  Keep this node as a permanent
                # internal anchor and leave its edges in place.
                internal.discard(node)
                blocked += 1
                continue
        if gsum <= 0 and not signed:
            # No resistive path: keep its charge on a terminal instead of
            # silently dropping capacitance.
            charge = caps.get(node, 0.0)
            caps[terminals[0]] = caps.get(terminals[0], 0.0) + charge
            for x in neigh:
                adjacency[x].discard(node)
                edges.pop(_edge_key(node, x), None)
            drop(node)
            removed += 1
            for x in neigh:
                if x in internal:
                    refresh(x)
            if tick and removed >= next_tick:
                tick(removed, initial_nodes)
                next_tick += 250
            continue

        # Refuse an elimination that would blow the fill budget.
        add = 0
        for i in range(len(neigh)):
            for j in range(i + 1, len(neigh)):
                if _edge_key(neigh[i], neigh[j]) not in edges:
                    add += 1
        if add and len(edges) + add > fill_budget:
            filled_out = True
            break

        # Star-mesh: every neighbour pair receives g_i*g_j/G.
        for i in range(len(neigh)):
            for j in range(i + 1, len(neigh)):
                a, b = neigh[i], neigh[j]
                key = _edge_key(a, b)
                edges[key] = edges.get(key, 0.0) + (
                    conductances[a] * conductances[b] / gsum)
                adjacency[a].add(b)
                adjacency[b].add(a)

        # Capacitance follows the conductance split to the neighbours.
        charge = caps.get(node, 0.0)
        if signed:
            weights = {x: abs(conductances[x]) for x in neigh}
            wsum = sum(weights.values())
            for x in neigh:
                share = weights[x] / wsum if wsum > 0 else 1.0 / len(neigh)
                caps[x] = caps.get(x, 0.0) + charge * share
        else:
            for x in neigh:
                caps[x] = caps.get(x, 0.0) + charge * conductances[x] / gsum

        for x in neigh:
            adjacency[x].discard(node)
            edges.pop(_edge_key(node, x), None)
        drop(node)
        removed += 1
        for x in neigh:
            if x in internal:
                refresh(x)
        if tick and removed >= next_tick:
            tick(removed, initial_nodes)
            next_tick += 250

    nodes = list(adjacency)
    # Drop any non-terminal node that lost all edges.
    alive = set(terminals)
    for a, b in edges:
        alive.add(a)
        alive.add(b)
    nodes = [n for n in nodes if n in alive]
    edges = {k: v for k, v in edges.items() if k[0] in alive and k[1] in alive}
    # Degree pruning is an explicit size/accuracy trade (liberal preset):
    # dropping mesh edges changes terminal DC resistance, so it stays off by
    # default and is reported in the plan warnings when enabled.
    sparsified = None
    if max_degree:
        before = len(edges)
        edges = _sparsify(edges, max_degree)
        sparsified = (before, len(edges))

    r_edges = [(a, b, 1.0 / g) for (a, b), g in sorted(edges.items())
               if g > 0 or (signed and g < 0)]
    c_nodes = {n: caps.get(n, 0.0) for n in nodes if caps.get(n, 0.0) > 0}
    if not r_edges and not c_nodes:
        raise TooLarge("%s reduced to nothing" % graph.name)

    # Report a conservative R error: TICER preserves the terminal DC matrix,
    # but we do not build the full dense reference for very large nets.
    r_path = _path_bound(r_edges, terminals)
    star = terminals[0]
    return NetReduction(
        name=graph.name, star=star, terminals=terminals,
        branch_r=[], c_ground=sum(c_nodes.values()), total_c=graph.source_total_c,
        r_path=r_path, r_matrix=[], c_matrix=[],
        external_caps=list(graph.external_caps), pins=list(graph.pins),
        warnings=list(graph.warnings) + [
            "TICER fallback: %d nodes, %d R edges" % (len(nodes), len(r_edges))
        ] + (["signed TICER: %d negative R edges kept, %d node(s) left as anchors" % (
            sum(1 for _, _, r in r_edges if r < 0), blocked)] if signed else []
        ) + (["TICER stopped at the fill budget: %d R edges" % len(r_edges)]
             if filled_out else []) + (["series pre-merge: %d nodes folded" % series_merged]
             if series_merged else []) + (["TICER sparsified: %d -> %d edges" % sparsified]
             if sparsified else []),
        r_error=0.0, r_error_kind="claimed", reduced_nodes=len(nodes),
        topology="ticer", r_edges=r_edges, c_nodes=c_nodes,
        preprocess={"input_nodes": input_nodes,
                    "series_merged": series_merged,
                    "output_nodes": len(nodes)},
    )
