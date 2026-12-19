"""Offline checks for the Calibre deck patcher and technology catalogue."""

import shutil
import tempfile
import unittest
from pathlib import Path

from pex88.backends.calibre import (_apply_filters, _extraction_mode, _gf22_deck,
                                    _link_or_copy, _merge_into, _netlist_format,
                                    _patch_tsmc_deck, _resolve_output, _run_tsmc,
                                    _stage_rules, _xcell_hits, xcell_hits_for)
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


EXCLUDE_DECK = DECK.replace(
    'PEX NETLIST "net.dist"',
    'PEX EXTRACT EXCLUDE "VDD" "AVDD" "VD33"\nPEX NETLIST "net.dist"')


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

    def test_gate_level_never_touches_lvs_gate_recognition(self):
        # issue #1: gate/transistor level is an extraction setting; the LVS
        # RECOGNIZE GATES line belongs to LVS and must stay as the deck has it.
        for level in ("transistor", "gate"):
            text = _patch_tsmc_deck(DECK, "Top", "dspf", level)
            self.assertIn("LVS RECOGNIZE GATES              NONE", text)
        text = _patch_tsmc_deck(DECK.replace("LVS RECOGNIZE GATES              NONE", ""),
                                "Top", "dspf", "gate")
        self.assertNotIn("RECOGNIZE GATES", text)

    def test_source_names_and_no_power_exclude(self):
        text = _patch_tsmc_deck(EXCLUDE_DECK, "Top", "dspf", "transistor")
        self.assertIn('PEX NETLIST "out/Top.dspf" DSPF SOURCENAMES GROUND VSS LOCATION RCNAMED', text)
        self.assertNotIn("LAYOUTNAMES", text)
        self.assertIn('//PEX EXTRACT EXCLUDE "VDD" "AVDD" "VD33"', text)
        self.assertNotIn("\nPEX EXTRACT EXCLUDE", text)

    def test_gf22_source_names_and_no_power_exclude(self):
        template = ('PEX EXTRACT EXCLUDE "VDD" "VSS"\n'
                    'PEX EXTRACT TEMPERATURE 25\n'
                    'PEX NETLIST "x.spf" DSPF LAYOUTNAMES RCNAMED LOCATION\n'
                    '<layout.gds> <topcell> <source.cdl> <beol_stack> <corner>\n')
        text = _gf22_deck(template, "Top", "stack", "nominal", "dspf", 27)
        self.assertIn('SOURCENAMES RCNAMED LOCATION', text)
        self.assertNotIn("LAYOUTNAMES", text)
        self.assertIn('//PEX EXTRACT EXCLUDE "VDD" "VSS"', text)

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
        from unittest import mock
        cfg = {"out_root": "/work/tester/PEX88", "technologies": {}}
        from pex88 import profile
        with mock.patch.object(profile, "allowed_technologies", return_value=["gf45", "t28", "t12", "gf22"]):
            with mock.patch.dict("os.environ", {"PEX88_HOST": "pexhost"}):
                items = {item["id"]: item for item in public_technologies(cfg)}
        self.assertEqual(set(items), {"gf45", "t28", "t12", "gf22"})

        self.assertEqual(items["gf45"]["label"], "GF45 (45spclo)")
        self.assertEqual(items["t28"]["label"], "T28 (tsmcN28)")
        self.assertEqual(items["t12"]["label"], "T12 (tsmcN12)")
        self.assertEqual(items["gf22"]["label"], "GF22 (cmos22fdsoi)")
        self.assertEqual([f["id"] for f in items["t28"]["formats"]],
                         ["dspf", "spectre", "calibreview"])
        self.assertEqual([f["id"] for f in items["t12"]["formats"]],
                         ["dspf", "spectre", "calibreview"])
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


