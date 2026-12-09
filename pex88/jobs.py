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
from .util import (ToolError, atomic_write_json, now_iso, now_stamp, read_json,
                   tail_file, tail_lines, terminate_pid)

FINAL = ("done", "failed", "cancelled")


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

    Returns the removed svdb size (``{"files", "bytes"}``) or None, so the
    caller can keep showing what the automatic cleanup took away.
    """
    task = Path(job.get("task_dir") or "")
    if not task.is_dir():
        return None
    tech = (job.get("spec") or {}).get("technology") or ""
    caps = technologies.builtin_capabilities(tech)
    svdb_stats = None
    if paths.is_v2(task) and caps.get("clean_svdb"):
        svdb = paths.svdb(task)
        if svdb.is_dir():
            svdb_stats = _dir_stats(svdb)
        shutil.rmtree(svdb, ignore_errors=True)
    for name in (".dspf2oa_rc", ".dspf2oa", ".reduction_spicein"):
        shutil.rmtree(task / name, ignore_errors=True)
    sim = task / "sim"
    if sim.is_dir():
        try:
            if not any(sim.iterdir()):
                sim.rmdir()
        except OSError:
            pass
    log = task / "logs" / "run.log"
    if log.is_file():
        gz = Path(str(log) + ".gz")
        tmp = Path(str(gz) + ".tmp")
        try:
            with open(log, "rb") as src, gzip.open(tmp, "wb", compresslevel=6) as dst:
                shutil.copyfileobj(src, dst)
            tmp.replace(gz)
            log.unlink()
        except OSError:
            try:
                tmp.unlink()
            except OSError:
                pass
    return svdb_stats


def _alive(pid):
    try:
        pid = int(pid)
    except (TypeError, ValueError):
        return False
    if pid <= 0:
        return False
    try:
        os.kill(pid, 0)
        return True
    except OSError:
        return False
    except Exception:
        return True


def _with_netlist(job):
    """Normalize old records: a StarRC ``spf`` is also the job netlist."""
    out = dict(job)
    outputs = dict(out.get("outputs") or {})
    if outputs and not outputs.get("netlist") and outputs.get("spf"):
        outputs["netlist"] = outputs["spf"]
        out["outputs"] = outputs
    return out


class JobManager:
    def __init__(self, cfg, start_workers=True):
        self.cfg = cfg
        self.jobs_root = Path(cfg["out_root"]).expanduser().resolve() / ".pex88" / "jobs"
        self.jobs_root.mkdir(parents=True, exist_ok=True)
        self.jobs = {}
        self._owned = set()
        self._mtime = {}
        self.lock = threading.RLock()
        self.queue = queue.Queue()
        self.events = {}
        self._load()
        if start_workers:
            n = max(1, int(cfg.get("max_parallel", 4)))
            for i in range(n):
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
        for d in sorted(self.jobs_root.iterdir()) if self.jobs_root.is_dir() else []:
            if not d.is_dir():
                continue
            job = read_json(d / "job.json")
            if not isinstance(job, dict) or not job.get("id"):
                continue
            # A queued/running job owned by another live PEX88 process (e.g. a
            # CLI run beside the web service) is still being worked on: leave it.
            if (job.get("status") in ("queued", "running")
                    and _alive(job.get("owner_pid")) and int(job.get("owner_pid")) != os.getpid()):
                self.jobs[job["id"]] = job
                continue
            if job.get("status") in ("queued", "running"):
                job["status"] = "failed"
                job["error"] = "Tool restarted; job interrupted"
                job["stage_status"] = "failed"
                self._persist(job)
            self.jobs[job["id"]] = job

    def _rescan(self):
        """Pick up jobs created or updated by other processes (the CLI)."""
        try:
            dirs = list(self.jobs_root.iterdir())
        except OSError:
            return
        for d in dirs:
            f = d / "job.json"
            try:
                mt = f.stat().st_mtime
            except OSError:
                continue
            jid = d.name
            if jid in self._owned or self._mtime.get(jid) == mt:
                continue
            job = read_json(f)
            if isinstance(job, dict) and job.get("id"):
                self.jobs[job["id"]] = job
                self._mtime[jid] = mt

    # ---------- API ----------
    def new_job(self, spec):
        job_id = "%s-%s" % (now_stamp(), uuid.uuid4().hex[:6])
        job = {
            "id": job_id,
            "user": getpass.getuser(),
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
            self.jobs[job_id] = job
            self._owned.add(job_id)
            self.events[job_id] = threading.Event()
            self._persist(job)
            self.queue.put(job_id)
        return dict(job)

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

    def get(self, job_id):
        with self.lock:
            self._rescan()
            job = self.jobs.get(job_id)
            return _with_netlist(job) if job else None

    def list(self):
        with self.lock:
            self._rescan()
            return sorted([_with_netlist(j) for j in self.jobs.values()],
                          key=lambda x: x.get("created", ""), reverse=True)

    def cancel(self, job_id):
        with self.lock:
            job = self.jobs.get(job_id)
            if not job or job.get("status") in FINAL:
                return False
            job["status"] = "cancelled"
            job["stage_status"] = "cancelled"
            job["updated"] = now_iso()
            self._persist(job)
            pid = job.get("cmd_pid")
        if pid:
            terminate_pid(pid)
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

    def _worker(self):
        while True:
            job_id = self.queue.get()
            with self.lock:
                job = self.jobs.get(job_id)
                if not job or job.get("status") != "queued":
                    if job_id in self.events:
                        self.events[job_id].set()
                    self.queue.task_done()
                    continue
                job["status"] = "running"
                job["started"] = now_iso()
                job["stage"] = "prepare"
                job["stage_status"] = "running"
                job["updated"] = now_iso()
                self._persist(job)
            reporter = ProgressReporter(self, job_id, job.get("spec", {}).get("technology"))
            reporter.start()
            try:
                core.run_job(job, self.cfg, lambda **kw: self.update(job_id, **kw))
                finished = False
                with self.lock:
                    cur = self.jobs.get(job_id, {})
                    if cur.get("status") != "cancelled":
                        self.update(job_id, status="done", stage_status="done",
                                    finished=now_iso(), progress=100)
                        finished = True
                if finished:
                    svdb_stats = _finalize_task(self.get(job_id) or cur)
                    if svdb_stats:
                        self.update(job_id, svdb_stats=svdb_stats)
            except ToolError as e:
                with self.lock:
                    cur = self.jobs.get(job_id, {})
                    if cur.get("status") != "cancelled":
                        self.update(job_id, status="failed", stage_status="failed",
                                    finished=now_iso(), error=e.message,
                                    log_tail=e.log_tail or tail_lines(
                                        Path(cur.get("task_dir", "")) / "logs" / "run.log", 100))
                self._diagnose(job_id)
            except Exception:
                tb = traceback.format_exc()
                with self.lock:
                    cur = self.jobs.get(job_id, {})
                    if cur.get("status") != "cancelled":
                        self.update(job_id, status="failed", stage_status="failed",
                                    finished=now_iso(), error=tb.splitlines()[-1],
                                    log_tail=tb)
                self._diagnose(job_id)
            finally:
                reporter.stop()
                reporter.join(timeout=3)
                with self.lock:
                    job = self.jobs.get(job_id)
                    if job and job.get("status") in FINAL:
                        if job_id in self.events:
                            self.events[job_id].set()
                self.queue.task_done()
