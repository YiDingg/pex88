"""The default schrc plan that follows a finished DSPF job."""

import io
import json
import unittest
from unittest import mock

from pex88 import web


class FakeManager:
    def __init__(self, jobs):
        self.jobs = jobs
        self.updates = []

    def list(self):
        return [dict(job) for job in self.jobs]

    def update(self, job_id, **kw):
        self.updates.append((job_id, kw))
        for job in self.jobs:
            if job["id"] == job_id:
                job.update(kw)


def fake_response(payload):
    body = json.dumps(payload).encode("utf-8")

    class Response(io.BytesIO):
        def __enter__(self):
            return self

        def __exit__(self, *exc):
            return False

    return Response(body)


class AutoPlan(unittest.TestCase):
    def job(self, **overrides):
        job = {
            "id": "20261209-000000-abcdef",
            "status": "done",
            "spec": {"format": "dspf", "auto_schrc_plan": True},
        }
        job.update(overrides)
        return job

    def test_running_job_is_mirrored_into_job_json(self):
        mgr = FakeManager([self.job()])
        with mock.patch("pex88.web.urllib.request.urlopen",
                        return_value=fake_response(
                            {"state": "running", "done": 3, "total": 12,
                             "current": "VOUT", "started": "2026-12-09 03:00:00"})):
            web._auto_plan_once(mgr, 8901, "token")
        update = mgr.updates[-1][1]
        self.assertEqual(update["auto_plan_state"], "running")
        self.assertEqual(update["auto_plan_done"], 3)
        self.assertEqual(update["auto_plan_total"], 12)

    def test_done_plan_marks_ready(self):
        mgr = FakeManager([self.job(auto_plan_state="running")])
        with mock.patch("pex88.web.urllib.request.urlopen",
                        return_value=fake_response(
                            {"state": "done", "done": 12, "total": 12})):
            web._auto_plan_once(mgr, 8901, "token")
        self.assertEqual(mgr.updates[-1][1]["auto_plan_state"], "ready")

    def test_error_retries_then_fails(self):
        job = self.job(auto_plan_state="running")
        mgr = FakeManager([job])
        with mock.patch("pex88.web.urllib.request.urlopen",
                        return_value=fake_response(
                            {"state": "error", "error": "no net was reduced"})):
            web._auto_plan_once(mgr, 8901, "token")
        self.assertEqual(job["auto_plan_state"], "queued")
        self.assertEqual(job["auto_plan_tries"], 1)
        job["auto_plan_tries"] = 2
        with mock.patch("pex88.web.urllib.request.urlopen",
                        return_value=fake_response(
                            {"state": "error", "error": "no net was reduced"})):
            web._auto_plan_once(mgr, 8901, "token")
        self.assertEqual(job["auto_plan_state"], "failed")
        self.assertIn("no net", job["auto_plan_error"])

    def test_finished_states_are_not_retried(self):
        mgr = FakeManager([self.job(auto_plan_state="ready")])
        with mock.patch("pex88.web.urllib.request.urlopen") as opened:
            web._auto_plan_once(mgr, 8901, "token")
        opened.assert_not_called()
        self.assertEqual(mgr.updates, [])

    def test_no_flag_or_wrong_format_is_ignored(self):
        jobs = [self.job(spec={"format": "dspf"}),
                self.job(spec={"format": "spectre", "auto_schrc_plan": True}),
                self.job(status="running")]
        mgr = FakeManager(jobs)
        with mock.patch("pex88.web.urllib.request.urlopen") as opened:
            web._auto_plan_once(mgr, 8901, "token")
        opened.assert_not_called()
        self.assertEqual(mgr.updates, [])


if __name__ == "__main__":
    unittest.main()


class OldRecords(unittest.TestCase):
    def test_starrc_spf_is_exposed_as_netlist(self):
        from pex88 import jobs
        job = {"outputs": {"spf": "/x/a.spf", "cc": "/x/a.cc"}}
        out = jobs._with_netlist(job)
        self.assertEqual(out["outputs"]["netlist"], "/x/a.spf")
        self.assertNotIn("netlist", job["outputs"])
