"""Job-facing orchestration for reduced-schematic generation."""

import csv
import gzip
import hashlib
import json
import math
import os
import threading
import time
from dataclasses import dataclass, field
from pathlib import Path

from .. import __version__
from ..parasitics import dspf
from ..parasitics import metrics as parasitics_metrics
from ..log import warn
from ..parasitics import service as parasitics
from ..util import ToolError, now_iso, try_file_lock
from . import core, graph, netlist

# The auto plan written after an extraction uses exactly the schrc dialog's
# default settings, so its first ``Generate plan`` hits the cache instead of
# recomputing.  Keep this in sync with the defaults in web/reduction.js and
# WebHandler._reduction_options.
PRECISION_PRESETS = {
    "conservative": {
        "label": "Conservative",
        "max_r_error": 0.05,
        "negative_policy": "skip",
        "ticer_degree": 0,
        "summary": "5% star gate, negative-R nets kept unreduced, no TICER pruning",
    },
    "moderate": {
        "label": "Moderate",
        "max_r_error": 0.25,
        "negative_policy": "signed",
        "ticer_degree": 6,
        "summary": "25% star gate, signed TICER, degree-6 pruning, all coupling partners kept",
    },
    "liberal": {
        "label": "Liberal",
        "max_r_error": 0.50,
        "negative_policy": "drop",
        "ticer_degree": 6,
        "summary": "50% star gate, negative resistors dropped, TICER degree pruning 6",
    },
}
PRECISION_DEFAULT = "moderate"


def resolve_precision(precision, max_r_error=None):
    """Return (name, star_gate, negative_policy, ticer_degree).

    ``max_r_error`` overrides the preset's star gate when the caller set it
    explicitly; the negative-resistor policy and TICER pruning come from the
    preset only.
    """
    key = str(precision or PRECISION_DEFAULT).strip().lower()
    preset = PRECISION_PRESETS.get(key)
    if preset is None:
        raise ToolError("precision must be one of %s" %
                        ", ".join(sorted(PRECISION_PRESETS)))
    gate = preset["max_r_error"] if max_r_error is None else float(max_r_error)
    return key, gate, preset["negative_policy"], preset["ticer_degree"]


AUTO_PLAN_OPTIONS = {
    "kcc": 20,
    "max_nodes": 600,
    "max_r_error": 0.25,
    "algorithm": "auto",
    "ground_mode": "rc",
    "precision": PRECISION_DEFAULT,
    "nets": [],
}


