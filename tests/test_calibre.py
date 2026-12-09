"""Offline checks for the Calibre deck patcher and technology catalogue."""

import shutil
import tempfile
import unittest
from pathlib import Path

from pex88.backends.calibre import (_apply_filters, _gf22_deck, _link_or_copy,
                                    _netlist_format, _patch_tsmc_deck,
                                    _resolve_output, _stage_rules)
from pex88.config import DEFAULTS
from pex88.technologies import DEFAULT_TECHNOLOGY, public_technologies, technology
from pex88.util import ToolError


DECK = '''#!tvf
tvf::VERBATIM {
LAYOUT PRIMARY "lvs_top"
LAYOUT PATH "lvs_top.gds"
SOURCE PRIMARY "lvs_top"
SOURCE PATH "lvs_top.cdl"
LVS REPORT "lvs.rep"
LVS RECOGNIZE GATES              NONE
PEX NETLIST "net.dist" HSPICE LAYOUTNAMES GROUND VSS LOCATION RCNAMED
PEX NETLIST SIMPLE "net.simple" HSPICE LAYOUTNAMES LOCATION RCNAMED
PEX REPORT DISTRIBUTED none
}
'''


def cfg():
    value = dict(DEFAULTS)
    value["out_root"] = "/work/tester/PEX88"
    return value


class DeckPatch(unittest.TestCase):
    def test_formats_and_inputs(self):
        for fmt, keyword, ext in (("dspf", "DSPF", "dspf"),
                                  ("spectre", "SPECTRE", "spectre"),
                                  ("calibreview", "CALIBREVIEW", "calibreview")):
            with self.subTest(fmt=fmt):
                text = _patch_tsmc_deck(DECK, "Top", fmt, "transistor")
                self.assertIn('LAYOUT PRIMARY "Top"', text)
                self.assertIn('SOURCE PATH "in/Top.cdl"', text)
                self.assertIn('PEX NETLIST "out/Top.%s" %s' % (ext, keyword), text)
                self.assertIn('LVS REPORT "lvs/lvs.report"', text)
                self.assertIn("//PEX NETLIST SIMPLE", text)

    def test_gate_level_switch(self):
        text = _patch_tsmc_deck(DECK, "Top", "dspf", "gate")
        self.assertIn("LVS RECOGNIZE GATES              ALL", text)
        with self.assertRaisesRegex(ToolError, "no 'LVS RECOGNIZE GATES"):
            _patch_tsmc_deck(DECK.replace("LVS RECOGNIZE GATES              NONE", ""),
                             "Top", "dspf", "gate")

    def test_missing_output_line_fails_loudly(self):
        with self.assertRaisesRegex(ToolError, "PEX NETLIST"):
            _patch_tsmc_deck(DECK.replace('PEX NETLIST "net.dist"', 'PEX NETLIST "other"'),
                             "Top", "dspf", "transistor")

    def test_lvs_filter_injection(self):
        text = _apply_filters(DECK, ["egncap OPEN"])
        self.assertIn('LVS REPORT "lvs.rep"\nLVS FILTER egncap OPEN\n', text)
        self.assertEqual(_apply_filters(DECK, []), DECK)
        with self.assertRaisesRegex(ToolError, "egncap OPEN"):
            _apply_filters(DECK, ["egncap"])
        with self.assertRaisesRegex(ToolError, "no LVS REPORT"):
            _apply_filters(DECK.replace("LVS REPORT", "LVS REPRT"), ["egncap OPEN"])

    def test_gf22_temperature_override(self):
        template = '''PEX EXTRACT TEMPERATURE 25
PEX NETLIST "x.spf" DSPF LAYOUTNAMES
<layout.gds> <topcell> <source.cdl> <beol_stack> <corner>
'''
        text = _gf22_deck(template, "Top", "stack", "nominal", "dspf", 27)
        self.assertIn("PEX EXTRACT TEMPERATURE 27", text)
        self.assertIn('"Top.dspf" DSPF', text)

    def test_format_map(self):
        self.assertEqual(_netlist_format("dspf"), ("DSPF", "dspf"))
        self.assertEqual(_netlist_format("calibreview"), ("CALIBREVIEW", "calibreview"))
        with self.assertRaises(KeyError):
            _netlist_format("unknown")


