"""Checks for the Setup and Outputs blocks of the details modal."""

import shutil
import tempfile
import unittest
from pathlib import Path

from pex88.config import DEFAULTS
from pex88.details import (_dir_totals, _output_items, _postsim_step,
                           _rc_schematic_step, _setup_items, _stage_cpu_stats)


class Blocks(unittest.TestCase):
    def setUp(self):
        self.root = Path(tempfile.mkdtemp(prefix="pex88-details-", dir=Path(__file__).parent))
        (self.root / "in").mkdir()
        (self.root / "in" / "AND.gds").write_bytes(b"gds")
        (self.root / "in" / "AND.cdl").write_bytes(b"cdl")
        (self.root / "AND.dspf").write_text("netlist", encoding="utf-8")
        self.job = {
            "cell": "AND", "task_dir": str(self.root),
            "spec": {"technology": "t28", "format": "dspf", "level": "gate",
                     "corner": "nominal", "temp": 27, "threads": 16,
                     "mode": "lib", "lib": "worklib", "view": "layout",
                     "cdl_view": "schematic", "cdslib": "/x/cds.lib",
                     "out_root": "/work/x/PEX88/T28"},
            "outputs": {"netlist": str(self.root / "AND.dspf")},
        }

    def tearDown(self):
        shutil.rmtree(self.root, ignore_errors=True)

    def test_setup_rows(self):
        rows = {r["label"]: r for r in _setup_items(self.job, DEFAULTS, self.job["spec"], "AND")}
        self.assertEqual(rows["Technology"]["value"], "T28 (tsmcN28)")
        self.assertEqual(rows["Format"]["value"], "DSPF")
        self.assertEqual(rows["Level"]["value"], "gate")
        self.assertEqual(rows["Temperature"]["value"], "27 °C")
        self.assertEqual(rows["Library"]["value"], "worklib")
        self.assertTrue(rows["cds.lib"]["mono"])

    def test_output_rows(self):
        rows = {r["label"]: r for r in _output_items(self.job, self.root, "AND", "t28")}
        self.assertTrue(rows["GDS"]["exists"])
        self.assertEqual(rows["GDS"]["size"], "3 B")
        self.assertTrue(rows["Extracted netlist"]["exists"])
        self.assertFalse(rows["LVS report"]["exists"])
        self.assertEqual(rows["LVS report"]["size"], "")
        self.assertNotIn("LVS summary", rows)

    def test_postsim_view_folder_size_is_two_lines(self):
        view = self.root / "pex88_dspf_view"
        (view / "layout.oa").mkdir(parents=True)
        (view / "layout.oa" / "data.dm").write_bytes(b"x" * 2048)
        (view / "design.dspf").write_bytes(b"y" * 1024)
        job = dict(self.job)
        job["postsim_view_path"] = str(view)
        rows = {r["label"]: r for r in _output_items(job, self.root, "AND", "t28")}
        size = rows["Post-sim view"]["size"]
        self.assertTrue(size.startswith("2 files\n"), size)
        self.assertTrue(size.endswith("3.0 KB"), size)

    def test_stage_cpu_stats(self):
        logs = self.root / "logs"
        logs.mkdir()
        (logs / "run.log").write_text(
            "===== [2026-12-05 05:00:00] lvs =====\n"
            "//  Base products running on 16 cores:\n"
            "--- PROCESSOR COUNT = 16\n"
            "--- TOTAL CPU TIME = 7  REAL TIME = 31\n"
            "===== [2026-12-05 05:01:00] phdb =====\n"
            "--- PROCESSOR COUNT = 2\n"
            "--- TOTAL CPU TIME = 7  REAL TIME = 11\n"
            "===== [2026-12-05 05:02:00] format =====\n"
            "--- PROCESSOR COUNT = 1\n"
            "--- TOTAL CPU TIME = 0  REAL TIME = 16\n",
            encoding="utf-8")
        stats = _stage_cpu_stats(self.root)
        self.assertEqual(stats["lvs"]["max"], 16)
        self.assertAlmostEqual(stats["lvs"]["eff"], 7 / 31)
        self.assertEqual(stats["phdb"]["max"], 2)
        self.assertAlmostEqual(stats["phdb"]["eff"], 7 / 11)
        self.assertEqual(stats["format"]["max"], 1)
        self.assertEqual(stats["format"]["eff"], 0.0)

    def test_directory_products_and_decks(self):
        for folder in ("reduction", "svdb", "logs"):
            (self.root / folder).mkdir()
        (self.root / "reduction" / "reduced.dspf").write_text("x", encoding="utf-8")
        (self.root / "pex.deck").write_text("x", encoding="utf-8")
        (self.root / "lvs.deck").write_text("x", encoding="utf-8")
        rows = {r["label"]: r for r in _output_items(
            self.job, self.root, "AND", "t28")}
        self.assertIn("Reduction & plans", rows)
        self.assertIn("Calibre svdb", rows)
        self.assertIn("Logs", rows)
        self.assertIn("PEX deck", rows)
        self.assertIn("LVS deck", rows)
        self.assertIn("1 files", rows["Reduction & plans"]["size"])

    def test_gf45_extra_outputs(self):
        job = dict(self.job)
        job["spec"] = dict(self.job["spec"], technology="gf45")
        rows = {r["label"] for r in _output_items(job, self.root, "AND", "gf45")}
        self.assertIn("LVS summary", rows)
        self.assertIn("StarRC summary", rows)
        self.assertIn("Post-sim template", rows)


