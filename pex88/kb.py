"""Shared problem library: match failures, report summaries, triage the inbox.

Design:
  - Full logs stay in each user's task_dir.
  - On failure the worker writes a small summary (about 8 KB) to the shared
    inbox; the summary has signals and log paths, never netlist content.
  - causes.json lives in the shared KB directory and is versioned with the
    tool; new causes are merged after review, never written automatically.
"""

import getpass
import hashlib
import os
import platform
import re
import time
from pathlib import Path

from . import __version__, paths
from .config import TOOL_ROOT, user_home
from .util import atomic_write_json, now_iso, now_stamp, read_json, read_text, tail_lines


def _user():
    return getpass.getuser()


def kb_root(cfg=None):
    """Shared KB directory; falls back to the copy shipped with the tool."""
    cfg = cfg or {}
    candidates = [
        os.environ.get("PEX88_KB"),
        cfg.get("kb_dir"),
        str(TOOL_ROOT.parent / "pex88_kb"),
        str(TOOL_ROOT / "kb"),
    ]
    for value in candidates:
        if value:
            path = Path(value).expanduser()
            if path.is_dir():
                return path
    return TOOL_ROOT / "kb"


def inbox_dir(cfg=None):
    cfg = cfg or {}
    if cfg.get("kb_inbox"):
        return Path(cfg["kb_inbox"]).expanduser()
    shared = kb_root(cfg) / "inbox"
    if shared.is_dir():
        return shared
    # Development fallback: keep the inbox inside the user's own state dir.
    return user_home() / "kb_inbox"


def load_kb(cfg=None):
    """Return (kb_dict, path). Prefer the shared causes.json over the bundled one."""
    root = kb_root(cfg)
    for path in (root / "causes.json", TOOL_ROOT / "kb" / "causes.json"):
        data = read_json(path, None)
        if isinstance(data, dict) and isinstance(data.get("causes"), list):
            return data, path
    return {"version": 0, "causes": []}, root / "causes.json"


def _search(pattern, text):
    try:
        return re.search(pattern, text, re.IGNORECASE | re.MULTILINE)
    except re.error:
        return None


def _collect_text(job):
    task = Path(job.get("task_dir") or "")
    cell = job.get("cell") or (job.get("spec") or {}).get("cell") or ""
    parts = [job.get("error") or "", job.get("log_tail") or ""]
    if task.is_dir():
        parts.append(tail_lines(task / "logs" / "run.log", 200, 30000))
        parts.append(read_text(task / "lvs.summary")[-12000:])
        parts.append(read_text(paths.lvs_report(task, cell))[-12000:])
        if cell:
            parts.append(read_text(task / ("%s.star_sum" % cell))[-12000:])
    return "\n".join(part for part in parts if part)


def _match(text, stage, causes):
    """Return (score, cause, matched_patterns) for the best matching cause."""
    best = None
    for cause in causes:
        stages = cause.get("stage") or []
        if stages and stage not in stages:
            continue
        if any(_search(p, text) for p in cause.get("none") or []):
            continue
        if not all(_search(p, text) for p in cause.get("all") or []):
            continue
        any_patterns = cause.get("any") or []
        if not any_patterns and not cause.get("all"):
            continue
        hits = [p for p in any_patterns if _search(p, text)]
        if any_patterns and not hits:
            continue
        score = len(hits)
        if best is None or score > best[0]:
            best = (score, cause, hits)
    return best


def _signals(text, patterns, limit=5):
    out = []
    for pattern in patterns:
        match = _search(pattern, text)
        if not match:
            continue
        start = text.rfind("\n", 0, match.start()) + 1
        end = text.find("\n", match.end())
        if end < 0:
            end = len(text)
        line = text[start:end].strip()
        if line and line not in out:
            out.append(line[:300])
        if len(out) >= limit:
            break
    return out


def _normalize(line):
    line = re.sub(r"0x[0-9a-fA-F]+", "0xX", line)
    line = re.sub(r"\b\d+(?:\.\d+)?\b", "N", line)
    line = re.sub(r"(?:/[\w.\-]+){2,}", "<path>", line)
    return line.strip()[:200]


