"""Shared utilities: timestamps, command execution, logs, JSON I/O."""

from contextlib import contextmanager
from contextvars import ContextVar

import errno
import gzip
import json
import os
import queue
import re
import shutil
import signal
import subprocess
import threading
import time
from datetime import datetime
from pathlib import Path


class ToolError(RuntimeError):
    def __init__(self, message, log_tail=""):
        super().__init__(message)
        self.message = message
        self.log_tail = log_tail


def now_stamp():
    return datetime.now().strftime("%Y%m%d-%H%M%S")


def now_iso():
    return datetime.now().strftime("%Y-%m-%d %H:%M:%S")


def safe_name(text, default="cell"):
    text = (text or "").strip()
    text = re.sub(r"[^A-Za-z0-9_.-]+", "_", text)
    text = text.strip("._-")
    return text or default


def which(name, required=True):
    path = shutil.which(name)
    if required and not path:
        raise ToolError("Command not found: %s. Log in with edaenv, or contact the administrator." % name)
    return path


def atomic_write_json(path, data):
    path = Path(path)
    # Keep the previous copy of any covered state file (user config, token
    # stats, knowledge base) before it is replaced.  Never let a backup
    # problem stop the write itself.
    try:
        from . import backup
        backup.snapshot(path, "write")
    except Exception:
        pass
    path.parent.mkdir(parents=True, exist_ok=True)
    # Unique temp name: several PEX88 processes (CLI + web) may persist the
    # same job file; a shared ".tmp" makes one os.replace() lose the race.
    tmp = path.parent / (".%s.%d.%d.tmp" % (path.name, os.getpid(), threading.get_ident()))
    try:
        with open(tmp, "w", encoding="utf-8") as f:
            json.dump(data, f, ensure_ascii=False, indent=2)
        for attempt in range(20):
            try:
                os.replace(tmp, path)
                break
            except PermissionError:
                # Windows refuses replace while a reader holds the target;
                # other platforms never take this branch.
                if attempt == 19:
                    raise
                time.sleep(0.01)
    finally:
        try:
            tmp.unlink()
        except OSError:
            pass


def read_json(path, default=None):
    try:
        with open(path, "r", encoding="utf-8") as f:
            return json.load(f)
    except Exception:
        return default


def gz_variant(path):
    """run.log is gzipped after a successful job; readers fall back to it."""
    return Path(str(path) + ".gz")


def read_text(path, default=""):
    try:
        with open(path, "r", encoding="utf-8", errors="replace") as f:
            return f.read()
    except Exception:
        gz = gz_variant(path)
        try:
            with gzip.open(gz, "rt", encoding="utf-8", errors="replace") as f:
                return f.read()
        except Exception:
            return default


def tail_lines(path, n=80, max_chars=12000):
    text = read_text(path)
    lines = text.splitlines()
    out = "\n".join(lines[-n:])
    if len(out) > max_chars:
        out = out[-max_chars:]
    return out


def tail_file(path, offset=0, max_bytes=200000):
    """Return (text, new_offset); offset is a byte position."""
    path = Path(path)
    if not path.is_file():
        gz = gz_variant(path)
        if gz.is_file():
            text = read_text(path)
            return text[-max_bytes:], len(text.encode("utf-8", errors="replace"))
        return "", 0
    size = path.stat().st_size
    if offset is None or offset < 0 or offset > size:
        offset = max(0, size - max_bytes)
    with open(path, "rb") as f:
        f.seek(offset)
        data = f.read(max_bytes)
    return data.decode("utf-8", errors="replace"), offset + len(data)


class CommandCleanupError(ToolError):
    """The command could not confirm termination of its process group."""


_command_context = ContextVar("pex88_command_context", default=None)


@contextmanager
def command_context(cancelled, update):
    token = _command_context.set((cancelled, update))
    try:
        yield
    finally:
        _command_context.reset(token)


def check_cancelled():
    context = _command_context.get()
    if context and context[0].is_set():
        raise ToolError("Job cancelled")


def try_file_lock(path):
    """Return an open, non-inheritable lock handle, or None when held.

    Keep lock files in place: unlinking one would allow two holders to lock
    different inodes for the same path. Closing the handle releases the lock.
    """
    handle = open(path, "a+b")
    try:
        if os.name == "nt":
            import msvcrt
            msvcrt.locking(handle.fileno(), msvcrt.LK_NBLCK, 1)
        else:
            import fcntl
            fcntl.flock(handle.fileno(), fcntl.LOCK_EX | fcntl.LOCK_NB)
    except OSError as exc:
        handle.close()
        if exc.errno in (errno.EACCES, errno.EAGAIN):
            return None
        raise
    return handle


def _group_running(pgid):
    try:
        os.killpg(pgid, 0)
    except ProcessLookupError:
        return False
    # On Linux, killed grandchildren can remain as zombies until their
    # reaper runs. They cannot execute and must not hold up cancellation.
    procfs = Path("/proc")
    if not (procfs / "self" / "stat").is_file():
        return True
    for entry in procfs.iterdir():
        if not entry.name.isdecimal():
            continue
        try:
            fields = (entry / "stat").read_bytes().rsplit(b")", 1)[1].split()
            group = int(fields[2])
        except (FileNotFoundError, ProcessLookupError, IndexError, ValueError):
            continue
        except PermissionError:
            # Sessions spawned here run as this user. Restricted entries
            # for other users need not be inspected.
            continue
        if group == pgid and fields[0] not in (b"Z", b"X"):
            return True
    return False