@dataclass
class ReductionPlan:
    job_id: str
    source: str
    design: str
    ground_net: str
    kcc: int
    max_nodes: int
    max_r_error: float
    reductions: dict
    algorithm: str = "auto"
    ground_mode: str = "rc"
    precision: str = PRECISION_DEFAULT
    negative_policy: str = "skip"
    ticer_degree: int = 0
    skipped: list = field(default_factory=list)
    warnings: list = field(default_factory=list)
    created: str = ""
    elapsed_sec: float = None
    plan_version: int = 2
    context: dict = field(default_factory=dict)
    source_info: dict = field(default_factory=dict)
    timing: dict = field(default_factory=dict)
    execution: dict = field(default_factory=dict)
    coupling: dict = field(default_factory=dict)
    nets_requested: list = field(default_factory=list)
    nets_in_source: int = 0
    nets_processed: int = 0

    def as_dict(self):
        measured = [n.r_error for n in self.reductions.values()
                    if getattr(n, "r_error_kind", "measured") == "measured"]
        if not self.reductions:
            error_kind = "measured"
        elif len(measured) == len(self.reductions):
            error_kind = "measured"
        elif measured:
            error_kind = "mixed"
        else:
            error_kind = "claimed"
        totals = {
            "nets_in_dspf": len(self.reductions) + len(self.skipped),
            "nets_in_source": self.nets_in_source,
            "nets_requested": len(self.nets_requested) or self.nets_in_source,
            "nets_processed": self.nets_processed or (
                len(self.reductions) + len(self.skipped)),
            "nets_reduced": len(self.reductions),
            "nets_skipped": len(self.skipped),
            "source_c": sum(n.total_c for n in self.reductions.values()),
            "reduced_c": sum(n.c_ground for n in self.reductions.values())
                         + sum(c for n in self.reductions.values()
                               for _, c in n.couplings)
                         + sum(c for n in self.reductions.values()
                               for _, _, c, _ in n.boundary_caps),
            "r_branches": sum(
                (len(n.branch_r) if n.branch_r else len(n.r_edges))
                for n in self.reductions.values()),
            "cc_pairs": sum(len(n.couplings) for n in self.reductions.values()) // 2,
            "cc_total": sum(c for n in self.reductions.values()
                            for _, c in n.couplings) / 2.0,
            "max_r_error": max((n.r_error for n in self.reductions.values()),
                               default=0.0),
            "max_r_error_measured": max(measured, default=0.0),
            "max_r_error_kind": error_kind,
            "series_merged": sum(int((n.preprocess or {}).get("series_merged") or 0)
                                 for n in self.reductions.values()),
            "preprocess_input_nodes": sum(
                int((n.preprocess or {}).get("input_nodes") or 0)
                for n in self.reductions.values()),
            "preprocess_output_nodes": sum(
                int((n.preprocess or {}).get("output_nodes") or 0)
                for n in self.reductions.values()),
            "source_r_elements": sum(n.source_r for n in self.reductions.values()),
            "source_c_elements": sum(n.source_c for n in self.reductions.values()),
            "source_nodes": sum(n.source_nodes for n in self.reductions.values()),
            "reduced_r_elements": sum(
                (len(n.r_edges) if n.r_edges else len(n.branch_r))
                for n in self.reductions.values()),
            "reduced_c_elements": sum(
                len(n.c_nodes) + len(n.couplings)
                for n in self.reductions.values()),
            "reduced_nodes": sum(n.reduced_nodes for n in self.reductions.values()),
            "source_rc_max": max((n.source_rc for n in self.reductions.values()),
                                 default=0.0),
            "reduced_rc_max": max((n.r_path * n.total_c
                                   for n in self.reductions.values()),
                                  default=0.0),
        }
        return {
            "plan_version": self.plan_version,
            "pex88_version": __version__,
            "created": self.created,
            "elapsed_sec": self.elapsed_sec,
            "job_id": self.job_id,
            "source": self.source,
            "source_info": self.source_info,
            "design": self.design,
            "context": self.context,
            "ground_net": self.ground_net,
            "options": {"kcc": self.kcc, "max_nodes": self.max_nodes,
                        "max_r_error": self.max_r_error,
                        "precision": self.precision,
                        "negative_policy": self.negative_policy,
                        "ticer_degree": self.ticer_degree,
                        "algorithm": self.algorithm,
                        "ground_mode": self.ground_mode,
                        "nets": self.nets_requested},
            "timing": self.timing,
            "execution": self.execution,
            "coupling": self.coupling,
            "totals": totals,
            "nets": [n.as_dict() for n in sorted(
                self.reductions.values(), key=lambda x: x.name)],
            "skipped": self.skipped,
            "warnings": self.warnings,
        }

    @classmethod
    def from_dict(cls, data):
        reductions = {}
        for net in data.get("nets") or []:
            item = core.NetReduction.from_dict(net)
            reductions[item.name] = item
        return cls(
            job_id=data.get("job_id") or "",
            source=data.get("source") or "",
            design=data.get("design") or "",
            ground_net=data.get("ground_net") or "VSS",
            kcc=int((data.get("options") or {}).get("kcc", 20)),
            max_nodes=int((data.get("options") or {}).get("max_nodes", 600)),
            max_r_error=float((data.get("options") or {}).get("max_r_error", 0.25)),
            algorithm=(data.get("options") or {}).get("algorithm") or "auto",
            ground_mode=(data.get("options") or {}).get("ground_mode") or "rc",
            precision=(data.get("options") or {}).get("precision") or PRECISION_DEFAULT,
            negative_policy=(data.get("options") or {}).get("negative_policy") or "skip",
            ticer_degree=int((data.get("options") or {}).get("ticer_degree") or 0),
            reductions=reductions,
            skipped=list(data.get("skipped") or []),
            warnings=list(data.get("warnings") or []),
            plan_version=int(data.get("plan_version") or 1),
            context=dict(data.get("context") or {}),
            source_info=dict(data.get("source_info") or {}),
            timing=dict(data.get("timing") or {}),
            execution=dict(data.get("execution") or {}),
            coupling=dict(data.get("coupling") or {}),
            nets_requested=list((data.get("options") or {}).get("nets") or []),
            nets_in_source=int((data.get("totals") or {}).get("nets_in_source")
                               or 0),
            nets_processed=int((data.get("totals") or {}).get("nets_processed")
                               or 0),
        )


PLAN_CACHE_VERSION = 6
PLAN_CACHE_SUFFIX = ".json.gz"
APPLIED_FILE = "applied.json"
_APPLIED_LOCK = threading.Lock()


