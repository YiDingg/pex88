"""Stage-internal progress estimates for long Calibre/StarRC steps.

The backend only updates ``progress`` at stage boundaries, so LVS and PEX
appear frozen for minutes.  This reporter runs beside a job and publishes:

* ``progress_est``  -- overall percent including the current stage estimate
* ``stage_frac``    -- estimated fraction inside the current stage (0..1)
* ``stage_source``  -- ``marker`` (a real log milestone) or ``estimate``
* ``stage_elapsed_sec`` / ``eta_sec`` -- elapsed and remaining seconds

Two inputs feed the fraction: known log milestones and the median duration of
the same (technology, level, format, size bucket, stage) from past jobs.
Milestones never move backwards; the time estimate is capped below 100 % so a
short estimate cannot fake completion.
"""

import re
import statistics
import threading
import time
from datetime import datetime
from pathlib import Path

from .util import atomic_write_json, read_json

# start/end overall percent for each stage; the backend already writes the
# start value, the reporter only fills the interval in between.
STAGE_BOUNDS = {
    "t28": {"prepare": (5, 10), "lvs": (15, 40), "phdb": (45, 55),
            "pdb": (55, 75), "format": (75, 99)},
    "t12": {"prepare": (5, 10), "lvs": (15, 40), "phdb": (45, 55),
            "extract": (60, 99)},
    "gf22": {"prepare": (5, 10), "configure": (10, 20), "lvs": (20, 45),
             "extract": (55, 99)},
    "gf45": {"prepare": (5, 10), "lvs": (15, 40), "query": (45, 55),
             "starrc": (60, 90), "template": (92, 99)},
}

# Fallback duration in seconds; replaced by the local median once available.
DEFAULT_SECONDS = {
    "t28": {"prepare": 8, "lvs": 180, "phdb": 20, "pdb": 40, "format": 120},
    "t12": {"prepare": 8, "lvs": 90, "phdb": 12, "extract": 40},
    "gf22": {"configure": 5, "lvs": 90, "extract": 40},
    "gf45": {"lvs": 120, "query": 10, "starrc": 180, "template": 5},
}

# Milestone patterns per stage.  Fractions are conservative lower bounds: the
# first match wins, later lines only move the marker forward.
MILESTONES = {
    "lvs": [
        (r"LICENSING MODULE COMPLETED", 0.05),
        (r"RULE FILE COMPILATION MODULE COMPLETED", 0.12),
        (r"LAYOUT DATABASE CONSTRUCTOR COMPLETED", 0.30),
        (r"SOURCE DATABASE CONSTRUCTOR COMPLETED", 0.45),
        (r"DEVICE RECOGNITION", 0.55),
        (r"COMPARISON (COMPLETED|DONE)", 0.70),
        (r"LVS completed", 0.99),
    ],
    "phdb": [(r"PHDB", 0.60)],
    "pdb": [(r"PDB", 0.60)],
    "format": [(r"Setup for PEX", 0.10), (r"WRITING TO PDB", 0.85),
               (r"Extraction complete", 0.99)],
    "extract": [(r"Setup for PEX", 0.10), (r"WRITING TO PDB", 0.85),
                (r"Extraction complete", 0.99)],
    "starrc": [(r"StarXtract", 0.10), (r"Extraction", 0.50),
               (r"Writing", 0.85)],
    "query": [(r"Query", 0.50)],
}
COMPILED = {stage: [(re.compile(pat, re.I), frac) for pat, frac in items]
            for stage, items in MILESTONES.items()}

POLL_SEC = 1.5
MAX_TIME_FRAC = 0.92


def _bucket(gds):
    try:
        size = Path(gds).stat().st_size
    except OSError:
        return "lib"
    if size < 100 * 1024:
        return "xs"
    if size < 1024 * 1024:
        return "s"
    if size < 10 * 1024 * 1024:
        return "m"
    return "l"


def _parse_started(text):
    try:
        return datetime.strptime(text or "", "%Y-%m-%d %H:%M:%S")
    except ValueError:
        return None


def fraction_for(marker, elapsed, median):
    """Combine a log milestone and the elapsed/median estimate."""
    time_frac = min(MAX_TIME_FRAC, elapsed / median * MAX_TIME_FRAC) if median else 0.0
    if marker >= time_frac and marker > 0:
        return marker, "marker"
    return time_frac, "estimate"