def _excerpt(text, patterns, limit=4000):
    lines = text.splitlines()
    picked = []
    for pattern in patterns[:3]:
        for i, line in enumerate(lines):
            if _search(pattern, line):
                picked.extend(lines[max(0, i - 3):i + 8])
                break
    if not picked:
        picked = lines[-60:]
    return "\n".join(picked)[-limit:]


def diagnose(job, cfg=None):
    """Match one failed job against causes.json and return a diagnosis dict."""
    kb, kb_path = load_kb(cfg)
    text = _collect_text(job)
    stage = job.get("stage") or ""
    best = _match(text, stage, kb.get("causes") or [])
    if best:
        _, cause, hits = best
        cause_id = cause["id"]
        title = cause.get("title") or cause_id
        cause_text = cause.get("cause") or ""
        fix = cause.get("fix") or []
        confidence = 0.9
        patterns = hits or cause.get("all") or []
        signals = _signals(text, patterns)
    else:
        cause_id = "unknown"
        title = "Job failed in stage %s with no matching known cause" % (stage or "unknown")
        cause_text = ""
        fix = [
            "Check the last 100 lines of logs/run.log and lvs.summary.",
            "Make sure no concurrent job shares the same task directory.",
            "Run pex88 triage for similar failures, then add a cause to causes.json.",
        ]
        confidence = 0.2
        patterns = []
        signals = [line for line in (job.get("error") or "").splitlines() if line.strip()][:3]

    base = "|".join(_normalize(s) for s in signals[:3]) or (job.get("error") or "-")
    signature = "%s:%s" % (cause_id, hashlib.sha1(base.encode("utf-8")).hexdigest()[:12])
    return {
        "cause_id": cause_id,
        "cause_title": title,
        "cause": cause_text,
        "fix": fix,
        "confidence": confidence,
        "signals": signals,
        "signature": signature,
        "excerpt": _excerpt(text, patterns or [re.escape(s) for s in signals[:1]]),
        "stage": stage,
        "kb_version": kb.get("version", 0),
        "kb_path": str(kb_path),
        "time": now_iso(),
    }


def _log_paths(job):
    task = Path(job.get("task_dir") or "")
    cell = job.get("cell") or (job.get("spec") or {}).get("cell") or ""
    out = {"task_dir": str(task), "run": str(task / "logs" / "run.log")}
    for key, path in (
        ("lvs_summary", task / "lvs.summary"),
        ("lvs_report", paths.lvs_report(task, cell)),
        ("star_sum", task / ("%s.star_sum" % cell)),
    ):
        if path.is_file():
            out[key] = str(path)
    return out


def report(job, diagnosis, cfg=None):
    """Write the lightweight failure summary to the shared inbox."""
    cfg = cfg or {}
    if not cfg.get("kb_report", True):
        return None
    inbox = inbox_dir(cfg)
    user = _user()
    try:
        inbox.mkdir(parents=True, exist_ok=True)
        today = now_stamp()[:8]
        if len(list(inbox.glob("%s_%s_*.json" % (today, user)))) >= 100:
            return None  # per-user daily cap
        spec = job.get("spec") or {}
        data = {
            "schema": 1,
            "time": now_iso(),
            "user": user,
            "host": platform.node(),
            "job_id": job.get("id"),
            "cell": job.get("cell") or spec.get("cell"),
            "lib": spec.get("lib"),
            "view": spec.get("view"),
            "corner": spec.get("corner"),
            "temp": spec.get("temp"),
            "stage": job.get("stage"),
            "error": (job.get("error") or "")[:1000],
            "cause_id": diagnosis.get("cause_id"),
            "cause_title": diagnosis.get("cause_title"),
            "confidence": diagnosis.get("confidence"),
            "signature": diagnosis.get("signature"),
            "signals": diagnosis.get("signals"),
            "log_paths": _log_paths(job),
            "tool_version": __version__,
            "kb_version": diagnosis.get("kb_version"),
        }
        name = "%s_%s_%s.json" % (now_stamp(), user, job.get("id"))
        atomic_write_json(inbox / name, data)
        return str(inbox / name)
    except Exception:
        return None


