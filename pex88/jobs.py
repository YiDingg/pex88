"""Job queue and persistence."""

import getpass
import gzip
import os
import queue
import shutil
import threading
import traceback
import uuid
from pathlib import Path

from . import core, kb, paths, technologies
from .log import warn
from .progress import ProgressReporter
from .util import (CommandCleanupError, ToolError, atomic_write_json,
                   command_context, now_iso, now_stamp, read_json, tail_file,
                   tail_lines, try_file_lock)

FINAL = ("done", "failed", "cancelled")
ACTIVE = ("queued", "running", "cancelling", "finalizing")


def _profile_record(cfg, spec):
    """Pin the resolved tech/host profile of one job for reproducibility."""
    try:
        tech = technologies.technology(cfg, (spec or {}).get("technology") or "")
    except Exception as exc:
        warn("profile record skipped: %s", exc)
        return None
    if not tech:
        return None
    host = tech.get("_host") or {}
    return {"technology": tech.get("id", ""), "host": host.get("id", ""),
            "digest": tech.get("_digest", ""),
            "sources": tech.get("_sources") or []}


def _dir_stats(folder):
    """Recursive file count and byte size of one directory."""
    files = 0
    total = 0
    try:
        for item in Path(folder).rglob("*"):
            try:
                if item.is_symlink():
                    files += 1
                elif item.is_file():
                    files += 1
                    total += item.stat().st_size
            except OSError:
                pass
    except OSError:
        pass
    return {"files": files, "bytes": total}


def _finalize_task(job):
    """Trim a successful task: drop svdb, temp views, and gzip run.log.

    Returns verified removal statistics and any cleanup warnings.
    """
    result = {"cleanup_warnings": []}
    warnings = result["cleanup_warnings"]
    if not job.get("task_dir"):
        return result
    task = Path(job["task_dir"])

    def remove_tree(path, collect_stats=False):
        try:
            try:
                path.lstat()
            except FileNotFoundError:
                return
            stats = _dir_stats(path) if collect_stats else None
            shutil.rmtree(path)
            try:
                path.lstat()
            except FileNotFoundError:
                if stats is not None:
                    result["svdb_stats"] = stats
            else:
                warnings.append("%s: directory still exists after cleanup" % path)
        except OSError as exc:
            warnings.append("%s: %s" % (path, exc))
    tech = (job.get("spec") or {}).get("technology") or ""
    caps = technologies.builtin_capabilities(tech)
    if paths.is_v2(task) and caps.get("clean_svdb"):
        remove_tree(paths.svdb(task), collect_stats=True)
    for name in (".dspf2oa_rc", ".dspf2oa", ".reduction_spicein"):
        remove_tree(task / name)
    sim = task / "sim"
    try:
        if not sim.is_symlink() and not any(sim.iterdir()):
            sim.rmdir()
    except FileNotFoundError:
        pass
    except OSError as exc:
        warnings.append("%s: %s" % (sim, exc))
    log = task / "logs" / "run.log"
    try:
        log.stat()
    except FileNotFoundError:
        return result
    except OSError as exc:
        warnings.append("%s: %s" % (log, exc))
        return result
    gz = Path(str(log) + ".gz")
    tmp = Path(str(gz) + ".tmp")
    try:
        with open(log, "rb") as src, gzip.open(tmp, "wb", compresslevel=6) as dst:
            shutil.copyfileobj(src, dst)
        tmp.replace(gz)
        log.unlink()
    except OSError as exc:
        warnings.append("%s: %s" % (log, exc))
        try:
            tmp.unlink()
        except FileNotFoundError:
            pass
        except OSError as cleanup_exc:
            warnings.append("%s: %s" % (tmp, cleanup_exc))
    return result


def _alive(pid):
    try:
        pid = int(pid)
    except (TypeError, ValueError):
        return False
    if pid <= 0 or os.name != "posix":
        return False
    try:
        os.kill(pid, 0)
        return True
    except ProcessLookupError:
        return False
    except PermissionError:
        return True
    except (OSError, OverflowError):
        return False


def _with_netlist(job):
    """Normalize old records: a StarRC ``spf`` is also the job netlist."""
    out = dict(job)
    outputs = dict(out.get("outputs") or {})
    if outputs and not outputs.get("netlist") and outputs.get("spf"):
        outputs["netlist"] = outputs["spf"]
        out["outputs"] = outputs
    return out


