"""Checks for post-sim view naming and text-view creation."""

import copy
import shutil
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from pex88 import views
from pex88.config import DEFAULTS
from pex88.util import ToolError


class Naming(unittest.TestCase):
    def test_gf45_keeps_level_and_corner(self):
        self.assertEqual(views.default_view_name("gf45", "dspf", "transistor", "nominal", 27),
                         "pex88_dspf_tran_nominal_p27C")
        self.assertEqual(views.default_view_name("gf45", "dspf", "transistor", "FuncCmax", -40),
                         "pex88_dspf_tran_FuncCmax_n40C")
        # Old GF45 job specs may carry no level; it must still be labelled.
        self.assertEqual(views.default_view_name("gf45", "dspf", None, "nominal", 27),
                         "pex88_dspf_tran_nominal_p27C")

    def test_calibre_keeps_level_and_corner(self):
        self.assertEqual(views.default_view_name("t28", "dspf", "transistor", "nominal", 27),
                         "pex88_dspf_tran_nominal_p27C")
        # Old specs without a level must still carry the tag.
        self.assertEqual(views.default_view_name("t28", "dspf", None, "nominal", 27),
                         "pex88_dspf_tran_nominal_p27C")
        self.assertEqual(views.default_view_name("t12", "spectre", "gate", "cworst", 80),
                         "pex88_spectre_gate_cworst_p80C")
        self.assertEqual(views.default_view_name("t12", "calibreview", "gate", "typical", None),
                         "pex88_calibre_gate_typical_p27C")
        self.assertEqual(views.default_view_name("gf22", "dspf", "transistor", "FuncRCmax", 27),
                         "pex88_dspf_tran_FuncRCmax_p27C")