def _triage_md(report_data):
    lines = [
        "# PEX88 failure triage",
        "",
        "- generated: %s" % report_data["generated"],
        "- window: last %d days" % report_data["since_days"],
        "- summaries: %d" % report_data["total"],
        "",
        "| count | cause | users | signature |",
        "|---:|---|---|---|",
    ]
    for group in report_data["groups"]:
        lines.append("| %d | %s | %s | `%s` |" % (
            group["count"], group.get("cause_id") or "unknown",
            ", ".join(group.get("users") or []), group["signature"]))
    lines.append("")
    for group in report_data["groups"]:
        lines.append("## %s (%d)" % (group.get("cause_id") or "unknown", group["count"]))
        lines.append("")
        lines.append("- signature: `%s`" % group["signature"])
        lines.append("- users: %s" % (", ".join(group.get("users") or []) or "-"))
        lines.append("- jobs: %s" % (", ".join(group.get("samples") or []) or "-"))
        if group.get("signals"):
            lines.append("- signals:")
            for signal in group["signals"][:5]:
                lines.append("  - `%s`" % signal)
        lines.append("")
    return "\n".join(lines)


def triage(cfg=None, since_days=30, outdir=None):
    """Group inbox summaries, write a JSON and a Markdown report.

    Default target is <kb>/pending; users who cannot write there fall back to
    ~/.pex88/state so everyone can run triage without root.
    """
    inbox = inbox_dir(cfg)
    cutoff = time.time() - max(1, int(since_days)) * 86400
    rows = []
    if inbox.is_dir():
        for path in sorted(inbox.glob("*.json")):
            try:
                if path.stat().st_mtime < cutoff:
                    continue
                data = read_json(path, None)
                if isinstance(data, dict):
                    rows.append(data)
            except OSError:
                continue

    groups = {}
    for data in rows:
        key = data.get("signature") or ("unknown:%s" % data.get("job_id"))
        group = groups.get(key)
        if group is None:
            group = {
                "signature": key,
                "cause_id": data.get("cause_id"),
                "cause_title": data.get("cause_title"),
                "count": 0,
                "users": [],
                "samples": [],
                "signals": data.get("signals") or [],
                "first": data.get("time"),
                "last": data.get("time"),
            }
            groups[key] = group
        group["count"] += 1
        user = data.get("user")
        if user and user not in group["users"]:
            group["users"].append(user)
        if len(group["samples"]) < 5:
            group["samples"].append(data.get("job_id"))
        if data.get("time"):
            group["first"] = min(group["first"] or data["time"], data["time"])
            group["last"] = max(group["last"] or data["time"], data["time"])

    ordered = sorted(groups.values(), key=lambda g: (-g["count"], g["signature"]))
    result = {
        "generated": now_iso(),
        "since_days": since_days,
        "total": len(rows),
        "groups": ordered,
    }

    if outdir:
        target = Path(outdir).expanduser()
    else:
        target = kb_root(cfg) / "pending"
        if not os.access(target, os.W_OK):
            target = user_home() / "state"
    target.mkdir(parents=True, exist_ok=True)
    stamp = now_stamp()
    json_path = target / ("triage-%s.json" % stamp)
    md_path = target / ("triage-%s.md" % stamp)
    atomic_write_json(json_path, result)
    md_path.write_text(_triage_md(result), encoding="utf-8")
    result["report_json"] = str(json_path)
    result["report_md"] = str(md_path)
    return result


def describe(cfg, cause_id):
    kb, _ = load_kb(cfg)
    for cause in kb.get("causes") or []:
        if cause.get("id") == cause_id:
            return cause
    return None


def list_causes(cfg=None):
    kb, path = load_kb(cfg)
    return kb.get("causes") or [], path, kb.get("version", 0)
