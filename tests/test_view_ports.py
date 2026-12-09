"""DSPF port order alignment and Spectre companion files."""

import tempfile
import types
import unittest
from pathlib import Path
from unittest import mock

from pex88 import views
from pex88.util import ToolError

DSPF = """*|DSPF 1.5
.subckt demo VDD VSS Y A
R1 Y A 1
.ends demo
"""

CDL = """.SUBCKT demo A VDD VSS Y
* comment
.ENDS
"""


class DspfPorts(unittest.TestCase):
    def test_reorder_to_cdl(self):
        text, old, changed = views._rewrite_dspf_ports(
            DSPF, "demo", ["A", "VDD", "VSS", "Y"])
        self.assertTrue(changed)
        self.assertEqual(old, ["VDD", "VSS", "Y", "A"])
        self.assertIn(".subckt demo A VDD VSS Y", text)

    def test_same_order_unchanged(self):
        text, old, changed = views._rewrite_dspf_ports(
            DSPF, "demo", ["VDD", "VSS", "Y", "A"])
        self.assertFalse(changed)
        self.assertEqual(text, DSPF)

    def test_multiline_subckt_is_joined_and_reordered(self):
        text = """*|DSPF 1.5
.subckt demo VDD VSS
+ Y A
R1 Y A 1
.ends demo
"""
        new_text, old, changed = views._rewrite_dspf_ports(
            text, "demo", ["A", "VDD", "VSS", "Y"])
        self.assertTrue(changed)
        self.assertEqual(old, ["VDD", "VSS", "Y", "A"])
        self.assertIn(".subckt demo A VDD VSS Y", new_text)
        self.assertNotIn("+ Y A", new_text)

    def test_port_set_mismatch(self):
        with self.assertRaises(ToolError):
            views._rewrite_dspf_ports(DSPF, "demo", ["A", "VDD", "VSS"])

    def test_cdl_ports_from_task(self):
        with tempfile.TemporaryDirectory() as tmp:
            task = Path(tmp)
            (task / "in").mkdir()
            (task / "in" / "demo.cdl").write_text(CDL, encoding="utf-8")
            job = {"task_dir": str(task), "spec": {}}
            self.assertEqual(views._cdl_ports(job, "demo"),
                             ["A", "VDD", "VSS", "Y"])


SPEC = """simulator lang=spectre
subckt demo ( VDD VSS Y A )
ends demo
"""


class SpectrePorts(unittest.TestCase):
    def test_reorder_to_cdl(self):
        text, old, changed = views._rewrite_spectre_ports(
            SPEC, "demo", ["A", "VDD", "VSS", "Y"])
        self.assertTrue(changed)
        self.assertEqual(old, ["VDD", "VSS", "Y", "A"])
        self.assertIn("subckt demo ( A VDD VSS Y )", text)

    def test_same_order_unchanged(self):
        text, old, changed = views._rewrite_spectre_ports(
            SPEC, "demo", ["VDD", "VSS", "Y", "A"])
        self.assertFalse(changed)
        self.assertEqual(text, SPEC)

    def test_port_set_mismatch(self):
        with self.assertRaises(ToolError):
            views._rewrite_spectre_ports(SPEC, "demo", ["A", "VDD", "VSS"])


class SpectreCompanions(unittest.TestCase):
    def _setup(self, root):
        lib = root / "lib"
        cell = "demo"
        (lib / cell).mkdir(parents=True)
        cdslib = root / "cds.lib"
        cdslib.write_text("DEFINE MyLib %s\n" % lib, encoding="utf-8")
        task = root / "task"
        (task / "in").mkdir(parents=True)
        (task / "in" / "demo.cdl").write_text(CDL, encoding="utf-8")
        (task / "demo.spectre").write_text(SPEC, encoding="utf-8")
        (task / "demo.spectre.pex").write_text("* pex\n", encoding="utf-8")
        (task / "demo.spectre.pxi").write_text("* pxi\n", encoding="utf-8")
        job = {"task_dir": str(task), "cell": cell,
               "spec": {"technology": "t12", "format": "spectre"}}
        body = {"lib": "MyLib", "cdslib": str(cdslib),
                "view_name": "pex88_spectre_tran_typical_p27C"}
        return lib, cell, job, body

    def test_fallback_text_view_when_tool_missing(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            lib, cell, job, body = self._setup(root)
            with mock.patch("pex88.views.shutil.which", return_value=None):
                result = views.create(job, {"default_technology": "t12"}, body)
            view = lib / cell / "pex88_spectre_tran_typical_p27C"
            self.assertFalse(result["ade_ready"])
            self.assertEqual(result["view_kind"], "text")
            self.assertEqual(sorted(result["companions"]),
                             ["demo.spectre.pex", "demo.spectre.pxi"])
            self.assertTrue((view / "demo.spectre.pex").is_file())
            self.assertTrue((view / "demo.spectre.pxi").is_file())
            self.assertTrue((view / "netlist").is_file())
            self.assertIn("subckt demo ( A VDD VSS Y )",
                          (view / "netlist").read_text(encoding="utf-8"))

    def test_cds_text_to_5x_view(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            lib, cell, job, body = self._setup(root)

            def fake_run(cmd, **kwargs):
                name = cmd[cmd.index("-VIEW") + 1]
                target = lib / cell / name
                target.mkdir(parents=True, exist_ok=True)
                (target / "netlist.oa").write_text("oa", encoding="utf-8")
                return types.SimpleNamespace(returncode=0)

            with mock.patch("pex88.views.shutil.which",
                            return_value="/bin/cdsTextTo5x"), \
                    mock.patch("pex88.views.subprocess.run", side_effect=fake_run):
                result = views.create(job, {"default_technology": "t12"}, body)
            view = lib / cell / "pex88_spectre_tran_typical_p27C"
            self.assertTrue(result["ade_ready"])
            self.assertEqual(result["view_kind"], "oa")
            self.assertTrue((view / "netlist.oa").is_file())
            self.assertTrue((view / "spectre.scs").is_file())
            self.assertIn("subckt demo ( A VDD VSS Y )",
                          (view / "netlist").read_text(encoding="utf-8"))


if __name__ == "__main__":
    unittest.main()
