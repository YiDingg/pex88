"""Job-facing service for the parasitic viewer: discovery, cache and API views."""

import csv
import hashlib
import io
import threading
import time
from pathlib import Path

from .. import __version__
from ..config import user_home
from ..log import warn
from ..util import ToolError, atomic_write_json, read_json
from . import dspf, metrics, reports

# Bump this whenever the parsed model or summary schema changes; it is part
# of the cache key and forces a rebuild after an upgrade.
PARSER_VERSION = "4"
CACHE_MAX_AGE = 30 * 24 * 3600
CACHE_MAX_FILES = 200

_LOCKS = {}
_LOCK_GUARD = threading.Lock()


def _lock(job_id):
    with _LOCK_GUARD:
        lock = _LOCKS.get(job_id)
        if lock is None:
            lock = _LOCKS[job_id] = threading.Lock()
        return lock


def _cache_dir():
    path = user_home() / "cache" / "parasitics"
    path.mkdir(parents=True, exist_ok=True)
    return path


def _cache_file(job_id):
    safe = "".join(ch for ch in job_id if ch.isalnum() or ch in "-_")
    return _cache_dir() / ("%s.json" % safe)


def _prune_cache():
    now = time.time()
    files = []
    for path in _cache_dir().glob("*.json"):
        try:
            stat = path.stat()
        except OSError:
            continue
        if now - stat.st_mtime > CACHE_MAX_AGE:
            try:
                path.unlink()
            except OSError:
                pass
            continue
        files.append((stat.st_mtime, path))
    files.sort(reverse=True)
    for _, path in files[CACHE_MAX_FILES:]:
        try:
            path.unlink()
        except OSError:
            pass


def discover(job):
    """Return the DSPF/SPF path for a completed job.

    Preference order: ``outputs.netlist`` when it is already DSPF/SPF, then
    ``<cell>.dspf/.spf``, then any DSPF/SPF in the task directory.  A SPECTRE
    or CALIBREVIEW job has no DSPF in its task directory in the current flow,
    so the caller gets a clear error instead of a silent guess.
    """
    task_raw = job.get("task_dir")
    if not task_raw:
        raise ToolError("This job has no task directory yet.")
    task = Path(task_raw)
    if not task.is_dir():
        raise ToolError("Task directory not found: %s" % task)
    cell = job.get("cell") or (job.get("spec") or {}).get("cell") or ""
    candidates = []
    netlist = (job.get("outputs") or {}).get("netlist")
    if netlist:
        candidates.append(Path(netlist))
    if cell:
        candidates.extend([task / ("%s.dspf" % cell), task / ("%s.spf" % cell),
                           task / ("%s_Dp.dspf" % cell)])
    for folder in (task, task / "out"):
        for pattern in ("*.dspf", "*.spf"):
            candidates.extend(sorted(folder.glob(pattern)))
    seen = set()
    for path in candidates:
        try:
            path = path.resolve()
        except OSError:
            continue
        if path in seen:
            continue
        seen.add(path)
        if path.is_file() and path.suffix.lower() in (".dspf", ".spf"):
            return path
    raise ToolError("No DSPF/SPF found for this job. Re-run the extraction with "
                    "Format = DSPF (SPECTRE and CALIBREVIEW jobs do not keep a "
                    "DSPF sidecar in the current flow).")


def source_info(path):
    stat = path.stat()
    return {
        "path": str(path),
        "name": path.name,
        "format": "spf" if path.suffix.lower() == ".spf" else "dspf",
        "bytes": stat.st_size,
        "mtime": stat.st_mtime,
    }


def cache_key(path):
    stat = path.stat()
    raw = "%s|%d|%d|%s" % (path.resolve(), stat.st_size,
                           int(stat.st_mtime_ns), PARSER_VERSION)
    return hashlib.sha1(raw.encode("utf-8")).hexdigest()


