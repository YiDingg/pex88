"""Offline tests for terminal reduction and reduced-DSPF writing."""

import tempfile
import unittest
from pathlib import Path

from pex88.parasitics import dspf
from pex88.parasitics.model import DspfPin, NetData
from pex88.reduction import core, graph, netlist, service, spice, ticer


class PinParsing(unittest.TestCase):
    def test_instance_and_pin_are_kept(self):
        text = """*|DSPF 1.5
*|DESIGN demo
*|GROUND_NET VSS
.subckt demo VDD VSS OUT
*|NET OUT 1f
*|P (OUT B 0.0 1.0 2.0)
*|I (M0:d M0 d B 0.0 1.0 2.0)
Cg_1 OUT VSS 1f
R1 OUT M0:d 10
.ends
"""
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "demo.dspf"
            path.write_text(text, encoding="utf-8")
            parsed = dspf.parse(path)
        net = parsed.nets["OUT"]
        self.assertEqual(len(net.pins), 1)
        self.assertEqual((net.pins[0].node, net.pins[0].instance, net.pins[0].pin),
                         ("M0:d", "M0", "d"))


class Reduction(unittest.TestCase):
    def test_two_pin_chain_preserves_r_and_c(self):
        net = NetData(name="N", total_c=2e-15)
        net.terminals = ["A", "B"]
        net.resistors = [("A", "mid", 100.0), ("mid", "B", 100.0)]
        net.capacitors = [("mid", None, 2e-15, "ground")]
        result = core.reduce_graph(graph.build(net))
        self.assertAlmostEqual(sum(result.branch_r), 200.0, places=6)
        self.assertAlmostEqual(result.c_ground, 2e-15, places=24)
        self.assertLess(result.r_error, 1e-9)

    def test_shorted_terminals_are_grouped(self):
        net = NetData(name="N", total_c=3e-15)
        net.terminals = ["A", "B", "C"]
        # A and B are tied by a tiny resistor; both feed the same hub.
        net.resistors = [("A", "h", 50.0), ("B", "h", 50.0),
                         ("C", "h", 50.0), ("A", "B", 0.001)]
        net.capacitors = [("h", None, 3e-15, "ground")]
        result = core.reduce_graph(graph.build(net))
        self.assertEqual(len(result.terminals), 2)
        self.assertEqual(result.aliases[0][1], result.terminals[0])
        self.assertLess(result.r_error, 1e-6)

    def test_negative_elements_are_skipped_with_warning(self):
        net = NetData(name="N", total_c=1e-15)
        net.terminals = ["A", "B"]
        net.resistors = [("A", "B", -1.0), ("A", "B", 100.0)]
        net.capacitors = [("A", None, -1e-15, "ground"),
                          ("A", None, 1e-15, "ground")]
        result = core.reduce_graph(graph.build(net))
        self.assertGreaterEqual(result.branch_r[0], 0.0)
        self.assertTrue(any("non-positive" in w for w in result.warnings))


class SpectreNetlist(unittest.TestCase):
    def test_reduced_netlist_has_ports_and_rc(self):
        with tempfile.TemporaryDirectory() as tmp:
            task = Path(tmp)
            (task / "demo.cdl").write_text(".SUBCKT demo IN OUT VSS\n.ENDS\n", encoding="utf-8")
            net = NetData(name="OUT", total_c=1e-15)
            net.terminals = ["IN", "OUT"]
            net.resistors = [("IN", "OUT", 10.0)]
            net.capacitors = [("OUT", None, 1e-15, "ground")]
            reduction = core.reduce_graph(graph.build(net))
            job = {"task_dir": str(task), "cell": "demo",
                   "spec": {"cell": "demo", "cdl": str(task / "demo.cdl")}}
            plan = service.ReductionPlan(
                job_id="x", source="x", design="demo", ground_net="VSS",
                kcc=3, max_nodes=600, max_r_error=0.25,
                reductions={"OUT": reduction})
            path = task / "reduced.scs"
            spice.write_spectre(plan, job, "demo", path)
            text = path.read_text(encoding="utf-8")
        self.assertIn("subckt demo IN OUT VSS", text)
        self.assertIn("resistor r=", text)
        self.assertIn("capacitor c=", text)

    def test_global_zero_ground_uses_the_cdl_ground_pin(self):
        with tempfile.TemporaryDirectory() as tmp:
            task = Path(tmp)
            (task / "demo.cdl").write_text(".SUBCKT demo IN OUT VSS\n.ENDS\n", encoding="utf-8")
            net = NetData(name="OUT", total_c=1e-15)
            net.terminals = ["IN", "OUT"]
            net.resistors = [("IN", "OUT", 10.0)]
            net.capacitors = [("OUT", None, 1e-15, "ground")]
            reduction = core.reduce_graph(graph.build(net))
            job = {"task_dir": str(task), "cell": "demo",
                   "spec": {"cell": "demo", "cdl": str(task / "demo.cdl")}}
            plan = service.ReductionPlan(
                job_id="x", source="x", design="demo", ground_net="0",
                kcc=3, max_nodes=600, max_r_error=0.25,
                reductions={"OUT": reduction})
            path = task / "reduced.scs"
            spice.write_spectre(plan, job, "demo", path)
            text = path.read_text(encoding="utf-8")
        self.assertIn(" VSS) capacitor", text)
        self.assertNotIn("n_0", text)


