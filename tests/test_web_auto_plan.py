"""Automatic schrc plan ownership and recovery without disk fixtures."""

import threading
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest import mock

from pex88 import auto_plan, cli, jobs, web
from pex88.reduction import service


class FakeManager:
    jobs_root = Path("jobs")
    owns = staticmethod(lambda job: bool(job and job.get("user") == "me"))

    def __init__(self, job):
        self.job = job
        self.updates = []

    def begin_background_work(self):
        return True

    def end_background_work(self):
        pass

    def list(self):
        return [dict(self.job)]

    def auto_plan_record(self, job_id, **fields):
        assert job_id == self.job["id"]
        if fields:
            self.updates.append(fields)
            self.job.update(fields)
        return dict(self.job)


class AutoPlan(unittest.TestCase):
    def setUp(self):
        self.job = {"id": "job", "user": "me", "status": "done",
                    "spec": {"format": "dspf", "auto_schrc_plan": True}}
        self.mgr = FakeManager(self.job)
        self.lease = mock.MagicMock()
        lock = mock.patch.object(auto_plan, "try_file_lock", return_value=self.lease)
        build = mock.patch.object(service, "build_plan_cached",
                                  return_value=SimpleNamespace(reductions=[1], skipped=[2]))
        self.lock = lock.start()
        self.build = build.start()
        self.addCleanup(lock.stop)
        self.addCleanup(build.stop)

    def test_web_holds_lease_through_progress_and_terminal_write(self):
        def calculate(job, progress, **options):
            self.assertEqual(self.job["auto_plan_state"], "running")
            self.lease.__exit__.assert_not_called()
            self.assertEqual(options["process_cap"], 2)
            progress(3, 12, "VOUT")
            self.assertEqual(self.job["auto_plan_done"], 3)
            self.assertEqual(self.job["auto_plan_total"], 12)
            return self.build.return_value

        def release(*args):
            self.assertEqual(self.job["auto_plan_state"], "ready")
            self.assertEqual(self.job["auto_plan_done"], 2)
            self.assertIsNone(self.job["auto_plan_owner_pid"])

        self.build.side_effect = calculate
        self.lease.__exit__.side_effect = release
        web._auto_plan_once(self.mgr, process_cap=2)
        self.lock.assert_called_once_with(Path("jobs/job/auto-plan.lock"))
        self.lease.__exit__.assert_called_once()

    def test_web_skips_live_lease_then_recovers_abandoned_running_state(self):
        self.job.update(auto_plan_state="running", auto_plan_owner_pid=123,
                        auto_plan_started="original")
        self.lock.side_effect = [None, self.lease]
        web._auto_plan_once(self.mgr)
        self.build.assert_not_called()
        self.assertEqual(self.mgr.updates, [])
        web._auto_plan_once(self.mgr)
        self.build.assert_called_once()
        self.assertEqual(self.job["auto_plan_state"], "ready")
        self.assertEqual(self.job["auto_plan_started"], "original")

    def test_cli_wait_rechecks_terminal_state_under_the_lease(self):
        def finish_while_waiting(_delay):
            self.job.update(auto_plan_state="ready", auto_plan_done=12)

        self.lock.side_effect = [None, self.lease]
        with mock.patch.object(auto_plan.time, "sleep", side_effect=finish_while_waiting):
            cli._run_auto_plan(self.mgr, self.job["id"], {})
        self.build.assert_not_called()
        self.assertEqual(self.mgr.updates, [])
        self.assertEqual(self.lock.call_count, 2)

    def test_web_retries_then_persists_failure(self):
        self.build.side_effect = ValueError("no net was reduced")
        for attempt in (1, 2, 3):
            web._auto_plan_once(self.mgr)
            self.assertEqual(self.job["auto_plan_tries"], attempt)
            self.assertIsNone(self.job["auto_plan_owner_pid"])
            self.assertEqual(self.job["auto_plan_state"],
                             "queued" if attempt < 3 else "failed")
        web._auto_plan_once(self.mgr)
        self.assertEqual(self.build.call_count, 3)
        self.assertEqual(self.job["auto_plan_error"], "no net was reduced")
        self.assertTrue(self.job["auto_plan_finished"])

    def test_ignores_ineligible_and_historical_jobs(self):
        eligible = dict(self.job)
        for changes in ({"user": "other"}, {"status": "running"},
                        {"spec": {"format": "dspf"}},
                        {"spec": {"format": "spectre", "auto_schrc_plan": True}},
                        {"auto_plan_state": "skipped"}):
            self.mgr.job = dict(eligible, **changes)
            web._auto_plan_once(self.mgr)
        self.lock.assert_not_called()
        self.assertEqual(self.mgr.updates, [])


