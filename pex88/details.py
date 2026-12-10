"""Job details and failure diagnosis for the web UI."""

import json
import os
import re
from datetime import datetime
from pathlib import Path

from . import paths, technologies
from .util import atomic_write_json, read_json, read_text, tail_lines

STEP_ORDER = ["setup", "extract", "lvs", "query", "starrc", "template"]

STEP_LABELS = {
    "extract": "Extract .cdl and .gds",
    "setup": "Configure setup",
    "lvs": "Calibre LVS",
    "query": "Calibre Query",
    "starrc": "StarRC extraction",
    "template": "Post-layout template",
}


def _stamp(path):
    try:
        return datetime.fromtimestamp(Path(path).stat().st_mtime).strftime("%Y-%m-%d %H:%M:%S")
    except Exception:
        return ""


_LOG_STAGE = re.compile(r"^===== \[([0-9-]{10} [0-9:]{8})\] ([A-Za-z0-9_]+) =====", re.M)
_STAT_LINE = re.compile(
    r"PROCESSOR COUNT\s*=\s*(\d+)"
    r"|Base products running on (\d+) cores"
    r"|(?:TOTAL\s+)?CPU TIME\s*=\s*([\d.]+)\s+REAL TIME\s*=\s*([\d.]+)")

_LOG_TEXT = {}
_LOG_TEXT_MAX = 4
_LOG_SCAN = {}
_LOG_SCAN_MAX = 16


def _log_signature(task):
    base = Path(task) / "logs" / "run.log"
    for path in (base, Path(str(base) + ".gz")):
        try:
            info = path.stat()
            return (str(path), int(info.st_mtime_ns), int(info.st_size))
        except OSError:
            continue
    return ("", 0, 0)


def _log_text(task):
    """Decompress the run log once per signature and keep it for the session."""
    sig = _log_signature(task)
    cached = _LOG_TEXT.get(sig)
    if cached is not None:
        return cached
    text = read_text(Path(task) / "logs" / "run.log")
    _LOG_TEXT[sig] = text
    while len(_LOG_TEXT) > _LOG_TEXT_MAX:
        _LOG_TEXT.pop(next(iter(_LOG_TEXT)))
    return text


def _cached_scan(task, kind, builder):
    """Cache a derived log summary in memory and under ~/.pex88/cache/details."""
    import hashlib

    sig = _log_signature(task)
    key = (sig, kind)
    if key in _LOG_SCAN:
        return _LOG_SCAN[key]
    cache_file = None
    try:
        digest = hashlib.sha1(("%s|%s|%s" % sig).encode("utf-8")).hexdigest()[:16]
        cache_file = Path.home() / ".pex88" / "cache" / "details" / (
            "%s_%s.json" % (digest, kind))
    except Exception:
        cache_file = None
    if cache_file is not None and cache_file.is_file():
        cached = read_json(cache_file, None)
        if (isinstance(cached, dict) and cached.get("sig") == list(sig)
                and "value" in cached):
            _LOG_SCAN[key] = cached["value"]
            return cached["value"]
    value = builder()
    _LOG_SCAN[key] = value
    while len(_LOG_SCAN) > _LOG_SCAN_MAX:
        _LOG_SCAN.pop(next(iter(_LOG_SCAN)))
    if cache_file is not None:
        try:
            cache_file.parent.mkdir(parents=True, exist_ok=True)
            atomic_write_json(cache_file, {"sig": list(sig), "value": value})
        except OSError:
            pass
    return value


def _log_starts(task):
    """Stage start times recorded by the backend in logs/run.log."""
    def build():
        text = _log_text(task)
        return {m.group(2): m.group(1) for m in _LOG_STAGE.finditer(text)}
    return _cached_scan(task, "starts", build)


def _parse_time(text):
    try:
        return datetime.strptime(text, "%Y-%m-%d %H:%M:%S")
    except Exception:
        return None


