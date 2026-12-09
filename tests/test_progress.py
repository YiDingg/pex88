"""Stage-internal progress estimates."""

import tempfile
import unittest
from pathlib import Path

from pex88.progress import (MAX_TIME_FRAC, ProgressReporter, StageStats,
                            fraction_for)


class FractionTest(unittest.TestCase):
    def test_marker_wins_when_ahead(self):
        frac, source = fraction_for(0.6, elapsed=10, median=100)
        self.assertEqual(source, "marker")
        self.assertAlmostEqual(frac, 0.6)

    def test_time_estimate_is_capped(self):
        frac, source = fraction_for(0.0, elapsed=1000, median=10)
        self.assertEqual(source, "estimate")
        self.assertAlmostEqual(frac, MAX_TIME_FRAC)

    def test_unknown_duration_starts_at_zero(self):
        frac, source = fraction_for(0.0, elapsed=10, median=None)
        self.assertEqual(source, "estimate")
        self.assertEqual(frac, 0.0)


class StatsTest(unittest.TestCase):
    def test_median_and_persistence(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "stats.json"
            stats = StageStats(path)
            key = stats.key("t28", "transistor", "dspf", "lvs", "m")
            for value in (10, 30, 20):
                stats.add(key, value)
            self.assertEqual(stats.median(key), 20)
            again = StageStats(path)
            self.assertEqual(again.median(key), 20)


class MarkerTest(unittest.TestCase):
    def test_latest_milestone_wins(self):
        with tempfile.TemporaryDirectory() as tmp:
            log = Path(tmp) / "run.log"
            log.write_text(
                "--- LAYOUT DATABASE CONSTRUCTOR COMPLETED\n"
                "--- SOURCE DATABASE CONSTRUCTOR COMPLETED\n"
                "--- LVS completed. CORRECT\n",
                encoding="utf-8")
            rep = ProgressReporter.__new__(ProgressReporter)
            rep._marker = 0.0
            rep._marker_stage = None
            rep._offset = 0
            rep._tail(log, "lvs")
            self.assertAlmostEqual(rep._marker, 0.99)

    def test_unknown_stage_does_not_raise(self):
        rep = ProgressReporter.__new__(ProgressReporter)
        rep._marker = 0.0
        rep._marker_stage = None
        rep._offset = 0
        rep._tail(Path("/nonexistent/run.log"), "prepare")
        self.assertEqual(rep._marker, 0.0)


class _Manager:
    def __init__(self, job):
        self.job = job
        self.updates = []

    def get(self, _jid):
        return dict(self.job)

    def update(self, _jid, **kw):
        self.updates.append(kw)
        self.job.update(kw)


class ThreadTest(unittest.TestCase):
    def test_stop_and_join_do_not_clash_with_thread_internals(self):
        with tempfile.TemporaryDirectory() as tmp:
            job = {"id": "j1", "status": "queued", "stage": "queued", "spec": {}}
            rep = ProgressReporter(_Manager(job), "j1", "t28")
            rep.stats = StageStats(Path(tmp) / "stats.json")
            rep.start()
            rep.stop()
            rep.join(timeout=3)
            self.assertFalse(rep.is_alive())


class TickTest(unittest.TestCase):
    def test_tick_uses_marker_and_stays_inside_stage(self):
        import time
        from datetime import datetime, timedelta
        with tempfile.TemporaryDirectory() as tmp:
            task = Path(tmp)
            (task / "logs").mkdir()
            (task / "logs" / "run.log").write_text(
                "--- LAYOUT DATABASE CONSTRUCTOR COMPLETED\n", encoding="utf-8")
            started = (datetime.now() - timedelta(seconds=30)).strftime("%Y-%m-%d %H:%M:%S")
            job = {"id": "j1", "status": "running", "stage": "lvs",
                   "stage_started": started, "progress": 15, "task_dir": str(task),
                   "spec": {"technology": "t28", "level": "transistor",
                            "format": "dspf"}}
            rep = ProgressReporter.__new__(ProgressReporter)
            rep.manager = _Manager(job)
            rep.job_id = "j1"
            rep.tech = "t28"
            rep.stats = StageStats(Path(tmp) / "stats.json")
            rep._offset = 0
            rep._marker = 0.0
            rep._marker_stage = None
            rep._prev_stage = None
            rep._prev_started = None
            rep._prev_key = None
            rep._prev_bucket = "lib"
            rep._tick()
            update = rep.manager.updates[-1]
            self.assertEqual(update["stage_source"], "marker")
            self.assertLess(update["progress_est"], 40)
            self.assertGreaterEqual(update["progress_est"], 15)
            self.assertGreater(update["stage_frac"], 0.2)


if __name__ == "__main__":
    unittest.main()