def _options_dict(kcc, max_nodes, nets, max_r_error,
                  algorithm="auto", ground_mode="rc",
                  precision=PRECISION_DEFAULT, negative_policy="skip",
                  ticer_degree=0):
    return {"kcc": int(kcc), "max_nodes": int(max_nodes),
            "max_r_error": float(max_r_error),
            "algorithm": algorithm or "auto",
            "ground_mode": ground_mode or "rc",
            "precision": precision or PRECISION_DEFAULT,
            "negative_policy": negative_policy or "skip",
            "ticer_degree": int(ticer_degree or 0),
            "nets": sorted(nets or [])}


def _cache_name(options):
    raw = json.dumps(options, sort_keys=True, separators=(",", ":"))
    return "plan_" + hashlib.sha1(raw.encode("utf-8")).hexdigest()[:12] + PLAN_CACHE_SUFFIX


def plan_cache_path(job, options):
    task_dir = job.get("task_dir")
    if not task_dir or not Path(task_dir).is_dir():
        return None
    return Path(task_dir) / "reduction" / _cache_name(options)


def _source_stamp(job):
    source = parasitics.discover(job)
    stat = source.stat()
    digest = _file_sha256(source, limit=None)
    if not digest:
        raise ToolError("Could not fingerprint source netlist: %s" % source)
    return str(source), stat.st_mtime_ns, stat.st_size, digest


def load_plan_cache(job, options, *, source_stamp=None):
    """Load a persisted plan, returning ``None`` when it is absent or stale."""
    path = plan_cache_path(job, options)
    if not path or not path.is_file():
        return None
    try:
        with gzip.open(str(path), "rt", encoding="utf-8") as handle:
            data = json.load(handle)
    except (OSError, ValueError) as exc:
        warn("plan cache unreadable, rebuilding (%s): %s", path, exc)
        return None
    if data.get("cache_version") != PLAN_CACHE_VERSION:
        return None
    if data.get("options") != options:
        return None
    source, mtime, size, digest = source_stamp or _source_stamp(job)
    stamp = data.get("source") or {}
    if (stamp.get("path") != source or stamp.get("mtime_ns") != mtime
            or stamp.get("size") != size or stamp.get("sha256") != digest):
        return None
    try:
        plan = ReductionPlan.from_dict(data.get("plan") or {})
    except Exception:
        return None
    plan.cache_hit = True
    plan.cache_file = str(path)
    plan.created = data.get("created") or ""
    plan.elapsed_sec = data.get("elapsed_sec")
    return plan


def save_plan_cache(job, plan, options, *, source_stamp=None):
    """Persist a plan atomically; cache failures never break generation."""
    path = plan_cache_path(job, options)
    if not path:
        return None
    path.parent.mkdir(parents=True, exist_ok=True)
    source, mtime, size, digest = source_stamp or _source_stamp(job)
    payload = {
        "cache_version": PLAN_CACHE_VERSION,
        "pex88_version": __version__,
        "created": plan.created or now_iso(),
        "elapsed_sec": plan.elapsed_sec,
        "source": {"path": source, "mtime_ns": mtime, "size": size, "sha256": digest},
        "options": options,
        "reduced_bytes": reduced_dspf_size(plan),
        "plan": plan.as_dict(),
    }
    tmp = path.with_name(path.name + ".tmp.%d" % os.getpid())
    try:
        with gzip.open(str(tmp), "wt", encoding="utf-8", compresslevel=6) as handle:
            json.dump(payload, handle, ensure_ascii=False, separators=(",", ":"))
        os.replace(str(tmp), str(path))
    except Exception as exc:
        warn("plan cache write failed (%s): %s", path, exc)
        try:
            tmp.unlink()
        except OSError:
            pass
        return None
    return path


def source_dspf_size(job):
    """Size of the extracted DSPF that the plan reads, in bytes."""
    try:
        return parasitics.discover(job).stat().st_size
    except Exception:
        return 0


def _applied_path(job):
    task = Path(job.get("task_dir") or "")
    if not task.is_dir():
        return None
    return task / "reduction" / APPLIED_FILE


def _save_applied(job, data):
    path = _applied_path(job)
    if not path:
        return None
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_name(path.name + ".tmp.%d" % os.getpid())
    try:
        tmp.write_text(json.dumps(data, indent=2, ensure_ascii=False) + "\n",
                       encoding="utf-8")
        os.replace(str(tmp), str(path))
    except OSError as exc:
        warn("applied record write failed (%s): %s", path, exc)
        try:
            tmp.unlink()
        except OSError:
            pass
        return None
    return path


def load_applied(job):
    """Plans already turned into a view, keyed by the cache file name."""
    path = _applied_path(job)
    if not path or not path.is_file():
        return {}
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}
    return data if isinstance(data, dict) else {}


