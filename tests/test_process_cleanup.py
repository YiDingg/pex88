"""Linux command lifecycle checks using only processes, pipes and memory."""

import io
import os
import sys
import threading
import unittest
from pathlib import Path
from unittest import mock

from pex88 import util


@unittest.skipUnless(sys.platform == "linux" and Path("/proc/self/stat").is_file(),
                     "Linux procfs required")
class ProcessCleanup(unittest.TestCase):
    def test_timeout_reaps_group_after_leader_and_stdout_exit(self):
        worker = (
            "import os, signal, time; "
            "signal.signal(signal.SIGTERM, signal.SIG_IGN); "
            "print(os.getpid(), flush=True); os.close(1); os.close(2); time.sleep(20)"
        )
        leader = (
            "import subprocess, sys; "
            "subprocess.Popen([sys.executable, '-B', '-c', sys.argv[1]])"
        )
        self.check_group_cleanup(leader, worker, cancel=False)

    def test_cancellation_stops_child_and_grandchild(self):
        worker = (
            "import os, subprocess, sys; "
            "grandchild = subprocess.Popen([sys.executable, '-B', '-c', "
            "'import time; time.sleep(20)']); "
            "print(os.getpid(), grandchild.pid, flush=True); grandchild.wait()"
        )
        leader = (
            "import subprocess, sys; "
            "subprocess.run([sys.executable, '-B', '-c', sys.argv[1]], check=True)"
        )
        self.check_group_cleanup(leader, worker, cancel=True)

    def check_group_cleanup(self, leader, worker, *, cancel):
        cancelled = threading.Event()
        updates = []
        observed = []

        def on_line(line):
            for token in line.split():
                pid = int(token)
                observed.append((pid, os.getpgid(pid)))
            if cancel:
                cancelled.set()

        with mock.patch.object(Path, "mkdir"), \
                mock.patch.object(util, "open", side_effect=lambda *a, **kw: io.StringIO(),
                                  create=True), \
                util.command_context(cancelled, lambda **fields: updates.append(fields["cmd_pid"])):
            expected = "Job cancelled" if cancel else "Command timed out"
            with self.assertRaisesRegex(util.ToolError, expected):
                util.run_cmd([sys.executable, "-B", "-c", leader, worker], ".", "run.log",
                             timeout=3 if cancel else 1, on_line=on_line)

        pgid, cleared = updates
        self.assertIsNone(cleared)
        self.assertEqual(len(observed), 2 if cancel else 1)
        for pid, observed_group in observed:
            self.assertEqual(observed_group, pgid)
            stat = Path("/proc", str(pid), "stat")
            try:
                state = stat.read_bytes().rsplit(b")", 1)[1].split()[0]
            except FileNotFoundError:
                continue
            self.assertIn(state, (b"Z", b"X"))
        with self.assertRaises(ChildProcessError):
            os.waitpid(pgid, os.WNOHANG)
