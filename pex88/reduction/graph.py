"""Build a sparse-described RC graph for one DSPF net.

The graph keeps the original node names.  It is intentionally independent
from the viewer's summary model: reduction needs every R/C element, not just
the aggregate metrics.
"""

import math
from collections import Counter, defaultdict
from dataclasses import dataclass, field
from typing import Dict, List, Tuple

from ..parasitics.model import NetData
from ..util import ToolError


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
    negative_r: int = 0
    # Resistors with their sign, including r < 0.  ``r_edges`` stays
    # positive-only for the legacy algorithms; the signed TICER path reads
    # this list so a net with extractor-artifact negative resistors can be
    # reduced on the topology Calibre actually wrote.
    signed_r_edges: List[Tuple[int, int, float]] = field(default_factory=list)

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


def cap_close(a, b):
    # NET headers are independently rounded by the extractor.
    return math.isclose(a, b, rel_tol=1e-5, abs_tol=1e-24)


def _reference(node, ground_net, kind):
    # Calibre can use the same name for the Cg reference and a physical
    # distributed ground node. An explicit Cc to that name is a real CC.
    return not node or node == "0" or (node == ground_net and kind != "couple")


def _owner(node, node_net):
    return node_net.get(node) or node_net.get(node.split(":", 1)[0])


def _cap_endpoints(a, b, ground, kind):
    if b and _reference(a, ground, kind) and not _reference(b, ground, kind):
        return b, a
    return a, b


def cap_inventory(parsed, ground, technology=""):
    """Reconcile physical capacitance against the per-net DSPF declaration.

    For StarRC SPF and Calibre DSPF, validate this convention: one full
    physical cross-net capacitor contributes to each endpoint net. A copy
    in each endpoint section is one record, with same-section multiplicity
    preserved. Other vendor/header conventions require separate evidence.
    """
    label = technology or parsed.meta.vendor or "unknown backend"
    for warning in parsed.warnings:
        if warning.startswith(("Bad capacitor", "Ignored capacitor", "Bad net capacitance", "Malformed *|NET")):
            raise ToolError("Capacitance budget unresolved (%s): %s" % (label, warning))
    node_net = {**{name: name for name in parsed.nets}, **parsed.node_net}
    for name, net in parsed.nets.items():
        # Use connectivity and annotations before capacitor ordering.
        for a, b, _ in net.resistors:
            node_net.setdefault(a, name)
            node_net.setdefault(b, name)
        for node in (*net.terminals, *net.subnodes):
            node_net.setdefault(node, name)

    def owner(node):
        return _owner(node, node_net)

    local = defaultdict(list)
    records = defaultdict(lambda: defaultdict(Counter))
    for name, net in parsed.nets.items():
        for a, b, value, kind in net.capacitors:
            if value == 0:
                continue
            if not math.isfinite(value) or value < 0:
                raise ToolError("Capacitance budget mismatch (%s) on %s: invalid element value" % (label, name))
            a, b = _cap_endpoints(a, b, ground, kind)
            if _reference(b, ground, kind):
                if a and owner(a) not in (None, name):
                    raise ToolError("Capacitance budget unresolved (%s) on %s: misplaced ground capacitor %s-%s" % (label, name, a, b))
                local[name].append(value)
                continue
            left, right = owner(a), owner(b)
            if right == name and left in (None, name):
                local[name].append(value)
                continue
            if not left or not right or left == right or name not in (left, right):
                raise ToolError("Capacitance budget mismatch (%s) on %s: unresolved capacitor %s-%s" % (label, name, a, b))
            ends = tuple(sorted(((left, a), (right, b))))
            records[ends][name][float(format(value, ".15g"))] += 1

    external = defaultdict(list)
    for ((left, a), (right, b)), sections in sorted(records.items()):
        copies = list(sections.values())
        if len(copies) == 2 and copies[0] != copies[1]:
            raise ToolError("Capacitance budget mismatch (%s) on %s/%s: conflicting cross-net capacitor records" % (label, left, right))
        for value, count in sorted(copies[0].items()):
            external[left].extend((a, b, value, right) for _ in range(count))
            external[right].extend((b, a, value, left) for _ in range(count))

    totals = {}
    for name, net in parsed.nets.items():
        actual = math.fsum(local[name]) + math.fsum(v for _, _, v, _ in external[name])
        if net.total_c_declared and not cap_close(net.total_c, actual):
            raise ToolError("Capacitance budget mismatch (%s) on %s: NET %.9g F, elements %.9g F" % (
                label, name, net.total_c, actual))
        totals[name] = actual
    return node_net, totals, external


def graph_couplings(records):
    return [(a, b, value) for a, b, value, _ in records]


def build(net: NetData, ground_net: str = "", node_net=None,
          source_total=None, external_caps=None):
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
    signed_r_edges = []
    negative_r = 0
    for a, b, r in net.resistors:
        if r <= 0:
            if r < 0:
                negative_r += 1
                signed_r_edges.append((index[a], index[b], r))
            warnings.append("skipped non-positive resistor %s-%s" % (a, b))
            continue
        r_edges.append((index[a], index[b], r))
        signed_r_edges.append((index[a], index[b], r))

    c_ground = []
    c_couple = []
    external = []
    for a, b, value, kind in net.capacitors:
        a, b = _cap_endpoints(a, b, ground_net, kind)
        if value <= 0:
            warnings.append("skipped non-positive capacitor on %s" % a)
            continue
        if external_caps is not None and not _reference(b, ground_net, kind):
            owner_a = _owner(a, node_net)
            owner_b = _owner(b, node_net)
            if (owner_a and owner_a != net.name) or (owner_b and owner_b != net.name):
                continue
        if a not in index:
            _add_node(nodes, index, a)
        ia = index[a]
        if _reference(b, ground_net, kind):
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

    if external_caps is not None:
        external = external_caps
    total = source_total if source_total is not None else net.total_c
    if source_total is None and total <= 0:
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
        negative_r=negative_r,
        signed_r_edges=signed_r_edges,
    )