class Creation(unittest.TestCase):
    def setUp(self):
        self.root = Path(tempfile.mkdtemp(prefix="pex88-views-"))
        self.lib = self.root / "worklib"
        self.cell = self.lib / "INV"
        self.cell.mkdir(parents=True)
        self.task = self.root / "task"
        (self.task / "in").mkdir(parents=True)
        self.cdslib = self.root / "cds.lib"
        self.cdslib.write_text("DEFINE worklib %s\n" % self.lib, encoding="utf-8")

    def tearDown(self):
        shutil.rmtree(self.root, ignore_errors=True)

    def job(self, fmt, tech="t28", level="transistor"):
        ext = "spf" if tech == "gf45" else fmt
        (self.task / ("INV.%s" % ext)).write_text("// netlist\n", encoding="utf-8")
        return {"cell": "INV", "task_dir": str(self.task),
                "spec": {"technology": tech, "format": fmt, "level": level,
                         "cell": "INV", "lib": "worklib", "cdslib": str(self.cdslib),
                         "corner": "nominal", "temp": 27}}

    def fake_dspf2oa(self):
        def fake_run(cmd, cwd, stdout, stderr, timeout):
            self.assertIn("dspf2oa", cmd[0])
            self.assertIn("--file", cmd)
            view = self.cell / cmd[cmd.index("--view") + 1]
            view.mkdir(parents=True, exist_ok=True)
            for name in ("layout.oa", "detailed_rc.oa", "data.dm"):
                (view / name).write_bytes(b"oa")
            (view / "master.tag").write_text(
                "-- Master.tag File, Rev:1.0\nlayout.oa\n", encoding="utf-8")
            return mock.Mock(returncode=0)
        return (mock.patch("pex88.views.shutil.which", return_value="/usr/bin/dspf2oa"),
                mock.patch("pex88.views.subprocess.run", side_effect=fake_run))

    def test_gf45_dspf_builds_oa(self):
        job = self.job("dspf", tech="gf45")
        which, run = self.fake_dspf2oa()
        with which, run:
            result = views.create(job, DEFAULTS, {})
        view = self.cell / "pex88_dspf_tran_nominal_p27C"
        self.assertTrue((view / "layout.oa").is_file())
        self.assertEqual((view / "design.dspf").read_text(encoding="utf-8"), "// netlist\n")
        self.assertIn("layout.oa", (view / "master.tag").read_text(encoding="utf-8"))
        self.assertEqual(result["master"].replace("\\", "/").split("/")[-1], "layout.oa")

    def test_calibre_dspf_builds_oa_and_keeps_dspf(self):
        job = self.job("dspf")

        def fake_run(cmd, cwd, stdout, stderr, timeout):
            self.assertIn("dspf2oa", cmd[0])
            self.assertIn("--file", cmd)
            view = self.cell / cmd[cmd.index("--view") + 1]
            view.mkdir(parents=True, exist_ok=True)
            for name in ("layout.oa", "detailed_rc.oa", "data.dm"):
                (view / name).write_bytes(b"oa")
            (view / "master.tag").write_text(
                "-- Master.tag File, Rev:1.0\nlayout.oa\n", encoding="utf-8")
            return mock.Mock(returncode=0)

        with mock.patch("pex88.views.shutil.which", return_value="/usr/bin/dspf2oa"), \
                mock.patch("pex88.views.subprocess.run", side_effect=fake_run):
            result = views.create(job, DEFAULTS, {})
        self.assertTrue(result["master"].endswith("layout.oa"))
        view = self.cell / "pex88_dspf_tran_nominal_p27C"
        self.assertTrue((view / "layout.oa").is_file())
        self.assertTrue((view / "design.dspf").is_file())
        self.assertEqual((view / "design.dspf").read_text(encoding="utf-8"),
                         "// netlist\n")
        self.assertIn("layout.oa", (view / "master.tag").read_text(encoding="utf-8"))
        self.assertEqual(result["master"].replace("\\", "/").split("/")[-1], "layout.oa")

    def test_spectre_text_view(self):
        job = self.job("spectre")
        views.create(job, DEFAULTS, {"view_name": "pex88_spectre"})
        view = self.cell / "pex88_spectre"
        self.assertTrue((view / "netlist").is_file())
        self.assertIn("netlist", (view / "master.tag").read_text(encoding="utf-8"))

    def cfg_with_cellmap(self):
        cmap = self.root / "calview.cellmap"
        cmap.write_text("; cellmap\n", encoding="utf-8")
        cfg = copy.deepcopy(DEFAULTS)
        cfg["technologies"] = {"t28": {"settings": {"calview_cellmap": str(cmap)}}}
        return cfg

    def test_calibreview_runs_fdiba(self):
        job = self.job("calibreview")
        cfg = self.cfg_with_cellmap()

        def fake_run(cmd, cwd, stdout, stderr, timeout):
            self.assertIn("fdiBA", cmd)
            self.assertIn("-calibreView", cmd)
            self.assertIn("-cellMap", cmd)
            view = self.cell / cmd[cmd.index("-oaView") + 1]
            view.mkdir(parents=True, exist_ok=True)
            (view / "sch.oa").write_bytes(b"oa")
            (view / "master.tag").write_text(
                "-- Master.tag File, Rev:1.0\nsch.oa\n", encoding="utf-8")
            return mock.Mock(returncode=0)

        with mock.patch("pex88.views.subprocess.run", side_effect=fake_run):
            result = views.create(job, cfg, {"view_name": "pex88_calibre"})
        self.assertTrue((self.cell / "pex88_calibre" / "sch.oa").is_file())
        self.assertEqual(result["master"].replace("\\", "/").split("/")[-1], "sch.oa")

    def test_calibreview_failure_restores_previous_view(self):
        job = self.job("calibreview")
        cfg = self.cfg_with_cellmap()
        target = self.cell / "pex88_calibre"
        target.mkdir()
        old = target / "sch.oa"
        old.write_bytes(b"old-view")

        def failed_run(cmd, cwd, stdout, stderr, timeout):
            raise RuntimeError("simulated CalibreView failure")

        with mock.patch("pex88.views.subprocess.run", side_effect=failed_run):
            with self.assertRaisesRegex(RuntimeError, "simulated"):
                views.create(job, cfg, {"view_name": "pex88_calibre", "overwrite": True})
        self.assertEqual(old.read_bytes(), b"old-view")
        self.assertFalse(list(self.cell.glob("pex88_calibre.pex88bak.*")))

    def test_t12_offers_calibreview_with_pdk_cellmap(self):
        from pex88 import technologies

        t12 = technologies.technology(DEFAULTS, "t12")
        self.assertIn("calibreview", [item["id"] for item in t12["formats"]])
        cellmap = (t12.get("settings") or {}).get("calview_icellmap") or ""
        self.assertTrue(cellmap.replace("\\", "/").endswith("iDeck/RCX/icellmap.yaml"))
        job = self.job("calibreview", tech="t12")
        info = views.inspect(job, DEFAULTS, {})
        self.assertEqual(info["format"], "calibreview")
        self.assertFalse(info["exists"])

    def test_existing_view_needs_overwrite(self):
        job = self.job("spectre")
        views.create(job, DEFAULTS, {"view_name": "v1"})
        again = views.create(job, DEFAULTS, {"view_name": "v1"})
        self.assertTrue(again["exists"])
        self.assertNotIn("created", again)
        (self.task / "INV.spectre").write_text("// newer netlist\n", encoding="utf-8")
        done = views.create(job, DEFAULTS, {"view_name": "v1", "overwrite": True})
        self.assertIn("created", done)
        self.assertEqual((self.cell / "v1" / "netlist").read_text(encoding="utf-8"),
                         "// newer netlist\n")

    def test_gf45_source_is_spf(self):
        job = self.job("dspf", tech="gf45")
        which, run = self.fake_dspf2oa()
        with which, run:
            result = views.create(job, DEFAULTS, {})
        self.assertEqual(result["view_name"], "pex88_dspf_tran_nominal_p27C")
        self.assertEqual(result["view_type"], "DSPF")
        self.assertEqual((self.task / "INV.spf").read_text(encoding="utf-8"),
                         "// netlist\n")