class Ticer(unittest.TestCase):
    def test_ticer_preserves_pairwise_r_and_total_c(self):
        net = NetData(name="N", total_c=3e-15)
        net.terminals = ["A", "B", "C"]
        net.resistors = [("A", "h", 50.0), ("B", "h", 50.0), ("C", "h", 50.0)]
        net.capacitors = [("h", None, 3e-15, "ground")]
        result = ticer.reduce_ticer(graph.build(net))
        self.assertEqual(result.topology, "ticer")
        self.assertAlmostEqual(sum(result.c_nodes.values()), 3e-15, places=24)
        self.assertTrue(result.r_edges)

    def test_ticer_reports_node_progress(self):
        net = NetData(name="N", total_c=1.2e-15)
        count = 1200
        net.terminals = ["n0", "n%d" % (count - 1)]
        for i in range(count):
            net.capacitors.append(("n%d" % i, None, 1e-18, "ground"))
        for i in range(count - 1):
            net.resistors.append(("n%d" % i, "n%d" % (i + 1), 1.0))
        ticks = []
        ticer.reduce_ticer(graph.build(net),
                           tick=lambda done, total: ticks.append((done, total)))
        self.assertTrue(ticks)
        self.assertEqual(ticks[0][1], count)
        self.assertGreaterEqual(ticks[0][0], 250)
        self.assertEqual(ticks[-1][0] % 250, 0)

    def test_large_net_uses_ticer_fallback(self):
        net = NetData(name="N", total_c=1e-15)
        net.terminals = ["n0", "n4"]
        for i in range(5):
            net.resistors.append(("n%d" % i, "n%d" % (i + 1), 10.0))
            net.capacitors.append(("n%d" % i, None, 0.2e-15, "ground"))
        result = core.reduce_graph(graph.build(net), max_nodes=3)
        self.assertEqual(result.topology, "ticer")
        self.assertAlmostEqual(result.c_ground, 1e-15, places=24)


class Algorithms(unittest.TestCase):
    def hub_net(self, pins):
        net = NetData(name="N", total_c=1e-15 * pins)
        net.terminals = ["p%d" % i for i in range(pins)]
        for i in range(pins):
            net.resistors.append(("p%d" % i, "h%d" % i, 10.0))
        for i in range(pins - 1):
            net.resistors.append(("h%d" % i, "h%d" % (i + 1), 5.0))
        for i in range(pins):
            net.capacitors.append(("h%d" % i, None, 1e-15, "ground"))
        return graph.build(net)

    def test_tree_edges_are_pins_plus_one(self):
        result = core.reduce_graph(self.hub_net(20), algorithm="tree")
        self.assertEqual(result.topology, "tree")
        self.assertEqual(len(result.r_edges), len(result.terminals))
        self.assertAlmostEqual(sum(result.c_nodes.values()), result.total_c,
                               places=24)

    def test_kstar_edges_are_bounded(self):
        result = core.reduce_graph(self.hub_net(20), algorithm="kstar")
        self.assertEqual(result.topology, "kstar")
        self.assertLessEqual(len(result.r_edges),
                             len(result.terminals) + 3)
        self.assertAlmostEqual(sum(result.c_nodes.values()), result.total_c,
                               places=24)

    def test_ticer_sparse_prunes_edges(self):
        g = self.hub_net(12)
        dense = ticer.reduce_ticer(g)
        sparse = ticer.reduce_ticer(g, max_degree=4)
        self.assertLess(len(sparse.r_edges), len(dense.r_edges))
        connected = ({a for a, _, _ in sparse.r_edges}
                     | {b for _, b, _ in sparse.r_edges})
        self.assertTrue(set(sparse.terminals) <= connected)

    def test_ideal_ground_ties_each_pin(self):
        result = core.reduce_graph(self.hub_net(10), ground_mode="ideal",
                                   is_ground=True)
        self.assertEqual(result.topology, "ideal")
        self.assertEqual(len(result.r_edges), len(result.terminals))
        self.assertAlmostEqual(sum(result.c_nodes.values()), result.total_c,
                               places=24)

    def test_auto_prefers_sparse_ticer(self):
        self.assertEqual(
            core.reduce_graph(self.hub_net(20), algorithm="auto").topology,
            "ticer")
        # The 40-pin tree exceeds the Auto error guard, so TICER stays.
        self.assertEqual(
            core.reduce_graph(self.hub_net(40), algorithm="auto").topology,
            "ticer")