class TemperatureDefaults(unittest.TestCase):
    def test_gf22_deck_keeps_explicit_zero_temperature(self):
        template = '''PEX EXTRACT TEMPERATURE -12.5
PEX NETLIST "x.spf" DSPF LAYOUTNAMES
<layout.gds> <topcell> <source.cdl> <beol_stack> <corner>
'''
        text = _gf22_deck(template, "Top", "stack", "nominal", "dspf", 0)
        self.assertIn("PEX EXTRACT TEMPERATURE 0", text.splitlines())

    def test_tsmc_pex_deck_overrides_existing_temperature(self):
        from unittest import mock
        from pex88.backends import calibre

        synthetic = DECK.replace("tvf::VERBATIM {", 'tvf::VERBATIM {\nPEX EXTRACT TEMPERATURE 25')
        with (mock.patch.object(Path, "is_file", return_value=True),
              mock.patch.object(Path, "read_text", return_value=synthetic),
              mock.patch.object(Path, "mkdir"),
              mock.patch.object(Path, "write_text", autospec=True) as write,
              mock.patch.object(calibre, "_copy"),
              mock.patch.object(calibre, "_include_source_added"),
              mock.patch.object(calibre, "_stage_rules")):
            calibre._stage_tsmc(Path("synthetic-task"), {"settings": {"deck": "pdk/wrapper"}},
                                "Top", "dspf", "transistor", "t28", temp=0)
        pex = write.call_args.args[1]
        self.assertEqual([line for line in pex.splitlines() if line.startswith("PEX EXTRACT TEMPERATURE")],
                         ["PEX EXTRACT TEMPERATURE 0"])

    def test_calibre_runner_keeps_zero_and_defaults_only_when_missing(self):
        from contextlib import ExitStack
        from unittest import mock
        from pex88.backends import calibre

        cases = (({"temp": 0}, 0), ({"temp": None}, 27), ({}, 27))
        tech = {"id": "t28", "default_temp": 27, "default_format": "dspf",
                "default_level": "transistor", "default_threads": 4,
                "backend_flavor": "tsmc", "default_corner": "nominal", "settings": {}}
        task = Path("/tmp/pex88-temp")
        output = task / "out" / "Top.dspf"
        report = task / "lvs" / "lvs.report"
        for spec, expected in cases:
            with self.subTest(spec=spec), ExitStack() as stack:
                stack.enter_context(mock.patch.object(calibre, "technology", return_value=tech))
                stack.enter_context(mock.patch.object(calibre, "_prepare", return_value=(task, Path("gds"), Path("cdl"), {"name": "Top"})))
                stage = stack.enter_context(mock.patch.object(calibre, "_stage_tsmc"))
                stack.enter_context(mock.patch.object(calibre, "_run_tsmc"))
                stack.enter_context(mock.patch.object(calibre, "_resolve_output", return_value=output))
                stack.enter_context(mock.patch.object(calibre, "_tidy_lvs"))
                paths = stack.enter_context(mock.patch.object(calibre, "paths"))
                paths.lvs_report.return_value = report
                stack.enter_context(mock.patch.object(Path, "is_file", return_value=True))
                stack.enter_context(mock.patch.object(Path, "stat", return_value=mock.Mock(st_size=1)))
                stack.enter_context(mock.patch.object(calibre, "_log"))
                job = {"task_dir": str(task), "spec": dict(spec, technology="t28")}
                calibre.run(job, {}, lambda **kw: None, "t28")
                self.assertEqual(stage.call_args.args[6], expected)


