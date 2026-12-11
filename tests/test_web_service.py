"""Topbar memory pill and restart button: /api/memory and /api/restart."""

import io
import json
import sys
import threading
import unittest
import urllib.error
import urllib.request
from http.server import ThreadingHTTPServer
from pathlib import Path
from unittest import mock

from pex88 import jobs, util, web
from pex88.config import DEFAULTS


class Manager:
    def __init__(self, jobs):
        self.jobs = jobs

    def list(self):
        return list(self.jobs)

    def get(self, job_id):
        return None

    def reserve_restart(self):
        running = sum(j["status"] == "running" for j in self.jobs)
        queued = sum(j["status"] == "queued" for j in self.jobs)
        return not (running or queued), running, queued

    def release_restart(self):
        pass


class Api(unittest.TestCase):
    jobs = [
        {"id": "a", "status": "running"},
        {"id": "b", "status": "queued"},
        {"id": "c", "status": "done"},
    ]

    def setUp(self):
        self.server = ThreadingHTTPServer(("127.0.0.1", 0), web.Handler)
        self.server.manager = Manager(self.jobs)
        self.server.cfg = DEFAULTS
        self.server.token = "test-secret-token"
        self.thread = threading.Thread(target=self.server.serve_forever, daemon=True)
        self.thread.start()
        self.base = "http://127.0.0.1:%d" % self.server.server_address[1]

    def tearDown(self):
        self.server.shutdown()
        self.server.server_close()

    def get_json(self, path):
        request = urllib.request.Request(
            self.base + path, headers={"Cookie": "pex88_token=test-secret-token"})
        with urllib.request.urlopen(request, timeout=5) as res:
            return res.status, json.loads(res.read())

    def post_json(self, path, body=None, token="test-secret-token"):
        headers = {"Content-Type": "application/json"}
        if token:
            headers["X-PEX88-Token"] = token
        req = urllib.request.Request(
            self.base + path, data=json.dumps(body or {}).encode(),
            headers=headers, method="POST")
        with urllib.request.urlopen(req, timeout=5) as res:
            return res.status, json.loads(res.read())

    def test_cookie_parser_does_not_split_credential_value(self):
        self.server.token = "abc==;not-a-cookie"
        self.server.cfg = dict(DEFAULTS, peer_auth=False)
        cookie = urllib.request.Request(
            self.base + "/api/memory",
            headers={"Cookie": "pex88_token=abc==;not-a-cookie"})
        with self.assertRaises(urllib.error.HTTPError) as ctx:
            urllib.request.urlopen(cookie, timeout=5)
        self.assertEqual(ctx.exception.code, 401)

    def test_bootstrap_header_sets_httponly_cookie(self):
        req = urllib.request.Request(
            self.base + "/api/auth", method="POST",
            headers={"X-PEX88-Token": "test-secret-token"}, data=b"{}")
        with urllib.request.urlopen(req, timeout=5) as res:
            self.assertEqual(res.status, 200)
            cookie = res.headers.get("Set-Cookie")
            self.assertIn("HttpOnly", cookie)
            self.assertIn("SameSite=Strict", cookie)

    def test_wrong_header_is_unauthorized(self):
        self.server.cfg = dict(DEFAULTS, peer_auth=False)
        req = urllib.request.Request(self.base + "/api/memory")
        with self.assertRaises(urllib.error.HTTPError) as ctx:
            urllib.request.urlopen(req, timeout=5)
        self.assertEqual(ctx.exception.code, 401)

    @unittest.skipUnless(hasattr(__import__("os"), "geteuid") and Path("/proc/net/tcp").exists(),
                         "peer-uid auth needs Linux /proc")
    def test_loopback_owner_is_admitted_without_token(self):
        with urllib.request.urlopen(self.base + "/api/memory", timeout=5) as res:
            self.assertEqual(res.status, 200)
            self.assertIn("pex88_token=test-secret-token", res.headers.get("Set-Cookie"))

    def test_peer_auth_disabled_requires_token(self):
        self.server.cfg = dict(DEFAULTS, peer_auth=False)
        with self.assertRaises(urllib.error.HTTPError) as ctx:
            urllib.request.urlopen(self.base + "/api/memory", timeout=5)
        self.assertEqual(ctx.exception.code, 401)

    def test_other_account_is_not_admitted(self):
        with mock.patch("pex88.peerauth.same_user", return_value=False):
            with self.assertRaises(urllib.error.HTTPError) as ctx:
                urllib.request.urlopen(self.base + "/api/memory", timeout=5)
        self.assertEqual(ctx.exception.code, 401)

    def test_cross_site_origin_is_not_admitted(self):
        req = urllib.request.Request(
            self.base + "/api/memory", headers={"Origin": "http://evil.example"})
        with self.assertRaises(urllib.error.HTTPError) as ctx:
            urllib.request.urlopen(req, timeout=5)
        self.assertEqual(ctx.exception.code, 401)

    def test_query_token_is_rejected(self):
        with self.assertRaises(urllib.error.HTTPError) as ctx:
            urllib.request.urlopen(self.base + "/api/memory?token=test-secret-token", timeout=5)
        self.assertEqual(ctx.exception.code, 400)

    def test_list_only_shows_jobs_for_allowed_technologies(self):
        owned = {"id": "mine", "user": "reader", "spec": {"technology": "t28"}}
        hidden = {"id": "other", "user": "owner", "spec": {"technology": "gf22"}}
        with mock.patch.object(Path, "mkdir"), mock.patch.object(jobs.JobManager, "_load"):
            manager = jobs.JobManager({"out_root": ".", "max_parallel": 1},
                                      start_workers=False, account="reader")
        manager.jobs.update(mine=owned, other=hidden)
        with mock.patch("pex88.profile.allowed_technologies", return_value=["t28"]):
            self.assertEqual([item["id"] for item in manager.list()], ["mine"])

        status, data = self.get_json("/api/memory")
        self.assertEqual(status, 200)
        self.assertEqual(data["running_jobs"], 1)
        self.assertEqual(data["queued_jobs"], 1)
        self.assertEqual(data["pid"], web.os.getpid())
        self.assertIn("rss_mb", data)

    def test_restart_rejects_active_jobs(self):
        with mock.patch.object(web.subprocess, "Popen") as popen:
            with self.assertRaises(urllib.error.HTTPError) as ctx:
                self.post_json("/api/restart")
        self.assertEqual(ctx.exception.code, 409)
        data = json.loads(ctx.exception.read())
        self.assertEqual((data["running_jobs"], data["queued_jobs"]), (1, 1))
        popen.assert_not_called()

    def test_restart_spawns_cli(self):
        self.server.manager = Manager([])
        exe = web.TOOL_ROOT / "bin" / "pex88"
        with mock.patch.object(web.subprocess, "Popen") as popen:
            status, data = self.post_json("/api/restart")
        self.assertEqual(status, 200)
        self.assertTrue(data["ok"])
        self.assertEqual(data["running_jobs"], 0)
        argv = popen.call_args[0][0]
        self.assertEqual(argv[:2], ["/bin/sh", "-c"])
        self.assertIn("restart", argv[2])
        self.assertEqual(argv[3], str(exe))

    def test_restart_without_launcher(self):
        self.server.manager = Manager([])
        with mock.patch.object(web, "TOOL_ROOT", Path(__file__)):
            with self.assertRaises(urllib.error.HTTPError) as ctx:
                self.post_json("/api/restart")
        self.assertEqual(ctx.exception.code, 500)

    def test_rss_unknown_pid(self):
        self.assertIsNone(web._proc_rss_mb(10 ** 9))