class WebOptions(unittest.TestCase):
    def test_algorithm_and_ground_mode_are_parsed(self):
        from pex88.web import Handler
        options = Handler._reduction_options(
            {"kcc": "2", "algorithm": "tree", "ground_mode": "ideal"})
        self.assertEqual(options["algorithm"], "tree")
        self.assertEqual(options["ground_mode"], "ideal")

    def test_invalid_algorithm_is_rejected(self):
        from pex88.web import Handler
        with self.assertRaises(ValueError):
            Handler._reduction_options({"algorithm": "bogus"})
        with self.assertRaises(ValueError):
            Handler._reduction_options({"ground_mode": "bogus"})


class StarNames(unittest.TestCase):
    def test_colliding_star_names_are_made_unique(self):
        def make(name):
            return core.NetReduction(
                name=name, star="RC_A_B_STAR", terminals=["A"], branch_r=[1.0],
                c_ground=1e-15, total_c=1e-15, r_path=1.0, r_matrix=[[0.0]],
                c_matrix=[[1e-15]], external_caps=[], topology="star",
                r_edges=[("A", "RC_A_B_STAR", 1.0)],
                c_nodes={"RC_A_B_STAR": 1e-15})
        reductions = {"A/B": make("A/B"), "A:B": make("A:B")}
        service._make_stars_unique(reductions)
        self.assertNotEqual(reductions["A/B"].star, reductions["A:B"].star)
        self.assertEqual(sum(net.c_ground for net in reductions.values()), 2e-15)


class PlanProgress(unittest.TestCase):
    def test_progress_reports_every_net_and_finishes(self):
        text = """*|DSPF 1.5
*|DESIGN demo
*|GROUND_NET VSS
.subckt demo IN OUT VSS
*|NET OUT 1f
*|P (OUT B 0.0 1.0 2.0)
Cg_1 OUT VSS 1f
*|NET IN 1f
*|P (IN B 0.0 1.0 2.0)
Cg_2 IN VSS 1f
.ends
"""
        with tempfile.TemporaryDirectory() as tmp:
            task = Path(tmp)
            (task / "demo.dspf").write_text(text, encoding="utf-8")
            job = {"id": "progress-demo", "task_dir": str(task), "cell": "demo",
                   "spec": {"cell": "demo"}}
            events = []
            service.build_plan(job, progress=lambda done, total, current:
                               events.append((done, total, current)))
        self.assertEqual(events[0], (0, 2, "preparing"))
        self.assertEqual(events[-1][:2], (2, 2))
        self.assertTrue(any(item[2] == "selecting couplings" for item in events))
        self.assertTrue(any(item[0] == 1 and item[1] == 2 for item in events))