def _job_info(job):
    spec = job.get("spec") or {}
    return {
        "id": job.get("id"),
        "cell": job.get("cell") or spec.get("cell") or "",
        "technology": spec.get("technology") or "",
        "format": spec.get("format") or "",
        "level": spec.get("level") or "",
        "corner": spec.get("corner") or "",
        "temp": spec.get("temp"),
        "status": job.get("status") or "",
    }


def analyze_job(job, cfg=None, refresh=False, top_n=20):
    """Analyze a job, using the on-disk cache when the source is unchanged."""
    path = discover(job)
    key = cache_key(path)
    cache_file = _cache_file(job.get("id") or "job")
    with _lock(job.get("id") or "job"):
        if not refresh:
            cached = read_json(cache_file)
            if isinstance(cached, dict) and cached.get("key") == key:
                summary = cached.get("summary")
                if isinstance(summary, dict):
                    summary["cache"] = {"hit": True, "key": key}
                    summary["source"] = source_info(path)
                    summary["job"] = _job_info(job)
                    return summary

        started = time.time()
        try:
            parsed = dspf.parse(path)
        except (OSError, ValueError) as exc:
            raise ToolError(str(exc))
        calibre, starrc = reports.load(Path(job.get("task_dir") or path.parent),
                                       _job_info(job)["cell"] or path.stem)
        summary = metrics.build_summary(parsed, reports=calibre, top_n=top_n)
        summary["source"] = source_info(path)
        summary["job"] = _job_info(job)
        summary["extractor"] = {
            "calibre_report": len(calibre),
            "starrc_couplings": starrc[:50],
        }
        summary["cache"] = {
            "hit": False,
            "key": key,
            "seconds": round(time.time() - started, 3),
        }
        try:
            atomic_write_json(cache_file, {
                "key": key,
                "parser_version": PARSER_VERSION,
                "pex88_version": __version__,
                "summary": summary,
            })
        except OSError as exc:
            # A read-only or full cache directory must not break the analysis.
            warn("parasitics cache write failed for %s: %s", job.get("id"), exc)
        _prune_cache()
        return summary


def coupling_matrix(summary, limit=12):
    """Complete N x N coupling matrix for the top related nets.

    ``coupling_pairs`` is truncated for the overview payload, so build the
    matrix from the full pair list before truncation.  N shrinks when fewer
    nets have coupling data.
    """
    pairs = summary.get("coupling_pairs") or []
    score = {}
    for pair in pairs:
        for name in (pair.get("a"), pair.get("b")):
            if name:
                score[name] = score.get(name, 0.0) + float(pair.get("c") or 0.0)
    names = sorted(score, key=lambda n: score[n], reverse=True)[:limit]
    index = {name: i for i, name in enumerate(names)}
    values = [[0.0] * len(names) for _ in names]
    for pair in pairs:
        a, b = pair.get("a"), pair.get("b")
        if a in index and b in index and a != b:
            value = float(pair.get("c") or 0.0)
            values[index[a]][index[b]] = value
            values[index[b]][index[a]] = value
    return {"nets": names, "values": values}


def public_summary(summary):
    """Strip the full net list from the overview response."""
    data = {key: value for key, value in summary.items() if key != "nets"}
    data["net_count"] = len(summary.get("nets") or [])
    # Older caches predate the Ground C ranking; derive it without reparsing.
    top = dict(data.get("top") or {})
    if "ground" not in top:
        nets = summary.get("nets") or []
        top["ground"] = sorted(nets, key=lambda n: n.get("c_ground") or 0,
                               reverse=True)[:20]
    data["top"] = top
    data["coupling_matrix"] = coupling_matrix(summary)
    data["coupling_pairs"] = (summary.get("coupling_pairs") or [])[:200]
    return data


