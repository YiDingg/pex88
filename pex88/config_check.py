"""Configuration diagnostics shared by CLI and tests."""

from __future__ import annotations

import shutil
from pathlib import Path

from . import profile


def _version_tuple(text):
    parts = []
    for item in str(text or "").split("."):
        try:
            parts.append(int(item))
        except ValueError:
            break
    return tuple(parts)


def _tool_for(name):
    """Map a required command to the host tools key."""
    return {"StarXtract": "starrc", "starrc": "starrc"}.get(name, name)


def check(cfg, host_name=None, deep=False, tech_ids=None):
    """Return a report with one row per technology and a flat error list."""
    host, host_sources = profile.select_host(cfg, host_name)
    errors = []
    warnings = []
    rows = []
    enabled_ids = host.get("enabled_technologies") or []
    ids = tech_ids or enabled_ids or [item["id"]
                                      for item in profile.builtin_technologies()]
    enabled = set(host.get("enabled_technologies") or [])
    for tech_id in ids:
        tech, problems = profile.check_resolved(cfg, tech_id, host_name)
        row = {"id": tech_id, "ok": tech is not None and not problems,
               "sources": [], "digest": "", "backend": "", "host": host.get("id", "")}
        if tech is None:
            errors.append("%s: unknown technology" % tech_id)
            rows.append(row)
            continue
        row.update(backend=tech.get("backend", ""),
                   digest=tech.get("_digest", ""),
                   sources=tech.get("_sources") or [],
                   enabled=tech.get("enabled", True),
                   in_host=tech_id in enabled if enabled else True)
        for problem in problems:
            errors.append("%s: %s" % (tech_id, problem))
        if enabled and tech_id not in enabled:
            warnings.append("%s: not enabled on host %s"
                            % (tech_id, host.get("id")))
        if deep:
            settings = tech.get("settings") or {}
            requires = tech.get("requires") or {}
            for value in requires.get("files") or []:
                if not Path(str(value)).exists():
                    errors.append("%s: required file missing: %s"
                                  % (tech_id, value))
            for name in requires.get("commands") or []:
                key = _tool_for(name)
                command = profile.tool_command(cfg, key, host)
                if not (Path(command).is_file() or shutil.which(command)):
                    errors.append("%s: command not found: %s (host %s)"
                                  % (tech_id, command, host.get("id")))
                    continue
                entry = (host.get("tools") or {}).get(key) or {}
                wanted = entry.get("version_min")
                if wanted:
                    found, _text = profile.tool_version(
                        command, entry.get("version_args"))
                    if not found:
                        warnings.append("%s: cannot read version of %s"
                                        % (tech_id, command))
                    elif _version_tuple(found) < _version_tuple(wanted):
                        errors.append(
                            "%s: %s is %s, need >= %s"
                            % (tech_id, command, found, wanted))
        rows.append(row)
    return {"host": host.get("id", ""), "host_sources": host_sources,
            "deep": bool(deep), "technologies": rows,
            "errors": errors, "warnings": warnings,
            "ok": not errors}


def format_report(report):
    """Human-readable report used by ``pex88 config check``."""
    lines = ["host: %s" % report.get("host", "")]
    for path in report.get("host_sources") or []:
        lines.append("  source: %s" % path)
    for row in report.get("technologies") or []:
        flag = "ok" if row.get("ok") else "FAIL"
        extra = ""
        if "in_host" in row and not row["in_host"]:
            extra = " (not enabled on this host)"
        lines.append("%-6s %-8s %-8s %s%s"
                     % (row.get("id", ""), row.get("backend", ""),
                        row.get("host", ""), flag, extra))
        for path in row.get("sources") or []:
            lines.append("  source: %s" % path)
        if row.get("digest"):
            lines.append("  digest: %s" % row["digest"][:16])
    for item in report.get("warnings") or []:
        lines.append("warning: %s" % item)
    for item in report.get("errors") or []:
        lines.append("error: %s" % item)
    lines.append("result: %s" % ("OK" if report.get("ok") else "FAILED"))
    return "\n".join(lines)