class JobManager:
    def __init__(self, cfg, start_workers=True, account=None):
        self.cfg = cfg
        self.account = account or getpass.getuser()
        self.jobs_root = Path(cfg["out_root"]).expanduser().resolve() / ".pex88" / "jobs"
        self.jobs_root.mkdir(parents=True, exist_ok=True)
        self.jobs = {}
        self._owned = {}
        self._cancel = {}
        self._restart_pending = False
        self._background_work = 0
        self._max_parallel = max(1, int(cfg.get("max_parallel", 4)))
        self._mtime = {}
        self.lock = threading.RLock()
        self.queue = queue.Queue()
        self.events = {}
        self._load()
        if start_workers:
            for i in range(self._max_parallel):
                t = threading.Thread(target=self._worker, name="pex88-worker-%d" % i, daemon=True)
                t.start()

    # ---------- persistence ----------
    def _job_dir(self, job_id):
        return self.jobs_root / job_id

    def _job_file(self, job_id):
        return self._job_dir(job_id) / "job.json"

    def _persist(self, job):
        atomic_write_json(self._job_file(job["id"]), job)

    def _load(self):
        self._rescan()

    def _recover(self, jid, job):
        if job.get("status") not in ACTIVE:
            return job
        if not job.get("owner_lease") and _alive(job.get("owner_pid")):
            return job  # Legacy worker without a lease.
        lease = try_file_lock(self._job_dir(jid) / "owner.lock")
        if lease is None:
            return job
        with lease:
            current = read_json(self._job_file(jid))
            if not isinstance(current, dict) or current.get("id") != jid:
                return job
            if current.get("status") in ACTIVE:
                if current.get("auto_plan_state") == "running":
                    current["auto_plan_state"] = "skipped"
                current.update(status="failed", cmd_pid=None, stage_status="failed",
                               finished=now_iso(), updated=now_iso(),
                               error="Tool restarted; job interrupted")
                self._persist(current)
            return current

    def _rescan(self):
        """Pick up jobs created or updated by other processes (the CLI)."""
        try:
            dirs = list(self.jobs_root.iterdir())
        except OSError:
            return
        for d in dirs:
            f = d / "job.json"
            try:
                mt = f.stat().st_mtime_ns
            except OSError:
                continue
            jid = d.name
            if jid in self._owned or self._mtime.get(jid) == mt:
                continue
            job = read_json(f)
            if isinstance(job, dict) and job.get("id") == jid:
                job = self._recover(jid, job)
                self.jobs[jid] = job
                if job.get("status") not in ACTIVE:
                    self._mtime[jid] = mt

    # ---------- API ----------
    def new_job(self, spec):
        job_id = "%s-%s" % (now_stamp(), uuid.uuid4().hex[:6])
        job = {
            "id": job_id,
            "user": self.account,
            "owner_pid": os.getpid(),
            "spec": spec,
            "status": "queued",
            "stage": "queued",
            "stage_status": "queued",
            "progress": 0,
            "progress_est": 0,
            "stage_frac": 0,
            "stage_source": "",
            "stage_elapsed_sec": 0,
            "eta_sec": None,
            "created": now_iso(),
            "updated": now_iso(),
            "task_dir": spec.get("task_dir") or "",
            "cmd_pid": None,
            "profile": _profile_record(self.cfg, spec),
        }
        with self.lock:
            if self._restart_pending:
                raise ToolError("Web restart in progress; retry after the service returns")
            self._job_dir(job_id).mkdir()
            lease = try_file_lock(self._job_dir(job_id) / "owner.lock")
            if lease is None:
                raise ToolError("Could not claim new job")
            job["owner_lease"] = True
            try:
                self._persist(job)
            except BaseException:
                lease.close()
                raise
            self.jobs[job_id] = job
            self._owned[job_id] = lease
            self._cancel[job_id] = threading.Event()
            self.events[job_id] = threading.Event()
            self.queue.put(job_id)
        return dict(job)

    def reserve_restart(self):
        with self.lock:
            jobs = self.list()
            running = sum(job.get("status") in ("running", "cancelling", "finalizing")
                          for job in jobs)
            queued = sum(job.get("status") in ("queued", "pending") for job in jobs)
            running += self._background_work
            if self._restart_pending or running or queued or self._owned:
                return False, running, queued
            self._restart_pending = True
            return True, running, queued

    def begin_background_work(self):
        with self.lock:
            if self._restart_pending:
                return False
            self._background_work += 1
            return True

    def end_background_work(self):
        with self.lock:
            self._background_work -= 1

    def release_restart(self):
        with self.lock:
            self._restart_pending = False

    def update(self, job_id, **kw):
        with self.lock:
            job = self.jobs.get(job_id)
            if not job:
                return
            if job.get("status") == "cancelled" and "status" in kw:
                kw.pop("status", None)
            job.update(kw)
            job["updated"] = now_iso()
            self._persist(job)
            # Do not signal waiters here: the worker still has to diagnose the
            # failure and write the shared summary. The worker's finally block
            # sets the event once all of that is done.

    def auto_plan_record(self, job_id, **fields):
        """Refresh a completed owned job under the caller's auto-plan lease."""
        with self.lock:
            job = read_json(self._job_file(job_id))
            if (not self.owns(job) or job.get("id") != job_id
                    or job.get("status") != "done"):
                return None
            if fields:
                job.update(fields, updated=now_iso())
                self._persist(job)
            self.jobs[job_id] = job
            return _with_netlist(job)

    def _visible_to(self, job):
        """Read own jobs, or authorized historical jobs of an enabled technology."""
        if not isinstance(job, dict):
            return False
        if job.get("user") == self.account:
            return True
        spec = job.get("spec") or {}
        try:
            from . import profile
            return spec.get("technology") in profile.allowed_technologies(
                self.cfg, self.account)
        except Exception:
            return False

    def owns(self, job):
        return isinstance(job, dict) and job.get("user") == self.account

    def get(self, job_id):
        with self.lock:
            self._rescan()
            job = self.jobs.get(job_id)
            return _with_netlist(job) if self._visible_to(job) else None

    def list(self):
        with self.lock:
            self._rescan()
            return sorted([_with_netlist(j) for j in self.jobs.values()
                           if self._visible_to(j)],
                          key=lambda x: x.get("created", ""), reverse=True)

    def cancel(self, job_id):
        with self.lock:
            job = self.jobs.get(job_id)
            if not self.owns(job) or job_id not in self._owned:
                return False
            status = job.get("status")
            if status == "cancelling":
                return True
            if status not in ("queued", "running"):
                return False
            if status == "queued":
                self.update(job_id, status="cancelled", stage_status="cancelled",
                            finished=now_iso(), cmd_pid=None)
                self.events[job_id].set()
            else:
                self.update(job_id, status="cancelling", stage_status="cancelling")
            self._cancel[job_id].set()
            return True

    def wait(self, job_id, timeout=None):
        ev = self.events.get(job_id)
        if ev:
            ev.wait(timeout)
        return self.get(job_id)

    def log(self, job_id, offset=0, max_bytes=200000):
        job = self.get(job_id)
        if not job:
            return {"text": "", "offset": 0, "eof": True}
        task = job.get("task_dir")
        path = Path(task) / "logs" / "run.log" if task else None
        if not path or not (path.is_file() or Path(str(path) + ".gz").is_file()):
            path = self._job_dir(job_id) / "run.log"
        # With offset=0, return the last max_bytes so large logs show the tail.
        if offset in (0, None):
            offset = None
        text, new_offset = tail_file(path, offset, max_bytes)
        eof = job.get("status") in FINAL
        return {"text": text, "offset": new_offset, "eof": eof, "status": job.get("status")}

    # ---------- worker ----------
    # ---------- problem library ----------
    def _diagnose(self, job_id):
        """Attach a diagnosis and report a summary; never change job status."""
        try:
            job = self.get(job_id)
            if not job or job.get("status") != "failed":
                return
            diagnosis = kb.diagnose(job, self.cfg)
            self.update(job_id, diagnosis=diagnosis)
            path = kb.report(self.get(job_id) or job, diagnosis, self.cfg)
            if path:
                self.update(job_id, kb_report=path)
        except Exception as exc:
            warn("diagnosis failed for %s: %s", job_id, exc)

    def _acquire_slot(self, cancelled):
        while not cancelled.is_set():
            for idx in range(self._max_parallel):
                slot = try_file_lock(self.jobs_root.parent / ("execution-%d.lock" % idx))
                if slot is not None:
                    return slot
            cancelled.wait(0.1)
        return None

    def _execute(self, jid, cancelled):
        def update(**fields):
            with self.lock:
                if cancelled.is_set() and "stage" in fields:
                    raise ToolError("Job cancelled")
                if cancelled.is_set():
                    fields.pop("stage_status", None)
                self.update(jid, **fields)

        with self.lock:
            job = self.jobs[jid]
            if job["status"] != "queued":
                return
            update(status="running", started=now_iso(), stage="prepare",
                   stage_status="running")
        reporter = ProgressReporter(self, jid, job.get("spec", {}).get("technology"))
        reporter.start()
        try:
            with command_context(cancelled, update):
                core.run_job(job, self.cfg, update)
        finally:
            reporter.stop()
            reporter.join(timeout=3)
        with self.lock:
            if cancelled.is_set():
                return
            update(status="finalizing", stage_status="done", cmd_pid=None)
            snapshot = dict(job)
        try:
            cleanup = _finalize_task(snapshot)
        except Exception as exc:
            cleanup = {"cleanup_warnings": [str(exc)]}
        update(status="done", stage_status="done", finished=now_iso(),
               progress=100, **cleanup)

    def _worker(self):
        while True:
            jid = self.queue.get()
            cancelled = self._cancel[jid]
            slot = None
            try:
                slot = self._acquire_slot(cancelled)
                if slot is not None:
                    self._execute(jid, cancelled)
            except Exception as exc:
                with self.lock:
                    if not cancelled.is_set() or isinstance(exc, CommandCleanupError):
                        tail = traceback.format_exc()
                        if isinstance(exc, ToolError):
                            task = self.jobs[jid].get("task_dir")
                            tail = exc.log_tail or (tail_lines(Path(task) / "logs" / "run.log", 100)
                                                    if task else "")
                        self.update(jid, status="failed", stage_status="failed",
                                    finished=now_iso(), cmd_pid=None, error=str(exc), log_tail=tail)
                self._diagnose(jid)
            finally:
                try:
                    with self.lock:
                        if self.jobs[jid].get("status") == "cancelling":
                            self.update(jid, status="cancelled", stage_status="cancelled",
                                        cmd_pid=None, finished=now_iso())
                finally:
                    if slot is not None:
                        slot.close()
                    with self.lock:
                        self._owned.pop(jid).close()
                        self._cancel.pop(jid)
                        self.events[jid].set()
                    self.queue.task_done()