class CornerOutput(unittest.TestCase):
    def resolve(self, entries, **options):
        from unittest import mock

        root = Path("synthetic-task")
        out = root / "out"
        files = {root / name: size for name, size in entries.items()}
        with (mock.patch.object(Path, "is_dir", lambda p: p == out),
              mock.patch.object(Path, "is_file", lambda p: p in files),
              mock.patch.object(Path, "exists", lambda p: p in files),
              mock.patch.object(Path, "stat", lambda p: mock.Mock(st_size=files[p])),
              mock.patch.object(Path, "rename") as rename):
            output = _resolve_output(root, "INV", options.pop("ext", "dspf"), **options)
            return output, rename.call_args

    def test_exact_name_ignores_undeclared_files(self):
        output, moved = self.resolve({"out/INV.dspf": 1, "out/INV_aux.dspf": 500})
        self.assertEqual(output.name, "INV.dspf")
        self.assertIsNone(moved)

    def test_declared_corner_ignores_larger_other_corner_and_aux(self):
        output, moved = self.resolve({"out/INV_CCworst.dspf": 1,
                                      "out/INV_CCbest.dspf": 200,
                                      "out/INV_aux.dspf": 500},
                                     suffixes=["_CCworst"], corner="cworst")
        self.assertEqual(output.name, "INV.dspf")
        self.assertEqual(moved.args[0], output)

    def test_ambiguous_declared_outputs_are_rejected(self):
        with self.assertRaisesRegex(ToolError, "Ambiguous"):
            self.resolve({"out/INV.dspf": 1, "out/INV_CCworst.dspf": 5},
                         suffixes=["_CCworst"])

    def test_only_other_corner_and_aux_are_rejected(self):
        with self.assertRaisesRegex(ToolError, "No declared"):
            self.resolve({"out/INV_CCbest.dspf": 100, "out/INV_aux.dspf": 500},
                         suffixes=["_CCworst"], corner="cworst")

    def test_empty_declared_file_is_rejected(self):
        with self.assertRaisesRegex(ToolError, "empty"):
            self.resolve({"out/INV.dspf": 0})

    def test_gf22_exact_root_file_moves_into_out(self):
        output, moved = self.resolve({"INV.dspf": 1}, from_root=True)
        self.assertEqual(output.parent.name, "out")
        self.assertEqual(moved.args[0], output)

    def test_spectre_preserves_emitted_basename_for_companions(self):
        output, moved = self.resolve({"out/INV_CCworst.spectre": 1},
                                     ext="spectre", suffixes=["_CCworst"])
        self.assertEqual(output.name, "INV_CCworst.spectre")
        self.assertIsNone(moved)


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


class XcellMerge(unittest.TestCase):
    def test_extra_entries_go_first_and_duplicates_drop(self):
        with tempfile.TemporaryDirectory() as tmp:
            dst = Path(tmp) / "xcell"
            dst.write_text("pdk_dev\n", encoding="utf-8")
            extra = Path(tmp) / "extra.xcell"
            extra.write_text("# user list\npdk_dev\nstd_inv\nstd_nand # comment\n", encoding="utf-8")
            _merge_into(dst, [extra])
            self.assertEqual(dst.read_text(encoding="utf-8").splitlines(),
                             ["pdk_dev", "std_inv", "std_nand"])

    def test_missing_extra_list_raises(self):
        with tempfile.TemporaryDirectory() as tmp:
            dst = Path(tmp) / "xcell"
            dst.write_text("pdk_dev\n", encoding="utf-8")
            with self.assertRaises(ToolError):
                _merge_into(dst, [Path(tmp) / "nope.xcell"])


class XcellHits(unittest.TestCase):
    CDL = """* comment
.SUBCKT top a b
X1 a b cfmom_2t w=50n
X2 b a std_inv
X3 a b CFMOM_2T w=50n
.ENDS
"""

    def test_counts_instances_case_insensitively(self):
        hits = _xcell_hits(self.CDL, "cfmom_2t\n")
        self.assertEqual(hits, {"cfmom_2t": 1, "CFMOM_2T": 1})

    def test_glob_patterns_match(self):
        hits = _xcell_hits(self.CDL, "cfmom*\n")
        self.assertEqual(sum(hits.values()), 2)

    def test_no_patterns_no_hits(self):
        self.assertEqual(_xcell_hits(self.CDL, "# empty\n"), {})