def list_nets(summary, offset=0, limit=50, sort="c_total", query="",
              min_c=0.0, min_r=0.0, min_coupling=0.0, desc=True):
    nets = list(summary.get("nets") or [])
    query = (query or "").strip().lower()
    if query:
        nets = [n for n in nets if query in n["name"].lower()]
    if min_c:
        nets = [n for n in nets if n["c_total"] >= min_c]
    if min_r:
        nets = [n for n in nets if n["r_path"] >= min_r]
    if min_coupling:
        nets = [n for n in nets if n["coupling_ratio"] >= min_coupling]

    allowed = {"name", "c_total", "c_ground", "c_coupling", "coupling_ratio",
               "fanout", "nodes", "r_edges", "c_edges", "r_path", "rc"}
    key = sort if sort in allowed else "c_total"
    nets.sort(key=lambda n: (n.get(key) or 0) if key != "name" else n["name"].lower(),
              reverse=bool(desc))
    offset = max(0, int(offset or 0))
    limit = max(1, min(500, int(limit or 50)))
    return {"total": len(nets), "offset": offset, "limit": limit,
            "items": nets[offset:offset + limit], "sort": key}


def coupling_pairs(summary, limit=200):
    pairs = list(summary.get("coupling_pairs") or [])
    limit = max(1, min(2000, int(limit or 200)))
    return {"items": pairs[:limit], "total": len(pairs)}


def net_detail(job, name, node_a=None, node_b=None):
    path = discover(job)
    try:
        parsed = dspf.parse(path)
    except (OSError, ValueError) as exc:
        raise ToolError(str(exc))
    info = _job_info(job)
    calibre, _ = reports.load(Path(job.get("task_dir") or path.parent),
                              info["cell"] or path.stem)
    data = metrics.net_detail(parsed, name, node_a=node_a, node_b=node_b,
                              report=calibre.get(name))
    if data is None:
        raise ToolError("Net not found: %s" % name)
    data["source"] = source_info(path)
    data["job"] = info
    return data


def export_csv(summary, kind, net=None, job=None):
    """Return UTF-8 CSV text for one of the three exports."""
    output = io.StringIO()
    writer = csv.writer(output, lineterminator="\n")
    if kind == "nets":
        writer.writerow(["name", "c_total_fF", "c_ground_fF", "c_coupling_fF",
                         "coupling_pct", "fanout", "nodes", "r_edges",
                         "c_edges", "r_path_ohm", "rc_ps", "split_source"])
        for n in summary.get("nets") or []:
            writer.writerow([n["name"], "%.9g" % (n["c_total"] * 1e15),
                             "%.9g" % (n["c_ground"] * 1e15),
                             "%.9g" % (n["c_coupling"] * 1e15),
                             "%.4f" % (n["coupling_ratio"] * 100),
                             n["fanout"], n["nodes"], n["r_edges"],
                             n.get("c_edges", 0),
                             "%.9g" % n["r_path"], "%.9g" % (n["rc"] * 1e12),
                             n.get("split_source", "")])
    elif kind == "coupling":
        writer.writerow(["net_a", "net_b", "coupling_fF", "pct_of_a", "pct_of_b"])
        for p in summary.get("coupling_pairs") or []:
            writer.writerow([p["a"], p["b"], "%.9g" % (p["c"] * 1e15),
                             "%.4f" % (100.0 * p.get("ratio_a", 0.0)),
                             "%.4f" % (100.0 * p.get("ratio_b", 0.0))])
    elif kind == "elements":
        if not net:
            raise ToolError("elements export needs a net name")
        if job is None:
            raise ToolError("elements export needs a job")
        detail = net_detail(job, net)
        writer.writerow(["kind", "name_a", "name_b", "value", "partner"])
        for r in detail["elements"]["resistors"]:
            writer.writerow(["R", r["a"], r["b"], "%.9g" % r["r"], ""])
        for c in detail["elements"]["capacitors"]:
            writer.writerow(["C", c["a"], c["b"], "%.9g" % (c["c"] * 1e15),
                             c.get("partner", "")])
    else:
        raise ToolError("Unknown export type: %s" % kind)
    return output.getvalue()
