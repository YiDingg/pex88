"""Reduced-RC DSPF views use dspf2oa and keep a simulatable netlist."""

import tempfile
import types
import unittest
from pathlib import Path
from unittest import mock

from pex88.parasitics.model import NetData
from pex88.reduction import core, graph, schematic, service
from pex88.util import ToolError
from pex88.views import default_rc_view_name, default_view_name

DSPF = """*|DSPF 1.5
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


class ViewName(unittest.TestCase):
    def test_precision_changes_the_view_name(self):
        self.assertEqual(
            default_rc_view_name("t12", "gate", "typical", 27,
                                 algorithm="auto", ground_mode="rc", kcc=3),
            "pex88_schrc_a_rc_k3_dspf_gate_typical_p27C")
        self.assertEqual(
            default_rc_view_name("t12", "gate", "typical", 27,
                                 algorithm="auto", ground_mode="rc", kcc=3,
                                 precision="liberal"),
            "pex88_schrc_l_a_rc_k3_dspf_gate_typical_p27C")
        self.assertEqual(
            default_rc_view_name("t12", "gate", "typical", 27,
                                 algorithm="auto", ground_mode="rc", kcc=3,
                                 precision="conservative"),
            "pex88_schrc_c_a_rc_k3_dspf_gate_typical_p27C")

    def test_default_has_schrc_prefix_and_setup(self):
        self.assertEqual(default_rc_view_name("t12", "gate", "typical", 27),
                         "pex88_schrc_a_rc_k3_dspf_gate_typical_p27C")

    def test_default_puts_reduction_setup_before_post_view(self):
        for tech in ("gf45", "t28", "t12", "gf22"):
            for level in ("gate", "transistor"):
                post = default_view_name(tech, "dspf", level, "nominal", 27)
                self.assertTrue(post.startswith("pex88_"))
                self.assertEqual(
                    default_rc_view_name(tech, level, "nominal", 27),
                    "pex88_schrc_a_rc_k3_" + post[len("pex88_"):])

    def test_setup_codes_follow_algorithm_and_ground(self):
        self.assertEqual(
            default_rc_view_name("t28", "gate", "nominal", 27,
                                 algorithm="tree", ground_mode="ideal", kcc=2),
            "pex88_schrc_t_id_k2_dspf_gate_nominal_p27C")
        self.assertEqual(
            default_rc_view_name("t28", "gate", "nominal", 27,
                                 algorithm="ticer_sparse",
                                 ground_mode="rc_sparse", kcc=5),
            "pex88_schrc_x_rs_k5_dspf_gate_nominal_p27C")


class ReducedDspfView(unittest.TestCase):
    def _setup(self, root):
        lib = root / "lib"
        cell = "demo"
        (lib / cell).mkdir(parents=True)
        cdslib = root / "cds.lib"
        cdslib.write_text("DEFINE MyLib %s\n" % lib, encoding="utf-8")
        task = root / "task"
        (task / "in").mkdir(parents=True)
        (task / "in" / "demo.cdl").write_text(
            ".SUBCKT demo IN OUT VSS\n.ENDS\n", encoding="utf-8")
        (task / "demo.dspf").write_text(DSPF, encoding="utf-8")
        net = NetData(name="OUT", total_c=1e-15)
        net.terminals = ["IN", "OUT"]
        net.resistors = [("IN", "OUT", 10.0)]
        net.capacitors = [("OUT", None, 1e-15, "ground")]
        reduction = core.reduce_graph(graph.build(net))
        plan = service.ReductionPlan(
            job_id="rc-demo", source=str(task / "demo.dspf"), design="demo",
            ground_net="VSS", kcc=3, max_nodes=600, max_r_error=0.25,
            reductions={"OUT": reduction})
        job = {"id": "rc-demo", "task_dir": str(task), "cell": cell,
               "spec": {"cell": cell, "technology": "t12", "level": "gate",
                        "corner": "typical", "temp": 27,
                        "lib": "MyLib", "cdslib": str(cdslib)}}
        return lib, cell, task, job, plan

    def test_creates_default_rc_view_from_reduced_dspf(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            lib, cell, task, job, plan = self._setup(root)

            def fake_run(cmd, **kwargs):
                name = cmd[cmd.index("--view") + 1]
                target = lib / cell / name
                target.mkdir(parents=True, exist_ok=True)
                (target / "layout.oa").write_text("oa", encoding="utf-8")
                (target / "data.dm").write_text("dm", encoding="utf-8")
                return types.SimpleNamespace(returncode=0)

            with mock.patch("pex88.views.shutil.which",
                            return_value="/bin/dspf2oa"), \
                    mock.patch("pex88.views.subprocess.run", side_effect=fake_run):
                result = schematic.create_rc_view(job, plan, {})

            view = lib / cell / "pex88_schrc_a_rc_k3_dspf_gate_typical_p27C"
            self.assertTrue((view / "layout.oa").is_file())
            self.assertTrue((view / "data.dm").is_file())
            self.assertEqual(result["view"], view.name)
            self.assertEqual(result["path"], str(view))
            self.assertEqual(result["netlist"], str(task / "reduction" / "reduced.dspf"))
            design = (view / "design.dspf").read_text(encoding="utf-8")
            self.assertIn(".subckt demo IN OUT VSS", design)
            self.assertIn("*|NET OUT", design)
            self.assertIn("ROUT_0", design)
            info = schematic.inspect_rc_view(job, plan, {})
            self.assertTrue(info["exists"])
            self.assertEqual(info["view_name"], view.name)
            self.assertGreater(info["size"], 0)

    def test_existing_view_is_not_overwritten(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            lib, cell, task, job, plan = self._setup(root)
            view = lib / cell / "pex88_schrc_a_rc_k3_dspf_gate_typical_p27C"
            view.mkdir(parents=True)
            (view / "layout.oa").write_text("old", encoding="utf-8")
            with self.assertRaises(ToolError):
                schematic.create_rc_view(job, plan, {})


if __name__ == "__main__":
    unittest.main()