class StageStats:
    """Small local store of past stage durations (median per key)."""

    def __init__(self, path=None):
        self.path = Path(path) if path else Path.home() / ".pex88" / "stats" / "stage_times.json"
        data = read_json(self.path)
        self.data = data if isinstance(data, dict) else {}

    def key(self, tech, level, fmt, stage, bucket):
        return "|".join([tech or "-", level or "-", fmt or "-", stage or "-", bucket or "-"])

    def median(self, key, fallback=None):
        values = self.data.get(key)
        if isinstance(values, list) and values:
            return float(statistics.median(values[-10:]))
        return fallback

    def add(self, key, seconds):
        if seconds is None or not (1.0 <= seconds <= 7200.0):
            return
        values = self.data.setdefault(key, [])
        values.append(round(float(seconds), 1))
        self.data[key] = values[-20:]
        self.save()

    def save(self):
        self.path.parent.mkdir(parents=True, exist_ok=True)
        atomic_write_json(self.path, self.data)


class ProgressReporter(threading.Thread):
    def __init__(self, manager, job_id, tech_id):
        super().__init__(name="pex88-progress-%s" % job_id, daemon=True)
        self.manager = manager
        self.job_id = job_id
        self.tech = tech_id or "t28"
        self.stats = StageStats()
        self._halt = threading.Event()
        self._offset = 0
        self._marker = 0.0
        self._marker_stage = None
        self._prev_stage = None
        self._prev_started = None
        self._prev_key = None
        self._prev_bucket = "lib"

    def stop(self):
        self._halt.set()

    # ---------- log tail ----------
    def _tail(self, path, stage):
        if stage != self._marker_stage:
            self._marker_stage = stage
            self._marker = 0.0
        patterns = COMPILED.get(stage)
        if not patterns or not path.is_file():
            return
        try:
            size = path.stat().st_size
            if stage != self._marker_stage or size < self._offset:
                self._offset = max(0, size - 200 * 1024)
            if size < self._offset:
                self._offset = 0
            with open(path, "r", encoding="utf-8", errors="replace") as fh:
                fh.seek(self._offset)
                chunk = fh.read(512 * 1024)
                self._offset = fh.tell()
        except OSError:
            return
        for line in chunk.splitlines():
            for regex, frac in patterns:
                if frac > self._marker and regex.search(line):
                    self._marker = frac

    # ---------- estimate ----------
    def _duration(self, job, stage, bucket):
        level = job.get("spec", {}).get("level") or "-"
        fmt = job.get("spec", {}).get("format") or "-"
        key = self.stats.key(self.tech, level, fmt, stage, bucket)
        fallback = DEFAULT_SECONDS.get(self.tech, {}).get(stage, 90)
        return self.stats.median(key, fallback), key

    def _tick(self):
        job = self.manager.get(self.job_id)
        if not job:
            return
        if job.get("status") not in ("running", "queued"):
            return
        stage = job.get("stage") or ""
        started = _parse_started(job.get("stage_started"))
        bounds = STAGE_BOUNDS.get(self.tech, {}).get(stage)

        # Stage transition: remember how long the previous stage really took.
        if self._prev_stage and stage != self._prev_stage:
            if self._prev_started:
                real = (time.time() - self._prev_started)
                self.stats.add(self._prev_key, real)
            self._prev_started = None
        if bounds is None:
            return

        task = job.get("task_dir")
        if task:
            self._tail(Path(task) / "logs" / "run.log", stage)

        if started is None:
            return
        if self._prev_stage != stage or self._prev_started is None:
            self._prev_stage = stage
            self._prev_started = started.timestamp()
            gds = job.get("spec", {}).get("gds") or ""
            bucket = _bucket(gds) if gds else "lib"
            self._prev_bucket = bucket
            self._prev_key = self.stats.key(
                self.tech, job.get("spec", {}).get("level") or "-",
                job.get("spec", {}).get("format") or "-", stage, bucket)
        elapsed = max(0.0, (datetime.now() - started).total_seconds())
        median, key = self._duration(job, stage, self._prev_bucket)
        frac, source = fraction_for(self._marker, elapsed, median)

        start, end = bounds
        overall = start + frac * (end - start)
        overall = min(end - 0.4, max(float(job.get("progress") or 0), overall))
        eta = max(0, int(round(median - elapsed))) if median else None
        if job.get("status") == "queued":
            return
        prev = job.get("progress_est")
        if (prev is None or abs(float(prev) - overall) >= 0.4
                or job.get("stage_source") != source
                or abs(int(job.get("stage_elapsed_sec") or 0) - int(elapsed)) >= 5):
            self.manager.update(
                self.job_id, progress_est=round(overall, 1),
                stage_frac=round(frac, 3), stage_source=source,
                stage_elapsed_sec=int(elapsed), eta_sec=eta)

    def run(self):
        try:
            while not self._halt.wait(POLL_SEC):
                try:
                    self._tick()
                except Exception:
                    continue
        finally:
            if self._prev_stage and self._prev_started:
                self.stats.add(self._prev_key, time.time() - self._prev_started)
            self.stats.save()