class PlanCache(unittest.TestCase):
    def test_same_job_and_options_reuse_the_plan(self):
        text = """*|DSPF 1.5
*|DESIGN demo
*|GROUND_NET VSS
.subckt demo IN OUT VSS
*|NET OUT 1f
*|P (OUT B 0.0 1.0 2.0)
Cg_1 OUT VSS 1f
.ends
"""
        with tempfile.TemporaryDirectory() as tmp:
            task = Path(tmp)
            (task / "demo.dspf").write_text(text, encoding="utf-8")
            job = {"id": "cache-demo", "task_dir": str(task), "cell": "demo",
                   "spec": {"cell": "demo"}}
            service.clear_plan_cache()
            first = service.build_plan_cached(job)
            second = service.build_plan_cached(job)
            other = service.build_plan_cached(job, kcc=4)
        self.assertIs(first, second)
        self.assertIsNot(first, other)
        self.assertEqual(first.as_dict()["totals"]["nets_reduced"], 1)

    def test_algorithm_and_ground_change_the_cache_key(self):
        text = """*|DSPF 1.5
*|DESIGN demo
*|GROUND_NET VSS
.subckt demo A Y VSS
*|NET Y 1f
*|P (Y B 0.0 1.0 2.0)
*|I (M0:d M0 d B 0.0 1.0 2.0)
Cg_1 Y VSS 1f
R1 Y M0:d 10
.ends
"""
        with tempfile.TemporaryDirectory() as tmp:
            task = Path(tmp)
            (task / "demo.dspf").write_text(text, encoding="utf-8")
            job = {"id": "cache-alg", "task_dir": str(task), "cell": "demo",
                   "spec": {"cell": "demo"}}
            service.clear_plan_cache()
            auto = service.build_plan_cached(job, algorithm="auto", ground_mode="rc")
            tree = service.build_plan_cached(job, algorithm="tree", ground_mode="rc")
            ideal = service.build_plan_cached(job, algorithm="auto", ground_mode="ideal")
            again = service.build_plan_cached(job, algorithm="tree", ground_mode="rc")
            files = sorted((task / "reduction").glob("plan_*.json.gz"))
        self.assertIsNot(auto, tree)
        self.assertIsNot(auto, ideal)
        self.assertIs(tree, again)
        self.assertEqual(tree.algorithm, "tree")
        self.assertEqual(ideal.ground_mode, "ideal")
        self.assertEqual(len(files), 3)


class PlanDiskCache(unittest.TestCase):
    DSPF = """*|DSPF 1.5
*|DESIGN demo
*|GROUND_NET VSS
.subckt demo A Y VSS
*|NET Y 1f
*|P (Y B 0.0 1.0 2.0)
*|I (M0:d M0 d B 0.0 1.0 2.0)
Cg_1 Y VSS 1f
R1 Y M0:d 10
.ends
"""

    def _job(self, root):
        task = Path(root) / "task"
        task.mkdir(parents=True)
        (task / "demo.dspf").write_text(self.DSPF, encoding="utf-8")
        return {"id": "cache", "task_dir": str(task), "cell": "demo",
                "spec": {"cell": "demo"}}

    def test_plan_is_reloaded_from_task_cache(self):
        with tempfile.TemporaryDirectory() as tmp:
            job = self._job(tmp)
            service.clear_plan_cache()
            first = service.build_plan_cached(job)
            self.assertFalse(first.cache_hit)
            net = first.reductions["Y"]
            self.assertGreaterEqual(net.source_nodes, 2)
            self.assertGreaterEqual(net.source_r, 1)
            self.assertGreaterEqual(net.source_c, 1)
            self.assertGreaterEqual(net.source_r_path, 0.0)
            self.assertGreaterEqual(first.as_dict()["totals"]["source_r_elements"], 1)
            cache = Path(job["task_dir"]) / "reduction"
            self.assertEqual(len(list(cache.glob("plan_*.json.gz"))), 1)
            service.clear_plan_cache()
            second = service.build_plan_cached(job)
        self.assertTrue(second.cache_hit)
        self.assertEqual(first.as_dict()["totals"], second.as_dict()["totals"])

    def test_cache_metadata_is_listed_and_deletable(self):
        with tempfile.TemporaryDirectory() as tmp:
            job = self._job(tmp)
            service.clear_plan_cache()
            service.build_plan_cached(job)
            rows = service.list_plan_caches(job)
            self.assertEqual(len(rows), 1)
            row = rows[0]
            self.assertTrue(row["time"])
            self.assertIsNotNone(row["elapsed_sec"])
            self.assertGreater(row["size"], 0)
            self.assertEqual(row["state"], "ready")
            self.assertEqual(row["options"]["kcc"], 3)
            self.assertEqual(row["nets_reduced"], 1)
            service.delete_plan_cache(job, row["file"])
            self.assertEqual(service.list_plan_caches(job), [])
            with self.assertRaises(service.ToolError):
                service.delete_plan_cache(job, "../job.json")

    def test_applied_plan_is_listed_as_done_and_cleared_on_delete(self):
        with tempfile.TemporaryDirectory() as tmp:
            job = self._job(tmp)
            service.clear_plan_cache()
            service.build_plan_cached(job)
            row = service.list_plan_caches(job)[0]
            self.assertEqual(row["state"], "ready")
            self.assertEqual(row["applied_view"], "")
            service.mark_plan_applied(job, row["file"], "view_a", "/lib/cell/view_a")
            row = service.list_plan_caches(job)[0]
            self.assertEqual(row["state"], "done")
            self.assertEqual(row["applied_view"], "view_a")
            self.assertTrue(row["applied_time"])
            service.delete_plan_cache(job, row["file"])
            self.assertEqual(service.load_applied(job), {})

    def test_reduced_dspf_size_matches_the_written_file(self):
        with tempfile.TemporaryDirectory() as tmp:
            job = self._job(tmp)
            service.clear_plan_cache()
            plan = service.build_plan_cached(job)
            size = service.reduced_dspf_size(plan)
            out = Path(tmp) / "out"
            service.write_artifacts(plan, out)
            written = (out / "reduced.dspf").stat().st_size
        self.assertEqual(written, size)

    def test_changed_dspf_invalidates_cache(self):
        with tempfile.TemporaryDirectory() as tmp:
            job = self._job(tmp)
            service.clear_plan_cache()
            service.build_plan_cached(job)
            path = Path(job["task_dir"]) / "demo.dspf"
            path.write_text(self.DSPF.replace("R1 Y M0:d 10", "R1 Y M0:d 20"),
                            encoding="utf-8")
            service.clear_plan_cache()
            again = service.build_plan_cached(job)
        self.assertFalse(again.cache_hit)