def mark_plan_applied(job, plan_file, view, view_path):
    """Remember that ``plan_file`` produced ``view``; failures only warn."""
    if not plan_file:
        return None
    with _APPLIED_LOCK:
        data = load_applied(job)
        data[plan_file] = {"view": view or "", "path": view_path or "",
                           "time": now_iso()}
        return _save_applied(job, data)


def _clear_applied(job, plan_file):
    with _APPLIED_LOCK:
        data = load_applied(job)
        if plan_file not in data:
            return
        data.pop(plan_file, None)
        if data:
            _save_applied(job, data)
        else:
            path = _applied_path(job)
            try:
                path.unlink()
            except OSError as exc:
                warn("applied record cleanup failed (%s): %s", path, exc)


def reduced_dspf_size(plan):
    """Exact byte size of the reduced DSPF that ``write_artifacts`` writes."""
    cached = getattr(plan, "_reduced_bytes", None)
    if cached is None:
        text = netlist.render_reduced_dspf(plan.source, plan.reductions,
                                           plan.ground_net)
        cached = len(text.encode("utf-8"))
        plan._reduced_bytes = cached
    return cached


def list_plan_caches(job):
    """Describe every cached plan of one job, newest first.

    The returned rows are what the View plans dialog and the View details
    schrc step display.  Plans written before v0.6.30 have no recorded
    creation time or duration; the file mtime is used for the former and the
    latter stays ``None`` (shown as "—").  Rows carry ``done`` once the plan
    has produced a view (recorded in ``reduction/applied.json``).
    """
    folder = Path(job.get("task_dir") or "") / "reduction"
    rows = []
    if not folder.is_dir():
        return rows
    applied = load_applied(job)
    for path in folder.glob("plan_*.json.gz"):
        try:
            with gzip.open(str(path), "rt", encoding="utf-8") as handle:
                data = json.load(handle)
            stat = path.stat()
        except (OSError, ValueError):
            continue
        if data.get("cache_version") != PLAN_CACHE_VERSION:
            continue
        plan = data.get("plan") or {}
        totals = plan.get("totals") or {}
        stamp = data.get("source") or {}
        entry = applied.get(path.name) or {}
        rows.append({
            "file": path.name,
            "path": str(path),
            "size": stat.st_size,
            "reduced_bytes": data.get("reduced_bytes"),
            "time": data.get("created") or time.strftime(
                "%Y-%m-%d %H:%M:%S", time.localtime(stat.st_mtime)),
            "elapsed_sec": data.get("elapsed_sec"),
            "state": "done" if entry else "ready",
            "applied_view": entry.get("view") or "",
            "applied_path": entry.get("path") or "",
            "applied_time": entry.get("time") or "",
            "options": data.get("options") or {},
            "nets_reduced": totals.get("nets_reduced"),
            "nets_in_dspf": totals.get("nets_in_dspf"),
            "nets_in_source": totals.get("nets_in_source"),
            "nets_processed": totals.get("nets_processed"),
            "source": stamp.get("path") or plan.get("source") or "",
            "source_bytes": stamp.get("size"),
            "plan_version": plan.get("plan_version") or 1,
            "pex88_version": (plan.get("pex88_version")
                              or data.get("pex88_version") or ""),
            "context": plan.get("context") or {},
            "skipped_count": len(plan.get("skipped") or []),
            "warnings_count": len(plan.get("warnings") or []),
            "timing": plan.get("timing") or {},
            "execution": plan.get("execution") or {},
            "coupling": plan.get("coupling") or {},
            "totals": totals,
        })
    rows.sort(key=lambda row: row.get("time") or "", reverse=True)
    return rows


def plan_details(job, name):
    """Metadata of one cached plan, without the per-net reduction records."""
    name = str(name or "")
    if (not name.startswith("plan_") or not name.endswith(PLAN_CACHE_SUFFIX)
            or "/" in name or "\\" in name or ".." in name):
        raise ToolError("invalid plan file name: %r" % name)
    folder = Path(job.get("task_dir") or "") / "reduction"
    path = folder / name
    if path.parent != folder or not path.is_file():
        raise ToolError("plan file not found: %s" % name)
    try:
        with gzip.open(str(path), "rt", encoding="utf-8") as handle:
            data = json.load(handle)
    except (OSError, ValueError) as exc:
        raise ToolError("plan file unreadable: %s" % exc)
    plan = data.get("plan") or {}
    return {
        "file": name,
        "cache_version": data.get("cache_version"),
        "pex88_version": plan.get("pex88_version")
                          or data.get("pex88_version") or "",
        "plan_version": plan.get("plan_version") or 1,
        "created": plan.get("created") or data.get("created") or "",
        "elapsed_sec": (plan.get("elapsed_sec")
                        if plan.get("elapsed_sec") is not None
                        else data.get("elapsed_sec")),
        "source": plan.get("source") or "",
        "source_info": plan.get("source_info") or data.get("source") or {},
        "design": plan.get("design") or "",
        "context": plan.get("context") or {},
        "ground_net": plan.get("ground_net") or "",
        "options": plan.get("options") or data.get("options") or {},
        "totals": plan.get("totals") or {},
        "timing": plan.get("timing") or {},
        "execution": plan.get("execution") or {},
        "coupling": plan.get("coupling") or {},
        "skipped": plan.get("skipped") or [],
        "warnings": plan.get("warnings") or [],
    }