class CliLifecycle(unittest.TestCase):
    def test_busy_service_rejects_cli_restart(self):
        from types import SimpleNamespace
        from pex88 import cli

        blocked = urllib.error.HTTPError('http://127.0.0.1', 409, 'busy', None, None)
        response = mock.MagicMock()
        response.__enter__.return_value = io.StringIO('{"guarded_restart":true,"pid":42}')
        with mock.patch.object(cli, 'read_token', return_value='fixture'),                 mock.patch.object(cli.urllib.request, 'urlopen', side_effect=[response, blocked]) as request,                 mock.patch.object(cli, '_start_web') as start:
            with self.assertRaisesRegex(util.ToolError, 'Restart blocked'):
                cli.cmd_restart(SimpleNamespace(), {'web_port': 8765})
            self.assertEqual(request.call_args.args[0].get_method(), 'POST')
            start.assert_not_called()

    def test_extraction_timeout_waits_for_cancellation(self):
        from pex88 import cli

        events = mock.Mock()
        mgr = mock.Mock()
        mgr.attach_mock(events, 'event')
        mgr.events = {'job': events}
        events.wait.side_effect = [False, True]
        mgr.get.return_value = {'status': 'cancelled'}
        with mock.patch.object(cli.sys, 'stderr', io.StringIO()):
            result, timed_out = cli._wait_for_extraction(mgr, 'job', 2)
        self.assertTrue(timed_out)
        self.assertEqual(result['status'], 'cancelled')
        self.assertEqual(mgr.mock_calls, [mock.call.event.wait(2), mock.call.cancel('job'),
                                         mock.call.event.wait(), mock.call.get('job')])