class PlanCacheLock(unittest.TestCase):
    def test_waiter_loads_same_options_cache_after_acquiring_lock(self):
        job = {"id": "job"}
        plan = SimpleNamespace(reductions=[1], skipped=[], cache_hit=True)
        path = Path("reduction/plan.json.gz")
        with mock.patch.object(service, "_source_stamp", return_value=("source", 1, 2, "digest")), \
                mock.patch.object(service, "plan_cache_path", return_value=path), \
                mock.patch.object(Path, "mkdir"), \
                mock.patch.object(service.time, "sleep"), \
                mock.patch.object(service, "try_file_lock",
                                  side_effect=[None, mock.MagicMock()]) as lock, \
                mock.patch.object(service, "load_plan_cache", return_value=plan) as load, \
                mock.patch.object(service, "build_plan") as build:
            self.addCleanup(service.clear_plan_cache)
            actual = service.build_plan_cached(job, **service.AUTO_PLAN_OPTIONS)
        self.assertIs(actual, plan)
        self.assertEqual(lock.call_args_list, [mock.call(Path("reduction/plan.json.gz.lock"))] * 2)
        load.assert_called_once()
        call_job, call_options = load.call_args.args
        self.assertIs(call_job, job)
        for key, value in service.AUTO_PLAN_OPTIONS.items():
            self.assertEqual(call_options[key], value)
        self.assertEqual(call_options["negative_policy"], "signed")
        self.assertEqual(call_options["ticer_degree"], 6)
        self.assertEqual(load.call_args.kwargs["source_stamp"],
                         ("source", 1, 2, "digest"))
        build.assert_not_called()


    def test_auto_requires_saved_cache(self):
        plan = SimpleNamespace(reductions=[1], skipped=[])
        path = Path("reduction/plan.json.gz")
        self.addCleanup(service.clear_plan_cache)
        with mock.patch.object(service, "_source_stamp", return_value=("dspf", 1, 2, "digest")), \
                mock.patch.object(service, "plan_cache_path", return_value=path), \
                mock.patch.object(Path, "mkdir"), \
                mock.patch.object(service, "try_file_lock", return_value=mock.MagicMock()), \
                mock.patch.object(service, "load_plan_cache", return_value=None), \
                mock.patch.object(service, "save_plan_cache", return_value=None), \
                mock.patch.object(service, "build_plan", return_value=plan) as build:
            job = {"id": "failed-save"}
            self.assertIs(service.build_plan_cached(job), plan)
            with self.assertRaisesRegex(service.ToolError, "Could not save"):
                service.build_plan_cached(job, require_persisted=True)
        build.assert_called_once()


class OldRecords(unittest.TestCase):
    def test_plan_update_uses_fresh_record_and_preserves_other_fields(self):
        manager = jobs.JobManager.__new__(jobs.JobManager)
        manager.account = "me"
        manager.jobs_root = Path("jobs")
        manager.lock = threading.RLock()
        manager.jobs = {"job": {"id": "job", "auto_plan_state": "queued"}}
        record = {"id": "job", "user": "me", "status": "done",
                  "auto_plan_state": "running", "rc_view": "existing"}
        with mock.patch.object(jobs, "read_json", return_value=record), \
                mock.patch.object(manager, "_persist") as persist:
            current = manager.auto_plan_record("job", auto_plan_done=3)
        self.assertEqual(current["auto_plan_state"], "running")
        self.assertEqual(current["rc_view"], "existing")
        self.assertEqual(current["auto_plan_done"], 3)
        persist.assert_called_once()

    def test_starrc_spf_is_exposed_as_netlist(self):
        job = {"outputs": {"spf": "/x/a.spf", "cc": "/x/a.cc"}}
        out = jobs._with_netlist(job)
        self.assertEqual(out["outputs"]["netlist"], "/x/a.spf")
        self.assertNotIn("netlist", job["outputs"])


if __name__ == "__main__":
    unittest.main()