def delete_plan_cache(job, name):
    """Remove one plan cache file; refuses anything outside the folder."""
    name = str(name or "")
    if (not name.startswith("plan_") or not name.endswith(PLAN_CACHE_SUFFIX)
            or "/" in name or "\\" in name or ".." in name):
        raise ToolError("invalid plan file name: %r" % name)
    folder = Path(job.get("task_dir") or "") / "reduction"
    path = folder / name
    if path.parent != folder or not path.is_file():
        raise ToolError("plan file not found: %s" % name)
    path.unlink()
    _clear_applied(job, name)
    with _PLAN_CACHE_LOCK:
        for key in list(_PLAN_CACHE):
            if key[0] == (job.get("id") or ""):
                _PLAN_CACHE.pop(key, None)
    return path


def _pair_couplings(external, reductions):
    """Aggregate reduced pairs and preserve all physical boundary capacitors."""
    pairs = {}
    for name, item in sorted(reductions.items()):
        for a, b, value, other in external.get(name, ()):
            if other not in reductions:
                item.boundary_caps.append((a, b, value, other))
            elif name < other:
                key = (name, other)
                pairs[key] = pairs.get(key, 0.0) + value
    return pairs


def _set_ground_total(net, target):
    """Redistribute synthesized ground capacitance without changing its sum."""
    net.c_ground = target
    total = math.fsum(net.c_nodes.values())
    if total > 0 and target > 0:
        factor = target / total
        net.c_nodes = {node: value * factor for node, value in net.c_nodes.items()}
    else:
        net.c_nodes = {net.star: target} if target > 0 else {}


def _select_couplings(pairs, reductions, kcc):
    """Keep top-K aggressors per victim, then apply the shared capacitors."""
    by_victim = {}
    for (a, b), c in pairs.items():
        by_victim.setdefault(a, []).append((c, b))
        by_victim.setdefault(b, []).append((c, a))

    selected = set()
    coverage = {}
    for victim, items in by_victim.items():
        net = reductions.get(victim)
        if not net:
            continue
        items.sort(key=lambda item: -item[0] / max(net.total_c, 1e-30)
                   * max(net.r_path, 1e-30))
        chosen = items[:max(0, int(kcc))]
        selected.update((victim, other) for _, other in chosen)

    # Apply each pair once, subtracting the shared coupling from both nets.
    applied = []
    for (a, b), value in pairs.items():
        if (a, b) not in selected and (b, a) not in selected:
            continue
        if value <= 0:
            continue
        ra, rb = reductions[a], reductions[b]
        ra.couplings.append((b, value))
        rb.couplings.append((a, value))
        applied.append((a, b, value))
    for net in reductions.values():
        retained = math.fsum(c for _, c in net.couplings) + math.fsum(
            c for _, _, c, _ in net.boundary_caps)
        target = net.total_c - retained
        if target < 0 and not graph.cap_close(retained, net.total_c):
            raise ToolError("Capacitance budget mismatch on %s: retained CC %.9g F exceeds source %.9g F" % (
                net.name, retained, net.total_c))
        _set_ground_total(net, max(0.0, target))
    netlist.validate_cap_budget(reductions)
    # The final union can include pairs chosen by the opposite endpoint.
    for name, items in by_victim.items():
        coverage[name] = (math.fsum(c for _, c in reductions[name].couplings)
                          / math.fsum(c for c, _ in items))
    return applied, coverage


def _make_stars_unique(reductions):
    """Avoid two sanitized net names mapping to the same star node."""
    owner = {}
    for name in sorted(reductions):
        net = reductions[name]
        if net.topology not in ("star", "single", "tree", "kstar", "ideal"):
            continue
        old = net.star
        if old not in owner:
            owner[old] = name
            continue
        if owner[old] == name:
            continue
        serial = 2
        new = "%s_%d" % (old, serial)
        while new in owner:
            serial += 1
            new = "%s_%d" % (old, serial)
        if old in net.c_nodes:
            net.c_nodes[new] = net.c_nodes.pop(old)
        net.r_edges = [(new if a == old else a, new if b == old else b, r)
                       for a, b, r in net.r_edges]
        net.star = new
        owner[new] = name