class RunTsmcLists(unittest.TestCase):
    def _run(self, level, hcell=True):
        from unittest import mock

        with tempfile.TemporaryDirectory() as tmp:
            task = Path(tmp)
            (task / "decks").mkdir()
            (task / "pdk").mkdir()
            (task / "pdk" / "xcell").write_text("pdk_dev\n", encoding="utf-8")
            if hcell:
                (task / "pdk" / "hcell").write_text("std_inv*\n", encoding="utf-8")
            (task / "decks" / "lvs.deck").write_text("", encoding="utf-8")
            (task / "decks" / "pex.deck").write_text("", encoding="utf-8")
            (task / "logs").mkdir()
            (task / "logs" / "run.log").write_text("LVS completed. CORRECT\n", encoding="utf-8")
            (task / "svdb").mkdir()

            calls = []

            def fake_run(cmd, task_dir, cfg, update, env=None, stdin_path=None):
                calls.append(list(cmd))
                return ""

            extra = {"hcell": str(task / "pdk" / "hcell")} if hcell else {}
            with mock.patch("pex88.backends.calibre._run", side_effect=fake_run), \
                    mock.patch("pex88.backends.calibre.profile.tool_command", return_value="calibre"):
                _run_tsmc(task, cfg(), lambda **kw: None, "t28", 4, "dspf", level, **extra)
            return calls

    def test_transistor_keeps_the_old_command_line(self):
        calls = self._run("transistor")
        lvs, phdb, pdb, fmt = calls
        # v0.8.8 always passed -xcell to LVS; that must not regress.
        self.assertIn("-xcell", lvs)
        for argv in calls:
            self.assertNotIn("-hcell", argv)
            self.assertNotIn("-g", argv)
        for argv in (phdb, pdb, fmt):
            self.assertNotIn("-xcell", argv)

    def test_gate_black_boxes_devices(self):
        calls = self._run("gate")
        lvs, phdb, pdb, fmt = calls
        for argv in (lvs, phdb, fmt):
            self.assertIn("-xcell", argv)
        self.assertIn("-hcell", lvs)
        self.assertIn("-hcell", phdb)
        # Calibre rejects -hcell together with -fmt
        self.assertNotIn("-hcell", fmt)
        self.assertIn("-xcell", pdb)
        self.assertIn("-g", fmt)

    def test_gate_without_hcell_list_is_allowed(self):
        calls = self._run("gate", hcell=False)
        for argv in calls:
            self.assertNotIn("-hcell", argv)


class ExtractionModeTests(unittest.TestCase):
    def test_parses_both_modes(self):
        self.assertEqual(_extraction_mode("//  PEX EXTRACTION MODE: GATE-LEVEL\n"), "GATE-LEVEL")
        self.assertEqual(
            _extraction_mode("noise\n//  PEX EXTRACTION MODE: FLAT-(TRANSISTOR LEVEL)\n"),
            "FLAT-(TRANSISTOR LEVEL)")
        self.assertEqual(_extraction_mode(""), "")


class XcellPreflightTests(unittest.TestCase):
    def test_matches_pdk_list_for_both_families(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            deckdir = root / "lvs"
            deckdir.mkdir()
            (deckdir / "xcell").write_text(
                "# comment\ncfmom_2t_p80\n"
                "mimcap_sin_*\tmimcap_sin\t-PCDEF -I\n", encoding="utf-8")
            cdl = root / "top.cdl"
            cdl.write_text(
                ".SUBCKT top PLUS MINUS\n"
                "X0 PLUS MINUS cfmom_2t_p80 nr=24 lr=1u\n"
                "X1 PLUS MINUS mimcap_sin_10m_u w=1u l=1u\n"
                ".ENDS\n"
                ".SUBCKT helper PLUS MINUS\n"
                "X0 PLUS MINUS cfmom_2t_p80\n"
                ".ENDS\n", encoding="utf-8")
            tech = {"settings": {"deck": str(deckdir / "calibre.lvs")}}
            self.assertEqual(xcell_hits_for(tech, cdl),
                             {"cfmom_2t_p80": 1, "mimcap_sin_10m_u": 1})
            self.assertEqual(xcell_hits_for({"settings": {}}, cdl), {})