class ReducedDspf(unittest.TestCase):
    def test_writer_keeps_pins_and_instances(self):
        text = """*|DSPF 1.5
*|DESIGN demo
*|GROUND_NET VSS
.subckt demo VDD VSS OUT
*|NET OUT 1f
*|P (OUT B 0.0 1.0 2.0)
*|I (M0:d M0 d B 0.0 1.0 2.0)
Cg_1 OUT VSS 1f
R1 OUT M0:d 10
* Instance Section
XM0 OUT VSS VSS VSS nch l=1u
.ends
"""
        with tempfile.TemporaryDirectory() as tmp:
            src = Path(tmp) / "demo.dspf"
            src.write_text(text, encoding="utf-8")
            net = NetData(name="OUT", total_c=1e-15)
            net.terminals = ["OUT", "M0:d"]
            net.resistors = [("OUT", "M0:d", 10.0)]
            net.capacitors = [("OUT", None, 1e-15, "ground")]
            reduction = core.reduce_graph(graph.build(net))
            out = netlist.render_reduced_dspf(src, {"OUT": reduction})
        self.assertIn("*|I (M0:d M0 d B", out)
        self.assertIn("XM0 OUT VSS VSS VSS nch", out)
        self.assertIn("Cg_OUT", out)
        self.assertIn("ROUT_0", out)

    def test_zero_branch_pin_stays_connected(self):
        # OUT sits at the star centre (branch 0) while M0:d and M1:d are
        # one-sided stubs.  The writer must still tie OUT to the star node.
        text = """*|DSPF 1.5
*|DESIGN demo
*|GROUND_NET VSS
.subckt demo VDD VSS OUT
*|NET OUT 1f
*|P (OUT B 0.0 1.0 2.0)
*|I (M0:d M0 d B 0.0 1.0 2.0)
*|I (M1:d M1 d B 0.0 1.0 2.0)
Cg_1 OUT VSS 1f
R1 OUT M0:d 100
R2 OUT M1:d 100
.ends
"""
        with tempfile.TemporaryDirectory() as tmp:
            src = Path(tmp) / "demo.dspf"
            src.write_text(text, encoding="utf-8")
            net = NetData(name="OUT", total_c=1e-15)
            net.terminals = ["OUT", "M0:d", "M1:d"]
            net.resistors = [("OUT", "M0:d", 100.0), ("OUT", "M1:d", 100.0)]
            net.capacitors = [("OUT", None, 1e-15, "ground")]
            reduction = core.reduce_graph(graph.build(net))
            self.assertAlmostEqual(reduction.branch_r[0], 0.0, places=6)
            out = netlist.render_reduced_dspf(src, {"OUT": reduction})
        self.assertIn("ROUT_0 OUT RC_OUT_STAR 0.001", out)


if __name__ == "__main__":
    unittest.main()
