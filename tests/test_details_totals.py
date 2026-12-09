"""Details totals are computed separately and cached for finished jobs."""

import tempfile
import unittest
from pathlib import Path
from unittest import mock

from pex88 import details


class TotalsCache(unittest.TestCase):
    def job(self, task, status="done"):
        return {"id": "demo-job", "status": status, "finished": "2026-12-10 00:00:00",
                "task_dir": str(task)}

    def test_finished_job_totals_are_cached(self):
        with tempfile.TemporaryDirectory() as tmp:
            task = Path(tmp) / "demo"
            (task / "out").mkdir(parents=True)
            (task / "out" / "demo.dspf").write_text("x" * 100, encoding="utf-8")
            (task / "lvs").mkdir()
            (task / "lvs" / "lvs.report").write_text("y" * 20, encoding="utf-8")
            job = self.job(task)
            with mock.patch.object(Path, "home", return_value=Path(tmp)):
                first = details.job_totals(job)
                cache = Path(tmp) / ".pex88" / "cache" / "totals" / "demo-job.json"
                self.assertTrue(cache.is_file())
                second = details.job_totals(job)
        self.assertEqual(first, second)
        self.assertEqual(first["files"], 2)
        self.assertEqual(first["bytes"], 120)
        self.assertEqual(first["size"], "120 B")

    def test_running_job_is_not_cached(self):
        with tempfile.TemporaryDirectory() as tmp:
            task = Path(tmp) / "demo"
            task.mkdir()
            (task / "run.log").write_text("live", encoding="utf-8")
            job = self.job(task, status="running")
            with mock.patch.object(Path, "home", return_value=Path(tmp)):
                totals = details.job_totals(job)
                cache = Path(tmp) / ".pex88" / "cache" / "totals" / "demo-job.json"
                self.assertFalse(cache.exists())
        self.assertEqual(totals["files"], 1)

    def test_missing_directory_is_empty(self):
        with tempfile.TemporaryDirectory() as tmp:
            totals = details.job_totals(self.job(Path(tmp) / "gone"))
        self.assertEqual(totals["files"], 0)

    def test_details_can_skip_totals(self):
        with tempfile.TemporaryDirectory() as tmp:
            task = Path(tmp) / "demo"
            task.mkdir()
            job = self.job(task, status="failed")
            job["spec"] = {"technology": "t28", "cell": "demo"}
            job["cell"] = "demo"
            with mock.patch.object(details, "_dir_totals",
                                   side_effect=AssertionError("walked")):
                data = details.build_details(job, {"technologies": {}},
                                             with_totals=False)
        self.assertIsNone(data.get("totals"))


if __name__ == "__main__":
    unittest.main()


class LogScanCache(unittest.TestCase):
    LOG = """===== [2026-12-10 00:00:00] lvs =====
PROCESSOR COUNT = 8
CPU TIME = 100 REAL TIME = 50
===== [2026-12-10 00:01:00] extract =====
Base products running on 4 cores
===== [2026-12-10 00:02:00] template =====
"""

    def test_one_pass_stats_are_cached(self):
        with tempfile.TemporaryDirectory() as tmp:
            task = Path(tmp) / "demo"
            (task / "logs").mkdir(parents=True)
            (task / "logs" / "run.log").write_text(self.LOG, encoding="utf-8")
            with mock.patch.object(Path, "home", return_value=Path(tmp)):
                starts = details._log_starts(task)
                stats = details._stage_cpu_stats(task)
                cached = list((Path(tmp) / ".pex88" / "cache" / "details").glob("*.json"))
                again = details._stage_cpu_stats(task)
        self.assertEqual(starts["lvs"], "2026-12-10 00:00:00")
        self.assertEqual(stats["lvs"]["max"], 8)
        self.assertAlmostEqual(stats["lvs"]["eff"], 2.0)
        self.assertEqual(stats["extract"]["max"], 4)
        self.assertEqual(len(cached), 2)
        self.assertEqual(stats, again)


class AsyncDetails(unittest.TestCase):
    LOG = """===== [2026-12-10 00:00:00] lvs =====
PROCESSOR COUNT = 8
===== [2026-12-10 00:01:00] extract =====
done
"""

    def make_job(self, tmp, status="failed"):
        task = Path(tmp) / "demo"
        (task / "logs").mkdir(parents=True)
        (task / "logs" / "run.log").write_text(self.LOG, encoding="utf-8")
        return {"id": "demo-async", "status": status, "stage": "lvs",
                "task_dir": str(task), "cell": "demo",
                "spec": {"technology": "t28", "cell": "demo"},
                "started": "2026-12-10 00:00:00",
                "finished": "2026-12-10 00:02:00"}

    def test_details_skip_log_stats(self):
        with tempfile.TemporaryDirectory() as tmp:
            job = self.make_job(tmp)
            with mock.patch.object(details, "_stage_cpu_stats",
                                   side_effect=AssertionError("scanned")):
                data = details.build_details(job, {"technologies": {}},
                                             with_totals=False,
                                             with_log_stats=False)
        self.assertTrue(data["steps"])
        self.assertTrue(all(step["time"] == "" for step in data["steps"]))
        self.assertEqual(data["failure"]["excerpt"], "")

    def test_step_log_stats_fills_times_and_excerpt(self):
        with tempfile.TemporaryDirectory() as tmp:
            job = self.make_job(tmp)
            with mock.patch.object(Path, "home", return_value=Path(tmp)):
                data = details.step_log_stats(job, {"technologies": {}})
                again = details.step_log_stats(job, {"technologies": {}})
        self.assertEqual(data["cpu"]["lvs"]["max"], 8)
        self.assertIn("done", data["excerpt"])
        self.assertEqual(data, again)


class BriefJobs(unittest.TestCase):
    def test_list_view_drops_heavy_fields(self):
        from pex88.web import _job_brief

        job = {"id": "x", "log_tail": "a" * 1000, "diagnosis": {"cause": 1},
               "cdl_subckt": "SUB", "pins": ["A"], "spec": {"cell": "INV"},
               "outputs": {"netlist": "/x.dspf"}}
        brief = _job_brief(job)
        self.assertEqual(brief["id"], "x")
        self.assertEqual(brief["spec"], {"cell": "INV"})
        self.assertIn("outputs", brief)
        for key in ("log_tail", "diagnosis", "cdl_subckt", "pins"):
            self.assertNotIn(key, brief)
