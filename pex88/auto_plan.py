"""Run the default reduction plan under a process-owned job lease."""

import os
import time

from .reduction import service
from .util import now_iso, try_file_lock


_TERMINAL = ("ready", "failed", "skipped")


def pending(mgr, job):
    if not mgr.owns(job) or job.get("status") != "done":
        return False
    spec = job.get("spec") or {}
    return (spec.get("auto_schrc_plan")
            and (spec.get("format") or "").lower() == "dspf"
            and job.get("auto_plan_state") not in _TERMINAL)


def run(mgr, job_id, *, wait=False, max_attempts=3, process_cap=None):
    """Claim, calculate and persist an attempt before releasing the lease."""
    path = mgr.jobs_root / job_id / "auto-plan.lock"
    while True:
        lease = try_file_lock(path)
        if lease is not None:
            break
        if not wait:
            return
        time.sleep(0.1)

    with lease:
        job = mgr.auto_plan_record(job_id)
        if not pending(mgr, job):
            return
        tries = int(job.get("auto_plan_tries") or 0)
        mgr.auto_plan_record(
            job_id, auto_plan_state="running", auto_plan_owner_pid=os.getpid(),
            auto_plan_started=job.get("auto_plan_started") or now_iso(),
            auto_plan_finished=None, auto_plan_error="", auto_plan_done=0,
            auto_plan_total=0, auto_plan_current="starting")

        last_progress = None

        def progress(done, total, current):
            nonlocal last_progress
            now = time.monotonic()
            if last_progress is None or now - last_progress >= 1.0 or done == total:
                mgr.auto_plan_record(job_id, auto_plan_done=done,
                                     auto_plan_total=total, auto_plan_current=current)
                last_progress = now

        try:
            plan = service.build_plan_cached(
                job, progress=progress, process_cap=process_cap,
                require_persisted=True, **service.AUTO_PLAN_OPTIONS)
        except Exception as exc:
            tries += 1
            failed = tries >= max_attempts
            mgr.auto_plan_record(
                job_id, auto_plan_state="failed" if failed else "queued",
                auto_plan_owner_pid=None, auto_plan_tries=tries,
                auto_plan_finished=now_iso() if failed else None,
                auto_plan_current="failed" if failed else "",
                auto_plan_error=str(exc))
        else:
            total = len(plan.reductions) + len(plan.skipped)
            mgr.auto_plan_record(
                job_id, auto_plan_state="ready", auto_plan_owner_pid=None,
                auto_plan_done=total, auto_plan_total=total,
                auto_plan_current="done", auto_plan_finished=now_iso(),
                auto_plan_error="", auto_plan_tries=0)