class RcSchematicStep(unittest.TestCase):
    def test_only_dspf_jobs_get_the_step(self):
        self.assertIsNone(_rc_schematic_step({"spec": {"format": "spectre"}}))
        self.assertIsNone(_rc_schematic_step({"spec": {"format": "calibreview"}}))

    def test_pending_and_done_states(self):
        pending = _rc_schematic_step({"status": "done", "spec": {"format": "dspf"}})
        self.assertEqual(pending["status"], "pending")
        self.assertEqual(pending["action"], "rc_schematic")
        running = _rc_schematic_step(
            {"status": "running", "spec": {"format": "dspf"}})
        self.assertEqual(running["status"], "pending")
        done = _rc_schematic_step({
            "status": "done", "spec": {"format": "dspf"},
            "rc_view": "schrc_pex88_dspf_nominal_p27C_a_rc_k3",
            "rc_view_time": "2026-12-07 04:20:00",
        })
        self.assertEqual(done["status"], "done")
        self.assertEqual(done["time"], "04:20:00")
        self.assertIn("schrc_pex88_dspf", done["detail"])
        self.assertIn("DSPF view", done["detail"])
        legacy = _rc_schematic_step({
            "status": "done", "spec": {"format": "dspf"},
            "rc_schematic_view": "schrc_pex88_dspf_nominal_p27C_a_rc_k3",
            "rc_schematic_time": "2026-12-07 04:20:00",
        })
        self.assertIn("legacy schematic", legacy["detail"])


class V2Outputs(unittest.TestCase):
    def setUp(self):
        self.root = Path(tempfile.mkdtemp(prefix="pex88-v2-", dir=Path(__file__).parent))
        for sub in ("in", "decks", "lvs", "out", "logs"):
            (self.root / sub).mkdir()
        (self.root / "in" / "AND.gds").write_bytes(b"gds")
        (self.root / "in" / "AND.cdl").write_bytes(b"cdl")
        (self.root / "out" / "AND.dspf").write_text("netlist", encoding="utf-8")
        (self.root / "lvs" / "lvs.report").write_text("report", encoding="utf-8")
        (self.root / "decks" / "pex.deck").write_text("deck", encoding="utf-8")
        self.job = {
            "cell": "AND", "task_dir": str(self.root), "status": "done",
            "spec": {"technology": "t28", "format": "dspf", "level": "gate"},
            "outputs": {"netlist": str(self.root / "out" / "AND.dspf")},
        }

    def tearDown(self):
        shutil.rmtree(self.root, ignore_errors=True)

    def test_v2_paths_and_deleted_svdb_note(self):
        rows = {r["label"]: r for r in _output_items(self.job, self.root, "AND", "t28")}
        self.assertEqual(rows["LVS report"]["path"], str(self.root / "lvs" / "lvs.report"))
        self.assertTrue(rows["LVS report"]["exists"])
        self.assertEqual(rows["PEX deck"]["path"], str(self.root / "decks" / "pex.deck"))
        self.assertIn("Calibre svdb", rows)
        self.assertEqual(rows["Calibre svdb"]["note"],
                         "— files · — · auto-deleted")
        self.assertFalse(rows["Calibre svdb"]["exists"])

    def test_deleted_svdb_reports_recorded_size(self):
        self.job["svdb_stats"] = {"files": 2914, "bytes": 128 * 1048576}
        rows = {r["label"]: r for r in _output_items(self.job, self.root, "AND", "t28")}
        self.assertEqual(rows["Calibre svdb"]["note"],
                         "2914 files · 128.0 MB · auto-deleted")

    def test_ui_renders_note(self):
        js = (Path(__file__).resolve().parent.parent / "web" / "app-jobs.js").read_text(
            encoding="utf-8")
        self.assertIn("r.note ||", js)


class DirTotals(unittest.TestCase):
    def test_counts_files_but_not_symlink_targets(self):
        root = Path(tempfile.mkdtemp(prefix="pex88-totals-", dir=Path(__file__).parent))
        outside = Path(tempfile.mkdtemp(prefix="pex88-outside-", dir=Path(__file__).parent))
        try:
            (root / "a").mkdir()
            (root / "a" / "one.bin").write_bytes(b"x" * 100)
            (root / "two.bin").write_bytes(b"y" * 50)
            (outside / "big.bin").write_bytes(b"z" * 4096)
            try:
                (root / "rules").symlink_to(outside / "big.bin")
                (root / "dfm").symlink_to(outside, target_is_directory=True)
            except OSError:
                self.skipTest("symlink privilege unavailable on this host")
            totals = _dir_totals(root)
            self.assertEqual(totals["files"], 4)
            self.assertEqual(totals["bytes"], 150)
        finally:
            shutil.rmtree(root, ignore_errors=True)
            shutil.rmtree(outside, ignore_errors=True)

    def test_ui_heading_includes_totals(self):
        js = (Path(__file__).resolve().parent.parent / "web" / "app-jobs.js").read_text(
            encoding="utf-8")
        self.assertIn("Outputs' + esc(totalText)", js)


class PostsimStep(unittest.TestCase):
    def test_step_offers_open_action_in_both_states(self):
        pending = _postsim_step({"status": "done"})
        self.assertEqual(pending["action"], "postsim")
        done = _postsim_step({
            "postsim_view": "pex88_dspf_gate_nominal_p27C",
            "postsim_view_created": "2026-12-09 03:20:00",
        })
        self.assertEqual(done["action"], "postsim")
        self.assertEqual(done["time"], "03:20:00")

    def test_details_renders_open_button(self):
        web = Path(__file__).resolve().parent.parent / "web"
        js = (web / "app-jobs.js").read_text(encoding="utf-8")
        self.assertIn('step.action === "postsim"', js)
        self.assertIn("data-view-open", js)
        app = (web / "app.js").read_text(encoding="utf-8")
        self.assertIn("button[data-view-open]", app)
        self.assertIn("openCreateView(btn.dataset.viewOpen)", app)


if __name__ == "__main__":
    unittest.main()
