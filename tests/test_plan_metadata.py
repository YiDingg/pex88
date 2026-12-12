"""Plan metadata: provenance, partial-net counts, timing and error kind."""

import json
import tempfile
import unittest
from pathlib import Path

from pex88.parasitics.model import NetData
from pex88.reduction import core, graph, service, ticer

DSPF = """*|DSPF 1.5
*|DESIGN demo
*|GROUND_NET VSS
.subckt demo VDD VSS OUT N2
*|NET OUT 2f
*|P (OUT A 0.0 0.0 0.0)
*|I (M0:d M0 d OUT 0.0 0.0 0.0)
Cg1 OUT VSS 2f
R1 OUT M0:d 10
*|NET N2 1f
*|P (N2 A 0.0 0.0 0.0)
Cg2 N2 VSS 1f
R2 N2 VDD 20
.ends
"""


class PlanMetadata(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.task = Path(self.tmp.name)
        (self.task / "out").mkdir()
        self.dspf = self.task / "out" / "demo.dspf"
        self.dspf.write_text(DSPF, encoding="utf-8")
        self.job = {
            "id": "job-1", "task_dir": str(self.task), "status": "done",
            "spec": {"technology": "t28", "corner": "nominal", "temp": 27,
                     "format": "dspf", "level": "gate", "cell": "demo"},
            "outputs": {"netlist": str(self.dspf)},
        }

    def tearDown(self):
        self.tmp.cleanup()

    def test_full_plan_records_provenance_and_timing(self):
        plan = service.build_plan(self.job, processes=1)
        data = plan.as_dict()
        self.assertEqual(data["plan_version"], 2)
        self.assertTrue(data["pex88_version"])
        self.assertEqual(data["context"]["technology"], "t28")
        self.assertEqual(data["context"]["corner"], "nominal")
        self.assertEqual(data["context"]["temp"], 27)
        self.assertEqual(len(data["source_info"]["sha256"]), 64)
        self.assertEqual(data["source_info"]["size"], self.dspf.stat().st_size)
        self.assertIn("parse_sec", data["timing"])
        self.assertIn("reduce_sec", data["timing"])
        self.assertEqual(data["execution"]["workers"], 1)
        self.assertFalse(data["execution"]["parallel"])
        self.assertEqual(data["coupling"]["applied_kcc"], 20)
        self.assertEqual(data["totals"]["nets_in_source"], 2)
        self.assertEqual(data["totals"]["nets_processed"], 2)
        self.assertEqual(data["options"]["nets"], [])

    def test_partial_plan_keeps_requested_and_source_counts(self):
        plan = service.build_plan(self.job, nets=["OUT"], processes=1)
        data = plan.as_dict()
        self.assertEqual(data["options"]["nets"], ["OUT"])
        self.assertEqual(data["totals"]["nets_in_source"], 2)
        self.assertEqual(data["totals"]["nets_requested"], 1)
        self.assertEqual(data["totals"]["nets_processed"], 1)
        self.assertEqual(data["totals"]["nets_reduced"], 1)

    def test_ticer_error_is_marked_not_measured(self):
        net = NetData(name="BIG", total_c=2e-15)
        net.terminals = ["A", "B"]
        previous = "A"
        for index in range(40):
            node = "n%d" % index
            net.resistors.append((previous, node, 1.0))
            net.capacitors.append((node, None, 1e-16, "ground"))
            previous = node
        net.resistors.append((previous, "B", 1.0))
        item = ticer.reduce_ticer(graph.build(net), max_nodes=10)
        self.assertEqual(item.r_error_kind, "claimed")
        self.assertEqual(item.preprocess["input_nodes"], 42)


class PlanDetails(unittest.TestCase):
    def test_details_reads_metadata_without_nets(self):
        with tempfile.TemporaryDirectory() as tmp:
            task = Path(tmp)
            (task / "out").mkdir()
            path = task / "out" / "demo.dspf"
            path.write_text(DSPF, encoding="utf-8")
            job = {"id": "job-1", "task_dir": str(task), "status": "done",
                   "spec": {"technology": "t28", "cell": "demo",
                            "format": "dspf", "level": "gate"},
                   "outputs": {"netlist": str(path)}}
            options = service._options_dict(3, 600, [], 0.25,
                                            algorithm="auto", ground_mode="rc")
            plan = service.build_plan(job, processes=1)
            plan.created = "2026-12-10 03:00:00"
            plan.elapsed_sec = 0.1
            service.save_plan_cache(job, plan, options)
            name = service.plan_cache_path(job, options).name
            data = service.plan_details(job, name)
            self.assertEqual(data["file"], name)
            self.assertEqual(data["context"]["technology"], "t28")
            self.assertNotIn("nets", data)
            self.assertIn("totals", data)
            self.assertIn("skipped", data)


class ReductionPlanRoundTrip(unittest.TestCase):
    def test_new_fields_survive_from_dict(self):
        plan = service.ReductionPlan(
            job_id="j", source="s", design="d", ground_net="VSS",
            kcc=3, max_nodes=600, max_r_error=0.25, reductions={},
            context={"technology": "gf22"}, nets_in_source=306,
            nets_processed=2, nets_requested=["OUT"],
            timing={"total_sec": 1.2}, execution={"workers": 4})
        data = plan.as_dict()
        self.assertEqual(data["options"]["nets"], ["OUT"])
        again = service.ReductionPlan.from_dict(json.loads(json.dumps(data)))
        self.assertEqual(again.context["technology"], "gf22")
        self.assertEqual(again.nets_in_source, 306)
        self.assertEqual(again.nets_requested, ["OUT"])


if __name__ == "__main__":
    unittest.main()