class RuleStaging(unittest.TestCase):
    def test_large_rule_is_linked_not_copied(self):
        with tempfile.TemporaryDirectory() as tmp:
            src = Path(tmp) / "rules_MGC_DP_typical.ptf"
            dst = Path(tmp) / "task" / src.name
            dst.parent.mkdir()
            src.write_bytes(b"ptf" * 1024)
            _link_or_copy(src, dst)
            self.assertEqual(src.stat().st_ino, dst.stat().st_ino)
            self.assertEqual(dst.read_bytes(), src.read_bytes())
            src.unlink()
            self.assertTrue(dst.is_file())
            self.assertEqual(dst.read_bytes(), b"ptf" * 1024)

    def test_existing_destination_is_replaced(self):
        with tempfile.TemporaryDirectory() as tmp:
            src = Path(tmp) / "rules.ptf"
            dst = Path(tmp) / "rules.ptf.copy"
            src.write_bytes(b"new")
            dst.write_bytes(b"old")
            _link_or_copy(src, dst)
            self.assertEqual(dst.read_bytes(), b"new")

    def test_stage_rules_links_when_old_path_is_gone(self):
        with tempfile.TemporaryDirectory() as tmp:
            src = Path(tmp) / "pdk" / "rules"
            src.parent.mkdir()
            src.write_text("include /opt/pdk/TSMC/xrc_mapping\n", encoding="utf-8")
            task = Path(tmp) / "task"
            task.mkdir()
            dst = _stage_rules({"rules": str(src),
                                "rules_rewrite_from": "/home/library/TSMC",
                                "rules_rewrite_to": "/opt/pdk/TSMC"}, task)
            self.assertTrue(dst.is_symlink() or dst.stat().st_ino == src.stat().st_ino)
            self.assertIn("/opt/pdk/TSMC", dst.read_text(encoding="utf-8"))

    def test_stage_rules_rewrites_when_old_path_exists(self):
        with tempfile.TemporaryDirectory() as tmp:
            src = Path(tmp) / "pdk" / "rules"
            src.parent.mkdir()
            src.write_text("include /home/library/TSMC/xrc_mapping\n", encoding="utf-8")
            task = Path(tmp) / "task"
            task.mkdir()
            dst = _stage_rules({"rules": str(src),
                                "rules_rewrite_from": "/home/library/TSMC",
                                "rules_rewrite_to": "/opt/pdk/TSMC"}, task)
            self.assertFalse(dst.is_symlink())
            self.assertIn("/opt/pdk/TSMC", dst.read_text(encoding="utf-8"))
            self.assertNotIn("/home/library/TSMC", dst.read_text(encoding="utf-8"))