def _finish_item(name, net, item, reductions, skipped, max_r_error):
    """Attach source metrics and apply the single-hub star error gate."""
    item.source_nodes = len(set(net.node_names()))
    item.source_r = len(net.resistors)
    item.source_c = len(net.capacitors)
    item.source_c_total = item.total_c
    try:
        item.source_r_path = parasitics_metrics.path_upper_bound(net)
    except Exception:
        item.source_r_path = 0.0
    item.source_rc = item.source_r_path * item.source_c_total
    # Star, tree and k-star are approximations with a measured R error; the
    # precision preset gates all three.  TICER is an exact Schur elimination
    # (r_error_kind "claimed") and ideal ground is a deliberate model, so
    # neither is dropped here.
    if (item.topology in ("star", "tree", "kstar")
            and item.r_error > max_r_error):
        skipped.append({
            "net": name,
            "reason": "%s R error %.1f%% > %.1f%%" % (
                item.topology, item.r_error * 100.0, max_r_error * 100.0),
        })
        return False
    reductions[name] = item
    return True


def _file_sha256(path, limit=256 * 1024 * 1024):
    """Content hash of the source DSPF; skipped above ``limit`` bytes."""
    try:
        if limit is not None and Path(path).stat().st_size > limit:
            return ""
        digest = hashlib.sha256()
        with open(path, "rb") as handle:
            for chunk in iter(lambda: handle.read(1024 * 1024), b""):
                digest.update(chunk)
        return digest.hexdigest()
    except OSError:
        return ""