class SourceLookup(unittest.TestCase):
    """_source_file must follow the task layout, not a flat-root assumption."""

    def test_finds_dspf_in_out_dir(self):
        with tempfile.TemporaryDirectory() as tmp:
            task = Path(tmp)
            (task / "decks").mkdir()
            (task / "out").mkdir()
            dspf = task / "out" / "INV.dspf"
            dspf.write_text("x", encoding="utf-8")
            job = {"task_dir": str(task), "cell": "INV", "spec": {}, "outputs": {}}
            cell, path = views._source_file(job, "t28", "dspf")
            self.assertEqual(cell, "INV")
            self.assertEqual(path, dspf)

    def test_prefers_recorded_output_and_gf45_spf(self):
        with tempfile.TemporaryDirectory() as tmp:
            task = Path(tmp)
            (task / "decks").mkdir()
            (task / "out").mkdir()
            spf = task / "out" / "INV.spf"
            spf.write_text("x", encoding="utf-8")
            job = {"task_dir": str(task), "cell": "INV", "spec": {},
                   "outputs": {"netlist": str(spf)}}
            cell, path = views._source_file(job, "gf45", "dspf")
            self.assertEqual(cell, "INV")
            self.assertEqual(path, spf)

    def test_legacy_flat_layout_still_works(self):
        with tempfile.TemporaryDirectory() as tmp:
            task = Path(tmp)
            dspf = task / "INV.dspf"
            dspf.write_text("x", encoding="utf-8")
            job = {"task_dir": str(task), "cell": "INV", "spec": {}, "outputs": {}}
            cell, path = views._source_file(job, "t28", "dspf")
            self.assertEqual(path, dspf)


if __name__ == "__main__":
    unittest.main()