class Catalogue(unittest.TestCase):
    def test_labels_and_formats(self):
        self.assertEqual(DEFAULT_TECHNOLOGY, "gf45")
        items = {item["id"]: item for item in public_technologies(cfg())}
        self.assertEqual(set(items), {"gf45", "t28", "t12", "gf22"})
        self.assertEqual(items["gf45"]["label"], "GF45 (45SPCLO)")
        self.assertEqual(items["t28"]["label"], "T28 (tsmcN28)")
        self.assertEqual(items["t12"]["label"], "T12 (tsmcN12)")
        self.assertEqual(items["gf22"]["label"], "GF22 (cmos22fdsoi)")
        self.assertEqual([f["id"] for f in items["t28"]["formats"]],
                         ["dspf", "spectre", "calibreview"])
        self.assertEqual([f["id"] for f in items["t12"]["formats"]],
                         ["dspf", "spectre"])
        self.assertEqual([v["id"] for v in items["gf22"]["levels"]], ["transistor"])
        for tech_id, name in (("t28", "tsmcN28.layermap"),
                              ("t12", "tsmcN12.layermap"),
                              ("gf22", "cmos22fdsoi_tech_9M_2Mx_5Cx_2Ix_LB.layermap")):
            self.assertTrue(items[tech_id]["settings"]["layer_map"].endswith(name))
        for tech_id in ("gf45", "t28", "t12", "gf22"):
            self.assertEqual(items[tech_id]["default_temp"], 27)
        self.assertTrue(items["gf45"]["out_root"].replace("\\", "/").endswith("/PEX88/GF45"))
        self.assertTrue(items["t28"]["out_root"].replace("\\", "/").endswith("/PEX88/T28"))

    def test_site_override_and_default_corner(self):
        value = cfg()
        value["technologies"] = {"t28": {"settings": {"deck": "/other/calibre.rcx"}}}
        item = technology(value, "t28")
        self.assertEqual(item["settings"]["deck"], "/other/calibre.rcx")
        self.assertEqual(item["settings"]["rules"][:1], "/")
        self.assertEqual(technology(value, "t12")["default_corner"], "typical")


class CornerOutput(unittest.TestCase):
    def setUp(self):
        self.task = Path(tempfile.mkdtemp(prefix="pex88-out-", dir=Path(__file__).parent))

    def tearDown(self):
        shutil.rmtree(self.task, ignore_errors=True)

    def test_exact_name_wins(self):
        (self.task / "INV.dspf").write_text("a", encoding="utf-8")
        (self.task / "INV_CCworst.dspf").write_text("bb", encoding="utf-8")
        self.assertEqual(_resolve_output(self.task, "INV", "dspf").name, "INV.dspf")

    def test_corner_suffix_is_adopted(self):
        (self.task / "INV_CCworst.dspf").write_text("netlist", encoding="utf-8")
        out = _resolve_output(self.task, "INV", "dspf")
        self.assertEqual(out.name, "INV.dspf")
        self.assertEqual(out.read_text(encoding="utf-8"), "netlist")
        self.assertFalse((self.task / "INV_CCworst.dspf").exists())

    def test_missing_stays_missing(self):
        self.assertFalse(_resolve_output(self.task, "INV", "dspf").exists())

    def test_root_file_moves_into_out(self):
        (self.task / "out").mkdir()
        (self.task / "INV.dspf").write_text("netlist", encoding="utf-8")
        out = _resolve_output(self.task, "INV", "dspf")
        self.assertEqual(out, self.task / "out" / "INV.dspf")
        self.assertTrue(out.is_file())
        self.assertFalse((self.task / "INV.dspf").exists())


if __name__ == "__main__":
    unittest.main()


class Dispatch(unittest.TestCase):
    def test_gf45_uses_the_starrc_backend(self):
        from unittest import mock
        from pex88 import core

        cfg = {"out_root": "/tmp/pex88-dispatch", "technologies": {}}
        job = {"id": "x", "spec": {"technology": "gf45"}}
        with mock.patch.object(core, "run_gf45", return_value="starrc") as gf45, \
                mock.patch("pex88.backends.calibre.run", return_value="calibre") as cal:
            self.assertEqual(core.run_job(job, cfg, lambda **kw: None), "starrc")
        self.assertTrue(gf45.called)
        self.assertFalse(cal.called)

    def test_t28_uses_the_calibre_backend(self):
        from unittest import mock
        from pex88 import core

        cfg = {"out_root": "/tmp/pex88-dispatch", "technologies": {}}
        job = {"id": "x", "spec": {"technology": "t28"}}
        with mock.patch.object(core, "run_gf45", return_value="starrc") as gf45, \
                mock.patch("pex88.backends.calibre.run", return_value="calibre") as cal:
            self.assertEqual(core.run_job(job, cfg, lambda **kw: None), "calibre")
        self.assertFalse(gf45.called)
        self.assertTrue(cal.called)
