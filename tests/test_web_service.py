"""Topbar memory pill and restart button: /api/memory and /api/restart."""

import json
import tempfile
import threading
import unittest
import urllib.error
import urllib.request
from http.server import ThreadingHTTPServer
from pathlib import Path
from unittest import mock

from pex88 import web
from pex88.config import DEFAULTS


class Manager:
    def __init__(self, jobs):
        self.jobs = jobs

    def list(self):
        return list(self.jobs)

    def get(self, job_id):
        return None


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
        self.server.token = ""
        self.thread = threading.Thread(target=self.server.serve_forever, daemon=True)
        self.thread.start()
        self.base = "http://127.0.0.1:%d" % self.server.server_address[1]

    def tearDown(self):
        self.server.shutdown()
        self.server.server_close()

    def get_json(self, path):
        with urllib.request.urlopen(self.base + path, timeout=5) as res:
            return res.status, json.loads(res.read())

    def post_json(self, path, body=None):
        req = urllib.request.Request(
            self.base + path, data=json.dumps(body or {}).encode(),
            headers={"Content-Type": "application/json"}, method="POST")
        with urllib.request.urlopen(req, timeout=5) as res:
            return res.status, json.loads(res.read())

    def test_memory_reports_counts(self):
        status, data = self.get_json("/api/memory")
        self.assertEqual(status, 200)
        self.assertEqual(data["running_jobs"], 1)
        self.assertEqual(data["queued_jobs"], 1)
        self.assertEqual(data["pid"], web.os.getpid())
        self.assertIn("rss_mb", data)

    def test_restart_spawns_cli(self):
        root = Path(tempfile.mkdtemp(prefix="pex88-web-"))
        exe = root / "bin" / "pex88"
        exe.parent.mkdir(parents=True)
        exe.write_text("", encoding="utf-8")
        with mock.patch.object(web, "TOOL_ROOT", root), \
                mock.patch.object(web.subprocess, "Popen") as popen:
            status, data = self.post_json("/api/restart")
        self.assertEqual(status, 200)
        self.assertTrue(data["ok"])
        self.assertEqual(data["running_jobs"], 1)
        argv = popen.call_args[0][0]
        self.assertEqual(argv[:2], ["/bin/sh", "-c"])
        self.assertIn("restart", argv[2])
        self.assertEqual(argv[3], str(exe))

    def test_restart_without_launcher(self):
        root = Path(tempfile.mkdtemp(prefix="pex88-web-"))
        with mock.patch.object(web, "TOOL_ROOT", root):
            with self.assertRaises(urllib.error.HTTPError) as ctx:
                self.post_json("/api/restart")
        self.assertEqual(ctx.exception.code, 500)

    def test_rss_unknown_pid(self):
        self.assertIsNone(web._proc_rss_mb(10 ** 9))


if __name__ == "__main__":
    unittest.main()