def build_plan(job, kcc=20, max_nodes=600, nets=None, max_r_error=None,
               progress=None, algorithm="auto", ground_mode="rc",
               processes=0, process_cap=None, precision=PRECISION_DEFAULT):
    precision, max_r_error, negative_policy, ticer_degree = resolve_precision(
        precision, max_r_error)
    started = time.perf_counter()
    path = parasitics.discover(job)
    parsed = dspf.parse(path)
    parse_sec = time.perf_counter() - started
    ground = parsed.meta.ground_net or "VSS"
    technology = (job.get("spec") or {}).get("technology", "")
    node_net, cap_totals, external = graph.cap_inventory(parsed, ground, technology)
    wanted = set(nets or [])
    items = [(name, net) for name, net in parsed.nets.items()
             if not wanted or name in wanted]
    total = len(items)
    if progress:
        progress(0, total, "preparing")
    reductions = {}
    skipped = []
    warnings = list(parsed.warnings)
    if precision != PRECISION_DEFAULT:
        warnings.append("precision=%s: %s" %
                        (precision, PRECISION_PRESETS[precision]["summary"]))

    from . import parallel as parallel_reduction
    reduce_started = time.perf_counter()
    workers = parallel_reduction.resolve_processes(processes, total, process_cap)
    if wanted:
        workers = 1
    parallel_tried = workers > 1
    payload = None
    if workers > 1:
        try:
            payload = parallel_reduction.build_parallel(
                path, ground,
                {"kcc": kcc, "max_nodes": max_nodes,
                 "max_r_error": max_r_error, "algorithm": algorithm,
                 "ground_mode": ground_mode, "technology": technology,
                 "negative_policy": negative_policy,
                 "ticer_degree": ticer_degree},
                workers, progress=progress)
        except Exception as exc:
            warnings.append("parallel plan failed (%s); ran serially" % exc)
            workers = 1

    if payload is not None:
        skipped = payload.get("skipped") or []
        warnings = payload.get("warnings") or warnings
        finished = {}
        for name, item in (payload.get("reductions") or {}).items():
            _finish_item(name, parsed.nets[name], item, finished, skipped,
                         max_r_error)
        reductions = finished
    else:
        for index, (name, net) in enumerate(items, 1):
            if progress:
                progress(index - 1, total, name)

            def tick(removed, initial, net_name=name, idx=index):
                if progress:
                    progress(idx - 1, total,
                             "%s: %d/%d nodes" % (net_name, removed, initial))
            try:
                try:
                    item = core.reduce_graph(
                        graph.build(net, ground_net=ground, node_net=node_net,
                                    source_total=cap_totals[name],
                                    external_caps=graph.graph_couplings(external[name])),
                        kcc=kcc, max_nodes=max_nodes, max_r_error=max_r_error,
                        tick=tick, algorithm=algorithm, ground_mode=ground_mode,
                        is_ground=(name == ground),
                        negative_policy=negative_policy,
                        ticer_degree=ticer_degree)
                except core.UnsafeNet as exc:
                    skipped.append({"net": name, "reason": str(exc)})
                    continue
                except core.TooLarge as exc:
                    skipped.append({"net": name, "reason": str(exc)})
                    continue
                except Exception as exc:  # keep one bad net from killing the plan
                    skipped.append({"net": name,
                                    "reason": "reduction failed: %s" % exc})
                    continue
                if item is None:
                    skipped.append({"net": name,
                                    "reason": "no terminals or no C"})
                    continue
                _finish_item(name, net, item, reductions, skipped, max_r_error)
            finally:
                if progress:
                    progress(index, total, name)

    reduce_sec = time.perf_counter() - reduce_started
    coupling_started = time.perf_counter()
    if progress:
        progress(total, total, "selecting couplings")
    pairs = _pair_couplings(external, reductions)
    applied, coverage = _select_couplings(pairs, reductions, kcc)
    _make_stars_unique(reductions)
    for name, value in coverage.items():
        reductions[name].warnings.append(
            "coupling coverage %.1f%%" % (value * 100.0))
    if skipped:
        warnings.append("%d net(s) skipped" % len(skipped))
    coupling_sec = time.perf_counter() - coupling_started
    coverage_values = sorted(float(v) for v in coverage.values())
    if coverage_values:
        mid = len(coverage_values) // 2
        median = (coverage_values[mid] if len(coverage_values) % 2
                  else (coverage_values[mid - 1] + coverage_values[mid]) / 2.0)
        coverage_stats = {"min": coverage_values[0], "median": median,
                          "max": coverage_values[-1],
                          "nets": len(coverage_values)}
    else:
        coverage_stats = {"min": 0.0, "median": 0.0, "max": 0.0, "nets": 0}
    try:
        stat = path.stat()
        source_info = {"path": str(path), "mtime_ns": stat.st_mtime_ns,
                       "size": stat.st_size, "sha256": _file_sha256(path)}
    except OSError:
        source_info = {"path": str(path), "mtime_ns": 0, "size": 0,
                       "sha256": ""}
    spec = job.get("spec") or {}
    context = {"technology": spec.get("technology") or "",
               "corner": spec.get("corner") or "",
               "temp": spec.get("temp"),
               "format": spec.get("format") or "",
               "level": spec.get("level") or "",
               "cell": spec.get("cell") or parsed.meta.design or path.stem,
               "task_dir": str(job.get("task_dir") or "")}
    plan = ReductionPlan(
        job_id=job.get("id") or "", source=str(path),
        design=parsed.meta.design or path.stem, ground_net=ground,
        kcc=kcc, max_nodes=max_nodes, max_r_error=max_r_error,
        reductions=reductions, algorithm=algorithm, ground_mode=ground_mode,
        precision=precision, negative_policy=negative_policy,
        ticer_degree=ticer_degree,
        skipped=skipped, warnings=warnings,
        context=context, source_info=source_info,
        nets_requested=sorted(wanted), nets_in_source=len(parsed.nets),
        nets_processed=total,
        timing={"parse_sec": round(parse_sec, 3),
                "reduce_sec": round(reduce_sec, 3),
                "coupling_sec": round(coupling_sec, 3),
                "total_sec": round(time.perf_counter() - started, 3)},
        execution={"workers": workers, "parallel": payload is not None,
                   "parallel_fallback": parallel_tried and payload is None},
        coupling={"applied_kcc": kcc, "coverage": coverage_stats,
                  "pairs_applied": len(applied),
                  "boundary_capacitors": sum(len(n.boundary_caps) for n in reductions.values()),
                  "budget_status": "closed",
                  "source_basis": "element sum; full physical CC per endpoint net"})
    plan.applied_couplings = applied
    return plan


_PLAN_CACHE = {}
_PLAN_CACHE_MAX = 2
_PLAN_CACHE_LOCK = threading.Lock()