def _stop_command(proc):
    if os.name != "posix":
        # The extraction service runs on Linux. On Windows only the direct
        # child is managed by Popen.
        proc.kill()
        return
    if not (Path("/proc") / "self" / "stat").is_file():
        try:
            os.killpg(proc.pid, signal.SIGKILL)
        except ProcessLookupError:
            pass
        proc.wait(timeout=2)
        if _group_running(proc.pid):
            raise CommandCleanupError("Command process group %s did not exit" % proc.pid)
        return
    for sig in (signal.SIGTERM, signal.SIGKILL):
        try:
            os.killpg(proc.pid, sig)
        except ProcessLookupError:
            return
        deadline = time.monotonic() + 1
        while _group_running(proc.pid):
            if time.monotonic() >= deadline:
                break
            time.sleep(0.05)
        else:
            return
    raise CommandCleanupError("Command process group %s did not exit" % proc.pid)


def run_cmd(cmd, cwd, log_path, env=None, timeout=None, on_line=None, echo=True, stdin_path=None, on_pid=None):
    """Run a command and stream its log. Return (rc, output_text)."""
    check_cancelled()
    context = _command_context.get()
    timeout_sec = float(timeout) if timeout else None
    log_path = Path(log_path)
    log_path.parent.mkdir(parents=True, exist_ok=True)
    full_env = dict(os.environ)
    if env:
        full_env.update({k: str(v) for k, v in env.items() if v is not None})

    output_parts = []
    stdin_f = open(stdin_path, "r", encoding="utf-8") if stdin_path else None
    try:
        with open(log_path, "a", encoding="utf-8", errors="replace") as logf:
            logf.write("\n$ %s\n" % " ".join(cmd))
            logf.flush()
            check_cancelled()
            try:
                proc = subprocess.Popen(
                    cmd, cwd=str(cwd), env=full_env, stdin=stdin_f,
                    stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
                    text=True, bufsize=1, start_new_session=os.name == "posix",
                )
            except FileNotFoundError:
                raise ToolError("Command not found: %s" % cmd[0])

            lines = queue.SimpleQueue()

            def read_output():
                try:
                    with proc.stdout:
                        for line in proc.stdout:
                            lines.put(line.rstrip("\n"))
                except Exception as exc:
                    lines.put(exc)
                finally:
                    lines.put(None)

            reader = threading.Thread(target=read_output, daemon=True)
            deadline = time.monotonic() + timeout_sec if timeout_sec is not None else None

            def check_running():
                check_cancelled()
                if deadline is not None and time.monotonic() >= deadline:
                    raise ToolError("Command timed out: %s" % " ".join(cmd),
                                    "\n".join(output_parts[-80:]))

            def wait_for_exit():
                if hasattr(os, "waitid") and Path("/proc/self/stat").is_file():
                    # Observe exit without reaping the session leader. Its PID
                    # remains reserved until any same-group descendants exit.
                    while True:
                        check_running()
                        exited = os.waitid(os.P_PID, proc.pid,
                                           os.WEXITED | os.WNOHANG | os.WNOWAIT)
                        if exited and not _group_running(proc.pid):
                            return proc.wait()
                        time.sleep(0.05)
                while True:
                    check_running()
                    try:
                        return proc.wait(timeout=0.1)
                    except subprocess.TimeoutExpired:
                        continue

            try:
                if context:
                    context[1](cmd_pid=proc.pid)
                if on_pid:
                    try:
                        on_pid(proc.pid)
                    except Exception:
                        pass
                reader.start()
                while True:
                    check_running()
                    try:
                        line = lines.get(timeout=0.1)
                    except queue.Empty:
                        continue
                    if line is None:
                        break
                    if isinstance(line, Exception):
                        raise line
                    output_parts.append(line)
                    if echo:
                        logf.write(line + "\n")
                        logf.flush()
                    if on_line:
                        try:
                            on_line(line)
                        except Exception:
                            pass
                rc = wait_for_exit()
            except BaseException:
                try:
                    try:
                        _stop_command(proc)
                    finally:
                        # Reap the direct child even when group cleanup fails.
                        proc.wait(timeout=2)
                except (OSError, subprocess.TimeoutExpired) as exc:
                    raise CommandCleanupError("Command termination could not be confirmed: %s" % exc) from exc
                raise
            finally:
                if reader.ident is None:
                    proc.stdout.close()
                else:
                    reader.join(timeout=0.2)
                if context:
                    context[1](cmd_pid=None)
    finally:
        if stdin_f:
            stdin_f.close()

    tail = "\n".join(output_parts[-80:])
    if rc != 0:
        raise ToolError("Command failed (exit=%s): %s" % (rc, " ".join(cmd)), tail)
    return rc, "\n".join(output_parts)


def human_elapsed(start_iso=None, end_iso=None):
    try:
        fmt = "%Y-%m-%d %H:%M:%S"
        t0 = datetime.strptime(start_iso, fmt)
        t1 = datetime.strptime(end_iso, fmt) if end_iso else datetime.now()
        sec = max(0, int((t1 - t0).total_seconds()))
    except Exception:
        return "-"
    if sec < 60:
        return "%ds" % sec
    if sec < 3600:
        return "%dm%02ds" % (sec // 60, sec % 60)
    return "%dh%02dm" % (sec // 3600, (sec % 3600) // 60)


def terminate_pid(pid):
    try:
        os.kill(int(pid), signal.SIGTERM)
        return True
    except Exception:
        return False
