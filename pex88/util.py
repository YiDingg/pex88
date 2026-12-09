"""Shared utilities: timestamps, command execution, logs, JSON I/O."""

import gzip
import json
import os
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


def run_cmd(cmd, cwd, log_path, env=None, timeout=None, on_line=None, echo=True, stdin_path=None, on_pid=None):
    """Run a command and stream its log. Return (rc, output_text)."""
    log_path = Path(log_path)
    log_path.parent.mkdir(parents=True, exist_ok=True)
    full_env = dict(os.environ)
    if env:
        full_env.update({k: str(v) for k, v in env.items() if v is not None})

    header = "\n$ %s\n" % " ".join(cmd)
    output_parts = []
    stdin_f = open(stdin_path, "r", encoding="utf-8") if stdin_path else None
    try:
        with open(log_path, "a", encoding="utf-8", errors="replace") as logf:
            logf.write(header)
            logf.flush()
            try:
                proc = subprocess.Popen(
                    cmd,
                    cwd=str(cwd),
                    env=full_env,
                    stdin=stdin_f,
                    stdout=subprocess.PIPE,
                    stderr=subprocess.STDOUT,
                    text=True,
                    bufsize=1,
                    universal_newlines=True,
                )
            except FileNotFoundError:
                raise ToolError("Command not found: %s" % cmd[0])
            if on_pid:
                try:
                    on_pid(proc.pid)
                except Exception:
                    pass

            timer = None
            if timeout:
                def _kill():
                    try:
                        proc.kill()
                    except Exception:
                        pass
                timer = threading.Timer(float(timeout), _kill)
                timer.daemon = True
                timer.start()

            try:
                if proc.stdout is not None:
                    for line in proc.stdout:
                        line = line.rstrip("\n")
                        output_parts.append(line)
                        if echo:
                            logf.write(line + "\n")
                            logf.flush()
                        if on_line:
                            try:
                                on_line(line)
                            except Exception:
                                pass
                rc = proc.wait()
            finally:
                if timer:
                    timer.cancel()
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