class Lifecycle(unittest.TestCase):
    def manager(self):
        with mock.patch.object(Path, "mkdir"), mock.patch.object(jobs.JobManager, "_load"):
            return jobs.JobManager({"out_root": ".", "max_parallel": 1}, start_workers=False)

    def test_job_visibility_allows_authorized_historical_read_but_not_write(self):
        with mock.patch.object(Path, "mkdir"), mock.patch.object(jobs.JobManager, "_load"):
            reader = jobs.JobManager({"out_root": ".", "max_parallel": 1},
                                     start_workers=False, account="reader")
        historical = {"id": "old", "user": "owner", "spec": {"technology": "t28"},
                      "status": "done"}
        reader.jobs["old"] = historical
        with mock.patch("pex88.profile.allowed_technologies", return_value=["t28"]):
            self.assertIsNotNone(reader.get("old"))
            self.assertFalse(reader.owns(reader.get("old")))
            self.assertFalse(reader.cancel("old"))

        mgr = self.manager()
        with mock.patch.object(Path, "mkdir"), mock.patch.object(mgr, "_persist"), \
                mock.patch.object(jobs, "try_file_lock") as lock:
            jid = mgr.new_job({})["id"]
            self.assertTrue(mgr.cancel(jid))
            lock.reset_mock()
            self.assertIsNone(mgr._acquire_slot(mgr._cancel[jid]))
            lock.assert_not_called()
        self.assertEqual(mgr.jobs[jid]["status"], "cancelled")
        self.assertTrue(mgr.events[jid].is_set())

    def test_running_cancel_waits_for_worker_to_return(self):
        mgr = self.manager()
        entered, release = threading.Event(), threading.Event()

        def run(job, cfg, update):
            entered.set()
            if not release.wait(5):
                raise RuntimeError("worker release timed out")
            util.check_cancelled()

        with mock.patch.object(Path, "mkdir"), mock.patch.object(mgr, "_persist"), \
                mock.patch.object(mgr, "_rescan"), mock.patch.object(jobs, "try_file_lock"), \
                mock.patch.object(jobs, "ProgressReporter"), \
                mock.patch.object(jobs.core, "run_job", side_effect=run):
            jid = mgr.new_job({})["id"]
            threading.Thread(target=mgr._worker, daemon=True).start()
            try:
                self.assertTrue(entered.wait(5))
                self.assertTrue(mgr.cancel(jid))
                self.assertEqual(mgr.get(jid)["status"], "cancelling")
                self.assertFalse(mgr.events[jid].is_set())
            finally:
                release.set()
            self.assertEqual(mgr.wait(jid, timeout=5)["status"], "cancelled")

    def test_reserve_restart_blocks_new_job_until_released(self):
        mgr = self.manager()
        with mock.patch.object(mgr, "_rescan"), mock.patch.object(Path, "mkdir") as mkdir:
            self.assertEqual(mgr.reserve_restart(), (True, 0, 0))
            with self.assertRaisesRegex(util.ToolError, "restart in progress"):
                mgr.new_job({})
            mkdir.assert_not_called()
            self.assertEqual(mgr.reserve_restart(), (False, 0, 0))
            mgr.release_restart()
            self.assertEqual(mgr.reserve_restart(), (True, 0, 0))

    def test_background_work_and_restart_are_mutually_exclusive(self):
        mgr = self.manager()
        self.assertTrue(mgr.begin_background_work())
        self.assertEqual(mgr.reserve_restart(), (False, 1, 0))
        mgr.end_background_work()
        self.assertTrue(mgr.reserve_restart()[0])
        self.assertFalse(mgr.begin_background_work())

    def test_slot_contenders_use_same_namespace(self):
        mgr_a, mgr_b = self.manager(), self.manager()
        handle = mock.Mock()
        cancel = threading.Event()

        def contended(path):
            cancel.set()
            return None

        with mock.patch.object(jobs, "try_file_lock", return_value=handle) as lock:
            self.assertIs(mgr_a._acquire_slot(threading.Event()), handle)
            slot_path = lock.call_args.args[0]
            lock.side_effect = contended
            self.assertIsNone(mgr_b._acquire_slot(cancel))
            lock.assert_called_with(slot_path)

    def test_job_visibility_allows_authorized_historical_read_but_not_write(self):
        owner = self.manager()
        reader = jobs.JobManager({"out_root": ".", "max_parallel": 1},
                                 start_workers=False, account="reader")
        historical = {"id": "old", "user": "owner", "spec": {"technology": "t28"},
                      "status": "done"}
        policy = mock.patch("pex88.profile.allowed_technologies", return_value=["t28"])
        with policy:
            owner.jobs["old"] = historical
            reader.jobs["old"] = historical
            self.assertIsNotNone(reader.get("old"))
            self.assertFalse(reader.owns(reader.get("old")))
            self.assertFalse(reader.cancel("old"))

    def test_owner_lease_controls_recovery(self):
        mgr = self.manager()
        record = {"id": "test", "status": "running", "owner_lease": True}
        with mock.patch.object(jobs, "try_file_lock", return_value=None), \
                mock.patch.object(mgr, "_persist") as persist:
            self.assertEqual(mgr._recover("test", record)["status"], "running")
            persist.assert_not_called()
        with mock.patch.object(jobs, "try_file_lock", return_value=mock.MagicMock()), \
                mock.patch.object(jobs, "read_json", return_value=dict(record)), \
                mock.patch.object(mgr, "_persist"):
            self.assertEqual(mgr._recover("test", record)["status"], "failed")

    def test_command_cancel_reaps_child_before_return(self):
        cancelled = threading.Event()
        updates = []
        cmd = [sys.executable, "-B", "-c", "import time; time.sleep(10)"]
        popen = util.subprocess.Popen
        children = []

        def launch(*args, **kw):
            child = popen(*args, **kw)
            children.append(child)
            return child

        def mark(**fields):
            updates.append(fields["cmd_pid"])
            if fields["cmd_pid"] is not None:
                cancelled.set()

        with mock.patch.object(Path, "mkdir"), \
                mock.patch.object(util, "open", return_value=io.StringIO(), create=True), \
                mock.patch.object(util.subprocess, "Popen", side_effect=launch), \
                util.command_context(cancelled, mark):
            with self.assertRaisesRegex(util.ToolError, "Job cancelled"):
                util.run_cmd(cmd, ".", "run.log", timeout=3)
        self.assertEqual(updates, [children[0].pid, None])
        self.assertIsNotNone(children[0].returncode)

    def test_svdb_cleanup_only_reports_verified_removal(self):
        task = Path("fake-task")
        svdb = task / "lvs" / "svdb"
        job = {"task_dir": str(task), "spec": {"technology": "t28"}}
        present = {svdb}

        def stat(path):
            if path not in present:
                raise FileNotFoundError(path)

        with mock.patch.object(jobs.paths, "is_v2", return_value=True), \
                mock.patch.object(jobs.paths, "svdb", return_value=svdb), \
                mock.patch.object(Path, "lstat", autospec=True, side_effect=stat), \
                mock.patch.object(Path, "stat", autospec=True, side_effect=stat), \
                mock.patch.object(Path, "iterdir", side_effect=FileNotFoundError), \
                mock.patch.object(jobs, "_dir_stats", return_value={"files": 1, "bytes": 7}), \
                mock.patch.object(jobs.shutil, "rmtree", side_effect=PermissionError("read only")) as remove:
            failed = jobs._finalize_task(job)
            self.assertNotIn("svdb_stats", failed)
            self.assertIn("read only", failed["cleanup_warnings"][0])
            remove.side_effect = present.remove
            result = jobs._finalize_task(job)
            self.assertEqual(result, {"cleanup_warnings": [], "svdb_stats": {"files": 1, "bytes": 7}})
            self.assertEqual(jobs._finalize_task(job), {"cleanup_warnings": []})


if __name__ == "__main__":
    unittest.main()
