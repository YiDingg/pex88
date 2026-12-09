"""TICER elimination order: heap-based, deterministic, charge preserving."""

import unittest

from pex88.parasitics.model import NetData
from pex88.reduction import graph, ticer


def chain_net(count, cap=1e-15):
    net = NetData(name="BIG", total_c=count * cap)
    net.terminals = ["T0", "T1"]
    previous = "T0"
    for i in range(count):
        node = "n%d" % i
        net.resistors.append((previous, node, 1.0))
        net.capacitors.append((node, None, cap, "ground"))
        previous = node
    net.resistors.append((previous, "T1", 1.0))
    return net


class HeapTicer(unittest.TestCase):
    def test_large_chain_reduces_and_keeps_charge(self):
        net = chain_net(800)
        result = ticer.reduce_ticer(graph.build(net), max_nodes=50)
        self.assertEqual(sorted(result.terminals), ["T0", "T1"])
        self.assertLessEqual(result.reduced_nodes, 52)
        self.assertAlmostEqual(result.total_c, net.total_c, delta=1e-24)
        self.assertAlmostEqual(result.c_ground, net.total_c, delta=1e-24)
        self.assertEqual(len(result.r_edges), 1)

    def test_elimination_order_is_deterministic(self):
        first = ticer.reduce_ticer(graph.build(chain_net(300)), max_nodes=20)
        second = ticer.reduce_ticer(graph.build(chain_net(300)), max_nodes=20)
        self.assertEqual(sorted(first.r_edges), sorted(second.r_edges))
        self.assertEqual(sorted(first.c_nodes.items()),
                         sorted(second.c_nodes.items()))

    def test_series_premerge_folds_a_long_chain(self):
        net = chain_net(10050)
        result = ticer.reduce_ticer(graph.build(net), max_nodes=50)
        self.assertEqual(sorted(result.terminals), ["T0", "T1"])
        self.assertEqual(result.reduced_nodes, 2)
        self.assertEqual(len(result.r_edges), 1)
        a, b, resistance = result.r_edges[0]
        self.assertEqual({a, b}, {"T0", "T1"})
        self.assertAlmostEqual(resistance, 10051.0, delta=1e-6)
        self.assertAlmostEqual(result.c_ground, net.total_c, delta=1e-21)
        self.assertTrue(any("series pre-merge" in w for w in result.warnings))

    def test_premerge_keeps_terminal_capacitance_moment(self):
        nodes = ["A", "m", "B"]
        edges = {("A", "m"): 1.0 / 100.0, ("B", "m"): 1.0 / 300.0}
        caps = {"A": 0.0, "m": 2e-15, "B": 0.0}
        merged = ticer._merge_series(nodes, edges, caps, {"A", "B"})
        self.assertEqual(merged, 1)
        self.assertEqual(nodes, ["A", "B"])
        self.assertEqual(len(edges), 1)
        self.assertAlmostEqual(edges[("A", "B")], 1.0 / 400.0, places=15)
        self.assertAlmostEqual(caps["A"], 2e-15 * 300.0 / 400.0, places=24)
        self.assertAlmostEqual(caps["B"], 2e-15 * 100.0 / 400.0, places=24)

    def test_zero_conductance_node_keeps_its_charge(self):
        net = NetData(name="ISO", total_c=1e-15)
        net.terminals = ["A", "B"]
        net.resistors = [("A", "B", 5.0)]
        net.capacitors = [("floating", None, 1e-15, "ground")]
        # "floating" has no edge; the terminal carries the charge instead.
        net.capacitors.append(("A", None, 0.0, "ground"))
        result = ticer.reduce_ticer(graph.build(net), max_nodes=10)
        self.assertAlmostEqual(result.c_ground, 1e-15, delta=1e-24)