def build_plan_cached(job, kcc=20, max_nodes=600, nets=None, max_r_error=None,
                      progress=None, algorithm="auto", ground_mode="rc",
                      processes=0, process_cap=None, require_persisted=False,
                      precision=PRECISION_DEFAULT):
    """Share a cache build between automatic and manual plan requests."""
    precision, gate, negative_policy, ticer_degree = resolve_precision(
        precision, max_r_error)
    max_r_error = gate
    options = _options_dict(kcc, max_nodes, nets, max_r_error,
                            algorithm=algorithm, ground_mode=ground_mode,
                            precision=precision,
                            negative_policy=negative_policy,
                            ticer_degree=ticer_degree)
    path = plan_cache_path(job, options)
    if require_persisted and path is None:
        raise ToolError("The job has no directory for its plan cache")

    def get_or_build():
        stamp = _source_stamp(job)
        key = (job.get("id") or "", stamp, _cache_name(options))
        with _PLAN_CACHE_LOCK:
            plan = _PLAN_CACHE.get(key)
        # Automatic plans need a disk cache before job.json can say ready.
        persisted = False
        current = "cached"
        if plan is None or require_persisted:
            disk_plan = load_plan_cache(job, options, source_stamp=stamp)
            if disk_plan is not None:
                plan, persisted, current = disk_plan, True, "cached (disk)"
        if plan is not None:
            plan.cache_hit = True
            if progress:
                total = len(plan.reductions) + len(plan.skipped)
                progress(total, total, current)
        else:
            started = time.time()
            plan = build_plan(job, kcc=kcc, max_nodes=max_nodes, nets=nets,
                              max_r_error=max_r_error, progress=progress,
                              algorithm=algorithm, ground_mode=ground_mode,
                              processes=processes, process_cap=process_cap,
                              precision=precision)
            if _source_stamp(job) != stamp:
                raise ToolError("Source netlist changed while building the plan; retry")
            plan.elapsed_sec = round(time.time() - started, 3)
            plan.created = now_iso()
            plan.cache_hit = False
        if not persisted and (require_persisted or not plan.cache_hit):
            persisted = save_plan_cache(job, plan, options, source_stamp=stamp) is not None
        if require_persisted and not persisted:
            raise ToolError("Could not save the automatic plan cache")
        with _PLAN_CACHE_LOCK:
            _PLAN_CACHE[key] = plan
            while len(_PLAN_CACHE) > _PLAN_CACHE_MAX:
                _PLAN_CACHE.pop(next(iter(_PLAN_CACHE)))
        return plan

    if path is None:
        return get_or_build()
    path.parent.mkdir(parents=True, exist_ok=True)
    lock_path = path.with_name(path.name + ".lock")
    while True:
        lease = try_file_lock(lock_path)
        if lease is not None:
            with lease:
                return get_or_build()
        time.sleep(0.1)


def clear_plan_cache():
    with _PLAN_CACHE_LOCK:
        _PLAN_CACHE.clear()


def write_artifacts(plan, out_dir):
    text = netlist.render_reduced_dspf(plan.source, plan.reductions, plan.ground_net)
    plan._reduced_bytes = len(text.encode("utf-8"))
    out = Path(out_dir)
    out.mkdir(parents=True, exist_ok=True)
    (out / "reduction.json").write_text(
        json.dumps(plan.as_dict(), indent=2, ensure_ascii=False) + "\n",
        encoding="utf-8")
    with (out / "reduced.dspf").open("w", encoding="utf-8",
                                     newline="\n") as handle:
        handle.write(text)

    with (out / "reduction.csv").open("w", newline="", encoding="utf-8") as handle:
        writer = csv.writer(handle)
        writer.writerow(["net", "terminals", "branches", "c_ground_fF",
                         "total_c_fF", "r_path_ohm", "r_error_pct",
                         "r_error_kind", "cc_pairs", "warnings"])
        for net in sorted(plan.reductions.values(), key=lambda x: x.name):
            kind = getattr(net, "r_error_kind", "measured") or "measured"
            writer.writerow([
                net.name, len(net.terminals), len(net.branch_r),
                "%.6g" % (net.c_ground * 1e15), "%.6g" % (net.total_c * 1e15),
                "%.6g" % net.r_path,
                ("%.3f" % (net.r_error * 100.0)
                 if kind == "measured" else "n/a"),
                kind, len(net.couplings), " | ".join(net.warnings),
            ])

    with (out / "mapping.csv").open("w", newline="", encoding="utf-8") as handle:
        writer = csv.writer(handle)
        writer.writerow(["net", "node", "instance", "pin", "x", "y", "source"])
        for net in sorted(plan.reductions.values(), key=lambda x: x.name):
            if net.pins:
                for pin in net.pins:
                    writer.writerow([net.name, pin.node, pin.instance, pin.pin,
                                     "" if pin.x is None else "%.4f" % pin.x,
                                     "" if pin.y is None else "%.4f" % pin.y,
                                     "dspf"])
            else:
                for pin in net.terminals:
                    writer.writerow([net.name, pin, "", "", "", "", "dspf"])
    return out
