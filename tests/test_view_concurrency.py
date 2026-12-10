"""Exercise OA publication with real Linux locking and an in-memory library."""

import io
import json
import multiprocessing
import os
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest import mock

from pex88 import parallel_lock, util, views


@unittest.skipUnless(hasattr(os, "memfd_create"), "Linux memfd required")
class ViewConcurrency(unittest.TestCase):
    def test_two_overwrites_commit_in_lock_order(self):
        self.check_publish(second_overwrites=True, fail_publish=False, first_overwrites=True)

    def test_second_rename_failure_restores_preceding_view(self):
        self.check_publish(second_overwrites=True, fail_publish=True, first_overwrites=True)

    def test_two_creators_do_not_overwrite_without_permission(self):
        self.check_publish(second_overwrites=False, fail_publish=False, first_overwrites=False)

    def test_distinct_targets_can_build_in_the_same_work_root(self):
        self.check_publish(second_overwrites=False, fail_publish=False,
                           first_overwrites=False, distinct_targets=True)

    def check_publish(self, second_overwrites, fail_publish, first_overwrites,
                      distinct_targets=False):
        ctx = multiprocessing.get_context("fork")
        first_view = Path("/library/INV/pex88_dspf")
        second_view = first_view.with_name("another_view") if distinct_targets else first_view
        source = Path("/task/INV.dspf")
        work_root = Path("/shared")
        state_fd = os.memfd_create("views")
        lock_fd = os.memfd_create("view-lock")
        self.addCleanup(os.close, state_fd)
        self.addCleanup(os.close, lock_fd)
        other_lock_fd = os.memfd_create("other-view-lock")
        self.addCleanup(os.close, other_lock_fd)
        first_running, second_blocked, release_first = (ctx.Event() for _ in range(3))

        def read_state():
            return json.loads(os.pread(state_fd, 65536, 0))

        def save_state(state):
            data = json.dumps(state).encode()
            os.pwrite(state_fd, data + b" " * (65536 - len(data)), 0)

        save_state(dict(dirs={}, calls=[]))
        if first_overwrites:
            save_state(dict(dirs={str(first_view): "original"}, calls=[]))

        def create(label, overwrite, result):
            view = first_view if label == "first" else second_view
            target_fd = lock_fd if view == first_view else other_lock_fd

            def inspect(*args, target_only=False, **kwargs):
                info = dict(view_path=str(view), view_name=view.name, cell="INV",
                            lib="LIB", cdslib="/library/cds.lib")
                if not target_only:
                    info["exists"] = str(view) in read_state()["dirs"]
                return info

            def open_lock(path, mode):
                assert path == view.with_name(view.name + ".pex88-view.lock")
                # Open a new file description, as opening the same lock path would.
                return open("/proc/self/fd/%d" % target_fd, mode)

            def try_lock(path):
                handle = util.try_file_lock(path)
                if handle is None and label == "second":
                    second_blocked.set()
                return handle

            def fake_run(cmd, cwd, **kwargs):
                stage = view.with_name(cmd[cmd.index("--view") + 1])
                state = read_state()
                state["dirs"][str(stage)] = label
                state["calls"].append([label, str(stage), cwd])
                save_state(state)
                if label == "first":
                    first_running.set()
                    if not release_first.wait(5):
                        raise RuntimeError("first writer did not get released")
                return SimpleNamespace(returncode=0)

            def is_file(path):
                return path == source or str(path.parent) in read_state()["dirs"]

            def rename(path, target):
                state = read_state()
                if (fail_publish and label == "second" and target == view
                        and state["dirs"].get(str(path)) == "second"):
                    assert str(view) not in state["dirs"]  # old -> backup already ran
                    raise OSError("injected second rename failure")
                state["dirs"][str(target)] = state["dirs"].pop(str(path))
                save_state(state)
                return target

            def remove(path, **kwargs):
                state = read_state()
                state["dirs"].pop(str(path), None)
                save_state(state)

            with mock.patch.object(views, "inspect_dspf_view", side_effect=inspect), \
                    mock.patch.object(views, "_cdl_ports", return_value=[]), \
                    mock.patch.object(views, "_write_meta", return_value={}), \
                    mock.patch.object(views, "open", create=True, side_effect=lambda *a, **kw: io.StringIO()), \
                    mock.patch.object(views.shutil, "which", return_value="dspf2oa"), \
                    mock.patch.object(views.shutil, "copy2"), \
                    mock.patch.object(views.shutil, "rmtree", side_effect=remove), \
                    mock.patch.object(views.subprocess, "run", side_effect=fake_run), \
                    mock.patch.object(util, "open", create=True, side_effect=open_lock), \
                    mock.patch.object(parallel_lock, "try_file_lock", side_effect=try_lock), \
                    mock.patch.object(Path, "exists", lambda path: str(path) in read_state()["dirs"]), \
                    mock.patch.object(Path, "is_file", is_file), \
                    mock.patch.object(Path, "mkdir"), \
                    mock.patch.object(Path, "stat", return_value=SimpleNamespace(st_size=2)), \
                    mock.patch.object(Path, "rename", rename):
                try:
                    views.create_dspf_view({}, {}, source, overwrite=overwrite, work_root=work_root)
                    result.send("created")
                except (OSError, util.ToolError) as exc:
                    result.send(str(exc))

        def start(label, overwrite):
            recv, send = ctx.Pipe(duplex=False)
            proc = ctx.Process(target=create, args=(label, overwrite, send))
            proc.start()
            send.close()
            self.addCleanup(recv.close)
            return proc, recv

        processes = []
        try:
            processes.append(start("first", first_overwrites))
            self.assertTrue(first_running.wait(5))
            processes.append(start("second", second_overwrites))
            if distinct_targets:
                second, recv = processes[1]
                second.join(4)
                self.assertEqual(second.exitcode, 0)
                self.assertTrue(recv.poll())
                self.assertEqual([call[0] for call in read_state()["calls"]], ["first", "second"])
            else:
                self.assertTrue(second_blocked.wait(5))
                self.assertEqual([call[0] for call in read_state()["calls"]], ["first"])
        finally:
            release_first.set()
            for proc, _ in processes:
                proc.join(6)
                if proc.is_alive():
                    proc.kill()
                    proc.join(2)
        results = []
        for proc, recv in processes:
            self.assertEqual(proc.exitcode, 0)
            self.assertTrue(recv.poll(1))
            results.append(recv.recv())
            proc.close()
        self.assertEqual(results[0], "created")
        if fail_publish:
            self.assertEqual(results[1], "injected second rename failure")
        elif not second_overwrites and not distinct_targets:
            self.assertIn("DSPF view already exists", results[1])
        else:
            self.assertEqual(results[1], "created")
        state = read_state()
        winner = "second" if second_overwrites and not fail_publish else "first"
        expected = {str(first_view): winner}
        if distinct_targets:
            expected[str(second_view)] = "second"
        self.assertEqual(state["dirs"], expected)
        self.assertEqual(len(state["calls"]), 2 if second_overwrites or distinct_targets else 1)
        for column in (1, 2):
            self.assertEqual(len({call[column] for call in state["calls"]}), len(state["calls"]))
        self.assertTrue(all(Path(call[2]).parent == work_root / ".dspf2oa"
                            for call in state["calls"]))