def _duration(start, end):
    a, b = _parse_time(start), _parse_time(end)
    if not a or not b:
        return ""
    seconds = max(0, int((b - a).total_seconds()))
    if seconds < 60:
        return "%ds" % seconds
    if seconds < 3600:
        return "%dm %ds" % (seconds // 60, seconds % 60)
    return "%dh %dm" % (seconds // 3600, (seconds % 3600) // 60)


def _span_text(start, end):
    """'20:56:13 → 20:58:58 (2m 45s)' when both ends are known."""
    if not start:
        return ""
    if not end:
        return start[11:19] if len(start) >= 19 else start
    if start[:10] == end[:10]:
        left, right = start[11:19], end[11:19]
    else:
        left, right = start, end
    return "%s → %s (%s)" % (left, right, _duration(start, end))


def _stage_times(task, ids, log_names, first_start, last_end):
    """Return {id: span text} using run.log stage markers."""
    starts = _log_starts(task)
    points = []
    for stage_id, log_name in zip(ids, log_names):
        if stage_id == ids[0] and first_start:
            points.append(first_start)
        else:
            points.append(starts.get(log_name or stage_id, ""))
    out = {}
    for i, stage_id in enumerate(ids):
        start = points[i]
        end = points[i + 1] if i + 1 < len(points) and points[i + 1] else (
            last_end if i == len(ids) - 1 else "")
        out[stage_id] = _span_text(start, end)
    return out


def _stage_cpu_stats(task):
    """Max Calibre processor count seen in each run.log stage.

    Calibre prints ``PROCESSOR COUNT = N`` at module boundaries and
    ``Base products running on N cores`` when licensing is applied.  The max
    over a stage tells whether that stage actually ran in parallel; PHDB/PDB
    and small cells often stay at 1-2 even when ``-turbo`` asks for more.
    One combined regex per stage keeps the scan linear on multi-MB logs.
    """
    def build():
        text = _log_text(task)
        parts = _LOG_STAGE.split(text)
        out = {}
        for i in range(1, len(parts) - 2, 3):
            stage_id, body = parts[i + 1], parts[i + 2]
            counts = []
            times = []
            for match in _STAT_LINE.finditer(body):
                if match.group(1):
                    counts.append(int(match.group(1)))
                elif match.group(2):
                    counts.append(int(match.group(2)))
                elif match.group(3):
                    times.append((float(match.group(3)), float(match.group(4))))
            eff = None
            if times:
                cpu, real = max(times, key=lambda item: item[1])
                if real > 0:
                    eff = cpu / real
            out[stage_id] = {"max": max(counts) if counts else None, "eff": eff}
        return out
    return _cached_scan(task, "cpu", build)


def _stage_to_step(stage):
    return {
        "prepare": "extract",
        "lvs": "lvs",
        "query": "query",
        "starrc": "starrc",
        "template": "template",
    }.get(stage or "", "extract")


def _step_status(job, step, order_index, current_index):
    status = job.get("status")
    if status == "done":
        return "done"
    if status == "queued":
        return "pending"
    if order_index < current_index:
        return "done"
    if order_index == current_index:
        return status if status in ("running", "failed", "cancelled") else "failed"
    return "skipped" if status in ("failed", "cancelled") else "pending"


def _layout_path(task, *parts):
    """v2 path when the job has the v2 skeleton, else the flat name."""
    task = Path(task)
    return task.joinpath(*parts) if paths.is_v2(task) else task.joinpath(parts[-1])


def _lvs_status(task, cell):
    summary = read_text(_layout_path(task, "lvs", "lvs.summary"))
    if re.search(r"LVS Comparison Status:\s*CORRECT\.", summary, re.IGNORECASE):
        return "CORRECT", summary, ""
    report = read_text(task / ("%s.lvs.report" % cell))
    return ("INCORRECT" if "INCORRECT" in summary or "INCORRECT" in report else "UNKNOWN",
            summary, report)


def _lvs_excerpt(summary, report):
    if not report:
        return summary[-4000:]
    lines = report.splitlines()
    keep = []
    for i, line in enumerate(lines):
        if any(k in line for k in (
                "Error:", "INCORRECT PORTS", "INCORRECT NETS", "INCORRECT INSTANCES",
                "missing port", "on net:", "NOT COMPARED", "Nothing in source")):
            keep.extend(lines[max(0, i - 2):i + 14])
    text = "\n".join(keep).strip()
    if not text:
        text = "\n".join(lines[-80:])
    return text[-6000:]


def _star_excerpt(task, cell, log_tail):
    star_sum = read_text(_layout_path(task, "out", "%s.star_sum" % cell))
    if star_sum:
        lines = star_sum.splitlines()
        keep = [ln for ln in lines if any(k in ln for k in (
            "Message Summary", "Error", "Warning", "End Time", "Overall:"))]
        if keep:
            return "\n".join(keep)[-6000:]
    return tail_lines(task / "logs" / "run.log", 100, 6000) or (log_tail or "")[-6000:]


def _context(text, keys, before=2, after=12, limit=6000):
    """Return line blocks around the first matching key of each kind."""
    lines = (text or "").splitlines()
    picked = set()
    for i, line in enumerate(lines):
        if any(k in line for k in keys):
            for j in range(max(0, i - before), min(len(lines), i + after + 1)):
                picked.add(j)
    if not picked:
        return ""
    out = []
    prev = None
    for j in sorted(picked):
        if prev is not None and j != prev + 1:
            out.append("...")
        out.append(lines[j])
        prev = j
    return "\n".join(out)[-limit:]


def _analyze(job, task, cell, log_text, lvs_text, lvs_report):
    """Return (likely, causes, excerpt) for a failed job."""
    text = "\n".join(x for x in (log_text, lvs_text, lvs_report) if x)
    lvs_exc = _lvs_excerpt(lvs_text, lvs_report)
    job_tail = job.get("log_tail") or ""
    if job_tail and any(k in job_tail for k in (
            "Cannot create file", "pins.off", "unpaired left brace",
            "PHDB information", "2VDD", "missing port", "Nothing in source",
            "INCORRECT")):
        lvs_exc = job_tail[-6000:]

    if "Tool restarted; job interrupted" in text:
        return (
            "The web service restarted while this job was running, so JobManager "
            "marked it interrupted; the child process may have finished anyway.",
            [
                "Check whether .spf / .cc / .star_sum are complete in the task "
                "directory; if they are, the extraction itself succeeded.",
                "Run `pex88 list | grep running` before upgrading or restarting "
                "the web service; do not restart while a job is active.",
                "Editing web/app.js or web/style.css alone needs no Python restart.",
            ],
            lvs_exc or (log_text or "")[-3000:],
        )

    if "Cannot create file: svdb" in text or "pins.off" in text or "unpaired left brace" in text or "PHDB information is not available" in text:
        return (
            "Several jobs shared one task directory, so Calibre wrote svdb/ "
            "concurrently and clashed on PHDB/netsi files.",
            [
                "Allow one job per task directory; do not click Start extraction twice.",
                "For parallel runs, give each job its own task directory; pex88 "
                "creates a fresh one for every job since v2.0.",
                "Delete the damaged svdb/, lvs.summary and .sp, then rerun the "
                "job alone or start a new task directory.",
            ],
            _context(text, ["Cannot create file", "pins.off", "unpaired left brace",
                            "PHDB information"]) or lvs_exc or (log_text or "")[-3000:],
        )

    if "Nothing in source" in text:
        return (
            "The CDL is an empty subcircuit shell with no devices, so LVS had "
            "no source netlist to compare against.",
            [
                "Export the CDL with auCdl (simSimulator=auCdl), not a plain cdl view.",
                "Confirm the cell schematic contains real devices and that the "
                "top .SUBCKT matches the layout top cell.",
                "Open in/<cell>.cdl: it should contain X instances, not only "
                ".SUBCKT and .ENDS.",
            ],
            _context(text, ["Nothing in source"]) or lvs_exc or (log_text or "")[-3000:],
        )

    if "0 on net: 0" in text and "2VDD" in text:
        return (
            "A pin name starts with a digit (for example 2VDD). The CDL writer "
            "turns it into 0, and Calibre reads 0 as global ground.",
            [
                "Rename 2VDD to a letter-first name such as VDD2 on the design "
                "side; update both the symbol and the layout.",
                "Editing the 0 in the CDL text does not help; Calibre still "
                "parses the original digit-leading name.",
                "Re-export GDS and CDL, then rerun LVS.",
            ],
            _context(text, ["0 on net: 0", "INCORRECT PORTS", "2VDD"]) or lvs_exc or (log_text or "")[-3000:],
        )

    if "missing port" in text and "SUB" in text:
        return (
            "The layout has no real SUB terminal: the cellview may carry only a "
            "virtual terminal, with no pin label, metal or diffusion underneath.",
            [
                "Add a real p+ substrate tap (RX/BPNH) and an M1/M2 connection in "
                "the layout, then place the SUB label.",
                "Alternatively treat SUB as an internal substrate net and remove "
                "it from the CDL .SUBCKT port list; you lose the external SUB "
                "pin check.",
                "Do not drop a label on an arbitrary M2 bus; confirm which net "
                "that bus belongs to first.",
            ],
            _context(text, ["missing port", "SUB on net"]) or lvs_exc or (log_text or "")[-3000:],
        )

    if "Query produced" in text and "expected 11" in text:
        return (
            "Calibre Query produced an incomplete output set, usually because "
            "svdb/ was not fully ready or LVS output was corrupted by "
            "concurrent writes.",
            [
                "Confirm lvs.summary reports CORRECT and that svdb/ is complete.",
                "Check whether another job is using the same task directory.",
                "Clear svdb/ and rerun this job on its own.",
            ],
            tail_lines(task / "logs" / "run.log", 100, 5000) or (log_text or "")[-3000:],
        )

    if "BASE_License.C@386" in text:
        return (
            "StarRC license or version mismatch.",
            [
                "Use S-2021.06-SP5-6.",
                "Check that STARRC_HOME and PATH point at the same installation.",
                "Run lmstat to confirm a StarRC license seat is available.",
            ],
            tail_lines(task / "logs" / "run.log", 80, 5000) or (log_text or "")[-3000:],
        )

    if "StarRC did not produce a valid .spf" in text:
        return (
            "StarRC finished without a valid .spf; extraction failed inside the "
            "StarRC stage.",
            [
                "Check TCAD_GRD_FILE / MAPPING_FILE / POWER_GROUND_NETS in star.cmd.",
                "Read the Message Summary in .star_sum and the star/ directory.",
                "Confirm the .nxtgrd file for this corner exists.",
            ],
            _star_excerpt(task, cell, log_text),
        )

    if "Command not found:" in text:
        return (
            "An external EDA command was not found because the environment was "
            "not fully loaded.",
            [
                "Source edaenv after login and confirm calibre / StarXtract / "
                "strmout / si are on PATH.",
                "Start the web service from a shell that already has the EDA "
                "environment.",
            ],
            tail_lines(task / "logs" / "run.log", 80, 5000) or (log_text or "")[-3000:],
        )

    if "No module named 'encodings'" in text:
        return (
            "Python picked up the Cadence libpython and lost its interpreter prefix.",
            [
                "Use the bin/pex88 wrapper; it clears PYTHONHOME/PYTHONPATH and "
                "drops Cadence libpython paths.",
                "Do not call pex88 with the system python directly.",
            ],
            tail_lines(task / "logs" / "run.log", 80, 5000) or (log_text or "")[-3000:],
        )

    return (
        "The job failed in stage %s and the log matches no single known "
        "pattern; use the excerpt below to narrow it down." % job.get("stage", "unknown"),
        [
            "Start with the INCORRECT sections of lvs.summary / *.lvs.report.",
            "Read the last 100 lines of logs/run.log and the log_tail in job.json.",
            "Make sure no other job shares this task directory.",
        ],
        _context(text, ["Error:", "INCORRECT PORTS", "INCORRECT NETS",
                        "INCORRECT INSTANCES"]) or lvs_exc or _star_excerpt(task, cell, log_text),
    )


def _human_size(size):
    if size >= 1024 * 1024 * 1024:
        return "%.1f GB" % (size / 1073741824.0)
    if size >= 1024 * 1024:
        return "%.1f MB" % (size / 1048576.0)
    if size >= 1024:
        return "%.1f KB" % (size / 1024.0)
    return "%d B" % size


def _dir_totals(task):
    """Recursive file count and byte size of the whole job directory.

    Symlinks count as one file and contribute no bytes, so a pdk/rules link
    never pulls the 150 MB PDK file into the job footprint.
    """
    task = Path(task)
    files = 0
    total = 0
    if not task.is_dir():
        return {"files": 0, "bytes": 0, "size": "0 B"}
    for dirpath, dirnames, filenames in os.walk(task, followlinks=False):
        for name in list(dirnames):
            path = Path(dirpath) / name
            if path.is_symlink():
                dirnames.remove(name)
                files += 1
        for name in filenames:
            path = Path(dirpath) / name
            try:
                if path.is_symlink():
                    files += 1
                    continue
                st = path.stat()
            except OSError:
                continue
            files += 1
            total += st.st_size
    return {"files": files, "bytes": total, "size": _human_size(total)}

def _totals_stamp(task):
    """Cheap signature: mtimes of the task dir and its top-level entries."""
    try:
        stamp = [int(Path(task).stat().st_mtime_ns)]
        for entry in Path(task).iterdir():
            try:
                stamp.append(int(entry.stat().st_mtime_ns))
            except OSError:
                stamp.append(0)
        return sorted(stamp)
    except OSError:
        return []


def job_totals(job):
    """Directory totals with an on-disk cache for finished jobs.

    Walking a multi-GB task directory takes seconds; the details dialog now
    opens without totals and asks for them separately, so repeat opens hit the
    cache while running jobs are always measured live.
    """
    task = Path(job.get("task_dir") or "")
    if not task.is_dir():
        return {"files": 0, "bytes": 0, "size": "0 B"}
    status = job.get("status")
    if status not in ("done", "failed", "cancelled"):
        return _dir_totals(task)
    cache_dir = Path.home() / ".pex88" / "cache" / "totals"
    cache_file = cache_dir / ("%s.json" % re.sub(r"[^A-Za-z0-9_.-]", "_",
                                                  job.get("id") or "job"))
    stamp = _totals_stamp(task)
    cached = read_json(cache_file, None) if cache_file.is_file() else None
    if (isinstance(cached, dict) and cached.get("task") == str(task)
            and cached.get("stamp") == stamp and cached.get("finished") == job.get("finished")
            and isinstance(cached.get("totals"), dict)):
        return cached["totals"]
    totals = _dir_totals(task)
    try:
        cache_dir.mkdir(parents=True, exist_ok=True)
        atomic_write_json(cache_file, {"task": str(task), "stamp": stamp,
                                       "finished": job.get("finished"),
                                       "totals": totals})
    except OSError:
        pass
    return totals


def _fmt_bytes(path):
    p = Path(path)
    try:
        if p.is_dir():
            files = [x for x in p.rglob("*") if x.is_file()]
            total = 0
            for item in files:
                try:
                    total += item.stat().st_size
                except OSError:
                    pass
            # Two lines: the UI centers and stacks them in the size cell.
            return "%d files\n%s" % (len(files), _human_size(total))
        size = p.stat().st_size
    except Exception:
        return ""
    return _human_size(size)


def _vc_text(spec, tech):
    from . import lvsopts

    lvs = lvsopts.resolve(spec, tech)
    label = lvsopts.VC_LABELS.get(lvs["virtual_connect"], lvs["virtual_connect"])
    if lvs["virtual_connect"] == "power_ground":
        label += " (%s)" % " ".join(lvs["names"])
    return label


def _setup_items(job, cfg, spec, cell):
    """Rows for the Setup block: one dict per label/value pair."""
    from .technologies import technology

    tech_id = spec.get("technology") or "gf45"
    tech = technology(cfg, tech_id) or {}
    temp = spec.get("temp")
    if temp is None:
        temp = tech.get("default_temp")
    items = [
        {"label": "Technology", "value": tech.get("label") or tech_id},
        {"label": "Format", "value": (spec.get("format") or tech.get("default_format") or "").upper()},
        {"label": "Level", "value": spec.get("level") or tech.get("default_level") or ""},
        {"label": "Corner", "value": spec.get("corner") or tech.get("default_corner") or ""},
        {"label": "Temperature", "value": ("%s °C" % temp) if temp is not None else ""},
        {"label": "Threads", "value": spec.get("threads") or ""},
        {"label": "Virtual connect", "value": _vc_text(spec, tech)},
        {"label": "Mode", "value": "Virtuoso library" if spec.get("mode") == "lib" else "GDS + CDL files"},
        {"label": "Cell", "value": cell},
    ]
    outputs = job.get("outputs") or {}
    if outputs.get("extraction_mode"):
        items.append({"label": "Extraction mode", "value": outputs["extraction_mode"]})
    if outputs.get("xcell_hits"):
        hits = ", ".join("%s x%d" % (name, count)
                         for name, count in sorted(outputs["xcell_hits"].items()))
        if outputs.get("xcell_ack") == "continue":
            hits += " (continued anyway)"
        items.append({"label": "xcell devices", "value": hits})
    if spec.get("mode") == "lib":
        items.append({"label": "Library", "value": spec.get("lib") or ""})
        try:
            from .views import resolve_lib_path

            items.append({"label": "Library path",
                          "value": str(resolve_lib_path(spec.get("cdslib") or "",
                                                        spec.get("lib") or "")),
                          "mono": True})
        except Exception as exc:
            items.append({"label": "Library path", "value": "unresolved: %s" % exc})
        items += [
            {"label": "Layout view", "value": spec.get("view") or "layout"},
            {"label": "CDL view", "value": spec.get("cdl_view") or "schematic"},
            {"label": "cds.lib", "value": spec.get("cdslib") or "", "mono": True},
        ]
    else:
        items += [
            {"label": "GDS", "value": spec.get("gds") or "", "mono": True},
            {"label": "CDL", "value": spec.get("cdl") or "", "mono": True},
        ]
    if spec.get("power_nets"):
        items.append({"label": "Power/ground", "value": spec.get("power_nets")})
    if spec.get("lvs_filter"):
        items.append({"label": "LVS filter", "value": ", ".join(spec.get("lvs_filter"))})
    items += [
        {"label": "Out root", "value": spec.get("out_root") or tech.get("out_root") or "", "mono": True},
        {"label": "Task dir", "value": job.get("task_dir") or "", "mono": True},
    ]
    return items


def _postsim_step(job):
    """Final table row for the optional library view, shown even when pending."""
    view = job.get("postsim_view")
    if view:
        created = job.get("postsim_view_created") or ""
        if len(created) >= 19:
            created = created[11:19]
        return {"id": "create_view", "label": "Create post-sim view",
                "status": "done", "time": created,
                "detail": "%s: %s" % (job.get("postsim_view_type") or "view", view),
                "action": "postsim"}
    return {"id": "create_view", "label": "Create post-sim view",
            "status": "pending", "time": "", "detail": "not created yet",
            "action": "postsim"}


def _plan_brief(job):
    """One-line summary of the cached plans, for the schrc step detail."""
    try:
        from .reduction import service as reduction_service
        plans = reduction_service.list_plan_caches(job)
    except Exception:
        plans = []
    bits = []
    if plans:
        bits.append("%d ready" % len(plans))
        latest = plans[0].get("options") or {}
        if latest:
            bits.append("latest %s/%s K%s" % (
                latest.get("algorithm") or "auto",
                latest.get("ground_mode") or "rc",
                latest.get("kcc", 3)))
    if job.get("auto_plan_state") == "running":
        done = job.get("auto_plan_done") or 0
        total = job.get("auto_plan_total") or 0
        bits.append("1 running" + ((" %d/%d" % (done, total)) if total else ""))
    return ", ".join(bits)


def _rc_schematic_step(job):
    """Optional final step: reduced-RC DSPF view, DSPF jobs only."""
    spec = job.get("spec") or {}
    if (spec.get("format") or "").lower() != "dspf":
        return None
    brief = _plan_brief(job)
    plans = ("; plans: " + brief) if brief else "; no plan cached"
    view = job.get("rc_view")
    legacy = False
    if not view:
        view = job.get("rc_schematic_view")
        legacy = bool(view)
    if view:
        created = job.get("rc_view_time") or job.get("rc_schematic_time") or ""
        if len(created) >= 19:
            created = created[11:19]
        detail = ("legacy schematic: %s" % view if legacy else "DSPF view: %s" % view) + plans
        return {"id": "rc_schematic", "label": "Generate schematic with RC",
                "status": "done", "time": created,
                "detail": detail, "action": "rc_schematic"}
    return {"id": "rc_schematic", "label": "Generate schematic with RC",
            "status": "pending", "time": "",
            "detail": "not generated yet" + plans, "action": "rc_schematic"}


def _output_items(job, task, cell, tech_id):
    """Rows for the Outputs block: label, absolute path and size."""
    spec = job.get("spec") or {}
    fmt = spec.get("format") or "dspf"
    caps = technologies.builtin_capabilities(tech_id)
    ext = caps.get("netlist_ext") or fmt
    netlist = (job.get("outputs") or {}).get("netlist") or str(paths.netlist(task, cell, ext))
    candidates = [
        ("GDS", task / "in" / ("%s.gds" % cell)),
        ("CDL", task / "in" / ("%s.cdl" % cell)),
        ("LVS report", paths.lvs_report(task, cell)),
        ("Extracted netlist", Path(netlist)),
    ]
    if caps.get("starrc_outputs"):
        candidates += [
            ("LVS summary", _layout_path(task, "lvs", "lvs.summary")),
            ("StarRC summary", _layout_path(task, "out", "%s.star_sum" % cell)),
            ("Coupling caps", _layout_path(task, "out", "%s.cc" % cell)),
            ("Query output", _layout_path(task, "lvs", "query_output_StarRC")),
            ("Post-sim template", _layout_path(task, "out", "postsim.scs")),
        ]
    # Directory products are shown as one row with their recursive size;
    # single reports stay individual files.
    svdb = paths.svdb(task)
    for label, folder in (("Reduction & plans", task / "reduction"),
                          ("Logs", task / "logs")):
        if folder.is_dir():
            candidates.append((label, folder))
    if svdb.is_dir() or (paths.is_v2(task) and caps.get("clean_svdb")):
        candidates.append(("Calibre svdb", svdb))
    for label, path in (("PEX deck", paths.deck(task, "pex.deck")),
                        ("LVS deck", paths.deck(task, "lvs.deck"))):
        if path.is_file():
            candidates.append((label, path))
    view_path = job.get("postsim_view_path")
    if view_path:
        candidates.append(("Post-sim view", Path(view_path)))
    rows = []
    for label, path in candidates:
        path = Path(path)
        exists = path.exists()
        note = ""
        if label == "Calibre svdb" and not exists and job.get("status") == "done" \
                and paths.is_v2(task):
            stats = job.get("svdb_stats") or {}
            if stats.get("files") is not None:
                note = "%d files · %s · auto-deleted" % (
                    int(stats.get("files") or 0),
                    _human_size(int(stats.get("bytes") or 0)))
            else:
                note = "— files · — · auto-deleted"
        rows.append({"label": label, "path": str(path),
                     "size": _fmt_bytes(path) if exists else "",
                     "exists": exists, "note": note})
    return rows


def _calibre_details(job, cfg, spec, task, cell, with_totals=True,
                     with_log_stats=True):
    """Generic stage table for the Calibre technologies (no GF45 diagnosis)."""
    from .technologies import technology

    tech = technology(cfg, spec.get("technology") or "")
    stages = (tech or {}).get("stages") or [{"id": "run", "label": "Run"}]
    status = job.get("status")
    current = job.get("stage")
    index = next((i for i, item in enumerate(stages) if item["id"] == current), None)
    stage_ids = [item["id"] for item in stages]
    times = _stage_times(task, stage_ids, stage_ids,
                         job.get("started") or job.get("created") or "",
                         job.get("finished") or "") if with_log_stats else {}
    cpu_stats = _stage_cpu_stats(task) if with_log_stats else {}
    steps = []
    for i, item in enumerate(stages):
        if status == "done":
            state = "done"
        elif index is None:
            state = "pending" if status == "queued" else "skipped"
        elif i < index:
            state = "done"
        elif i == index:
            state = "running" if status == "running" else status
        else:
            state = "pending"
        detail = ""
        if item["id"] == "prepare":
            gds = task / "in" / ("%s.gds" % cell)
            cdl = task / "in" / ("%s.cdl" % cell)
            detail = "GDS %s; CDL %s" % (
                ("%.1f KB" % (gds.stat().st_size / 1024.0)) if gds.is_file() else "missing",
                ("%.1f KB" % (cdl.stat().st_size / 1024.0)) if cdl.is_file() else "missing")
        elif item["id"] == "lvs":
            detail = "lvs.report %s" % ("present" if paths.lvs_report(task, cell).is_file() else "missing")
        elif item["id"] in ("extract", "format"):
            outputs = job.get("outputs") or {}
            detail = outputs.get("netlist") or ("format=%s; level=%s" % (
                spec.get("format"), spec.get("level")))
        cpus = cpu_stats.get(item["id"]) or {}
        bits = []
        if cpus.get("max"):
            bits.append("max %d CPU%s" % (cpus["max"], "" if cpus["max"] == 1 else "s"))
        if cpus.get("eff") is not None:
            bits.append("effective %.1f cores" % cpus["eff"])
        if bits:
            detail += ("; " if detail else "") + "; ".join(bits)
        steps.append({"id": item["id"], "label": item["label"], "status": state,
                      "time": times.get(item["id"], ""), "detail": detail})
    steps.append(_postsim_step(job))
    rc_step = _rc_schematic_step(job)
    if rc_step:
        steps.append(rc_step)
    failure = None
    if status == "failed":
        failure = {"step": current, "label": next((x["label"] for x in stages if x["id"] == current), current),
                   "likely": job.get("error") or "", "causes": [],
                   "excerpt": _log_excerpt(task) if with_log_stats else ""}
    return {"job": {"id": job.get("id"), "status": status, "stage": current,
                    "progress": job.get("progress"),
                    "progress_est": job.get("progress_est"),
                    "stage_frac": job.get("stage_frac"),
                    "stage_elapsed_sec": job.get("stage_elapsed_sec"),
                    "eta_sec": job.get("eta_sec"),
                    "task_dir": str(task),
                    "error": job.get("error")},
            "setup": _setup_items(job, cfg, spec, cell),
            "outputs": _output_items(job, task, cell, spec.get("technology") or ""),
            "totals": _dir_totals(task) if with_totals else None,
            "steps": steps, "failure": failure}


def _log_excerpt(task, lines=120, chars=6000):
    """Tail of the run log, cached by the same signature as the stage scan."""
    def build():
        text = _log_text(task)
        tail = text.rstrip().splitlines()[-lines:]
        return chr(10).join(tail)[-chars:]
    return _cached_scan(task, "excerpt", build)


def step_log_stats(job, cfg):
    """Stage times, CPU stats and failure excerpt for the async details fill."""
    task = Path(job.get("task_dir") or "")
    spec = job.get("spec") or {}
    tech_id = spec.get("technology") or "gf45"
    if tech_id != "gf45":
        from .technologies import technology
        tech = technology(cfg, tech_id)
        stages = (tech or {}).get("stages") or [{"id": "run", "label": "Run"}]
        ids = [item["id"] for item in stages]
        times = _stage_times(task, ids, ids,
                             job.get("started") or job.get("created") or "",
                             job.get("finished") or "")
        cpu = _stage_cpu_stats(task)
    else:
        times = _stage_times(
            task, STEP_ORDER, ["", "prepare", "lvs", "query", "starrc", "template"],
            job.get("started") or job.get("created") or "",
            job.get("finished") or "")
        cpu = {}
    excerpt = _log_excerpt(task) if job.get("status") == "failed" else ""
    return {"times": times, "cpu": cpu, "excerpt": excerpt}


def build_details(job, cfg, with_totals=True, with_log_stats=True):
    task = Path(job.get("task_dir") or "")
    cell = job.get("cell") or (job.get("spec") or {}).get("cell") or ""
    spec = job.get("spec") or {}
    if (spec.get("technology") or "gf45") != "gf45":
        return _calibre_details(job, cfg, spec, task, cell, with_totals,
                                with_log_stats)
    status = job.get("status")
    current_step = _stage_to_step(job.get("stage"))
    current_index = STEP_ORDER.index(current_step) if current_step in STEP_ORDER else 0

    gds = task / "in" / ("%s.gds" % cell)
    cdl = task / "in" / ("%s.cdl" % cell)
    lvs_status, lvs_summary, lvs_report = _lvs_status(task, cell)
    qdir = _layout_path(task, "lvs", "query_output_StarRC")
    qcount = len([p for p in qdir.iterdir() if p.is_file()]) if qdir.is_dir() else 0
    spf = _layout_path(task, "out", "%s.spf" % cell)
    tpl = _layout_path(task, "out", "postsim.scs")

    lvs_detail = "%s; ports/nets/instances see lvs.summary" % lvs_status
    if status == "failed" and job.get("stage") == "lvs":
        lvs_detail = "job failed at LVS; see the log excerpt (files may be from another run if task_dir was shared)"
    details = {
        "setup": "mode=%s; corner=%s; temp=%s; threads=%s; power/ground=%s" % (
            spec.get("mode", "file"), spec.get("corner"), spec.get("temp"),
            spec.get("threads"), " ".join(job.get("power_nets") or [])),
        "extract": "GDS %s; CDL %s" % (
            ("%.1f KB" % (gds.stat().st_size / 1024.0)) if gds.is_file() else "missing",
            ("%.1f KB" % (cdl.stat().st_size / 1024.0)) if cdl.is_file() else "missing"),
        "lvs": lvs_detail,
        "query": "%d/11 files" % qcount,
        "starrc": ("%s; %s" % (("%.1f KB" % (spf.stat().st_size / 1024.0)) if spf.is_file() else "missing",
                              "star_sum present" if _layout_path(task, "out", "%s.star_sum" % cell).is_file() else "star_sum missing")),
        "template": "postsim.scs present" if tpl.is_file() else "postsim.scs missing",
    }
    times = _stage_times(
        task, STEP_ORDER, ["", "prepare", "lvs", "query", "starrc", "template"],
        job.get("started") or job.get("created") or "",
        job.get("finished") or "") if with_log_stats else {}

    steps = []
    for i, step in enumerate(STEP_ORDER):
        steps.append({
            "id": step,
            "label": STEP_LABELS[step],
            "status": _step_status(job, step, i, current_index),
            "time": times.get(step, ""),
            "detail": details.get(step, ""),
        })
    steps.append(_postsim_step(job))
    rc_step = _rc_schematic_step(job)
    if rc_step:
        steps.append(rc_step)

    failure = None
    if status == "failed":
        diagnosis = job.get("diagnosis")
        if isinstance(diagnosis, dict) and diagnosis.get("cause_id"):
            failure = {
                "step": current_step,
                "label": STEP_LABELS.get(current_step, current_step),
                "likely": diagnosis.get("cause_title") or diagnosis.get("cause") or "",
                "causes": diagnosis.get("fix") or [],
                "excerpt": diagnosis.get("excerpt") or "",
                "cause_id": diagnosis.get("cause_id"),
                "confidence": diagnosis.get("confidence"),
                "kb_version": diagnosis.get("kb_version"),
            }
        else:
            log_text = (job.get("log_tail") or "") + "\n" + tail_lines(
                task / "logs" / "run.log", 200, 30000)
            likely, causes, excerpt = _analyze(job, task, cell, log_text, lvs_summary, lvs_report)
            failure = {
                "step": current_step,
                "label": STEP_LABELS.get(current_step, current_step),
                "likely": likely,
                "causes": causes,
                "excerpt": excerpt,
            }

    return {
        "job": {
            "id": job.get("id"),
            "status": status,
            "stage": job.get("stage"),
            "progress": job.get("progress"),
            "progress_est": job.get("progress_est"),
            "stage_frac": job.get("stage_frac"),
            "stage_elapsed_sec": job.get("stage_elapsed_sec"),
            "eta_sec": job.get("eta_sec"),
            "task_dir": str(task),
            "error": job.get("error"),
        },
        "setup": _setup_items(job, cfg, spec, cell),
        "outputs": _output_items(job, task, cell, "gf45"),
        "totals": _dir_totals(task) if with_totals else None,
        "steps": steps,
        "failure": failure,
    }
