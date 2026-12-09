"""Build a sparse-described RC graph for one DSPF net.

The graph keeps the original node names.  It is intentionally independent
from the viewer's summary model: reduction needs every R/C element, not just
the aggregate metrics.
"""

from dataclasses import dataclass, field
from typing import Dict, List, Tuple

from ..parasitics.model import NetData


@dataclass
class RCGraph:
    name: str
    nodes: List[str]
    index: Dict[str, int]
    r_edges: List[Tuple[int, int, float]]
    c_ground: List[Tuple[int, float]]
    c_couple: List[Tuple[int, int, float]]
    terminals: List[str]
    pins: list
    external_caps: List[Tuple[str, str, float]]
    source_total_c: float
    warnings: List[str] = field(default_factory=list)

    def g_matrix(self):
        n = len(self.nodes)
        g = [[0.0] * n for _ in range(n)]
        for a, b, r in self.r_edges:
            if r <= 0:
                continue
            value = 1.0 / r
            g[a][a] += value
            g[b][b] += value
            g[a][b] -= value
            g[b][a] -= value
        # A tiny diagonal keeps floating internal subgraphs solvable.  It is
        # many orders below real conductances and is reported as a warning.
        for i in range(n):
            g[i][i] += 1e-12
        return g

    def c_matrix(self):
        n = len(self.nodes)
        c = [[0.0] * n for _ in range(n)]
        for a, value in self.c_ground:
            c[a][a] += value
        for a, b, value in self.c_couple:
            c[a][a] += value
            c[b][b] += value
            c[a][b] -= value
            c[b][a] -= value
        return c

    def node_caps(self):
        caps = {}
        for a, value in self.c_ground:
            caps[a] = caps.get(a, 0.0) + value
        for a, b, value in self.c_couple:
            caps[a] = caps.get(a, 0.0) + value
            caps[b] = caps.get(b, 0.0) + value
        return caps


def _add_node(nodes, index, name):
    if name not in index:
        index[name] = len(nodes)
        nodes.append(name)


def build(net: NetData, ground_net: str = "", node_net=None):
    """Convert ``NetData`` into an :class:`RCGraph`.

    ``node_net`` maps every DSPF node to its net name, so a capacitor whose
    far node belongs to another net is recorded as an external coupling
    instead of being silently grounded.
    """
    node_net = node_net or {}
    nodes: List[str] = []
    index: Dict[str, int] = {}
    warnings: List[str] = []

    for a, b, _ in net.resistors:
        _add_node(nodes, index, a)
        _add_node(nodes, index, b)
    for node in net.terminals:
        _add_node(nodes, index, node)
    for pin in net.pins:
        _add_node(nodes, index, pin.node)

    r_edges = []
    for a, b, r in net.resistors:
        if r <= 0:
            warnings.append("skipped non-positive resistor %s-%s" % (a, b))
            continue
        r_edges.append((index[a], index[b], r))

    c_ground = []
    c_couple = []
    external = []
    for a, b, value, kind in net.capacitors:
        if value <= 0:
            warnings.append("skipped non-positive capacitor on %s" % a)
            continue
        if a not in index:
            _add_node(nodes, index, a)
        ia = index[a]
        if not b or b == ground_net:
            c_ground.append((ia, value))
            continue
        owner = node_net.get(b)
        if owner and owner != net.name:
            # The far node belongs to another net.  Keep it for the global
            # coupling pass instead of silently grounding it.
            external.append((a, b, value))
            continue
        if b not in index:
            _add_node(nodes, index, b)
        ib = index[b]
        if ia == ib:
            c_ground.append((ia, value))
        else:
            c_couple.append((ia, ib, value))

    terminals = []
    seen = set()
    for node in net.terminals:
        if node in index and node not in seen:
            seen.add(node)
            terminals.append(node)
    for pin in net.pins:
        if pin.node in index and pin.node not in seen:
            seen.add(pin.node)
            terminals.append(pin.node)
    if not terminals and nodes:
        # Last resort: keep the two highest-degree nodes so the net is not
        # silently left out of the plan.
        degree = {n: 0 for n in nodes}
        for a, b, _ in r_edges:
            degree[nodes[a]] += 1
            degree[nodes[b]] += 1
        terminals = [n for n, _ in sorted(degree.items(), key=lambda kv: -kv[1])[:2]]
        warnings.append("no *|I/*|P terminals; used highest-degree nodes")

    total = net.total_c
    if total <= 0:
        total = sum(v for _, _, v, _ in net.capacitors)
    if not nodes:
        warnings.append("empty net")
    return RCGraph(
        name=net.name,
        nodes=nodes,
        index=index,
        r_edges=r_edges,
        c_ground=c_ground,
        c_couple=c_couple,
        terminals=terminals,
        pins=list(net.pins),
        external_caps=external,
        source_total_c=total,
        warnings=warnings,
    )
