"""pex88 command-line interface."""

import argparse
import errno
import json
import os
import socket
import subprocess
import sys
import time
import urllib.error
import urllib.request
from pathlib import Path

from . import __version__, kb, preflight, profile, temperature
from .cdl import detect_power_info, detect_power_nets, parse_subckt
from .config import (LVS_VC_MODES, TOOL_ROOT, default_out_root, ensure_token,
                     installed_version, load_config, lvs_settings, menu_root,
                     read_token, save_lvs_settings, token_path, user_home,
                     user_name)
from .export import export_lib, new_task_dir
from .jobs import JobManager
from .parasitics import service as parasitics
from . import reduction
from .reduction import core as reduction_core
from .reduction import schematic as reduction_schematic
from .template import write_postsim
from .util import ToolError, atomic_write_json, now_stamp, read_json


def _print(data, as_json):
    if as_json:
        print(json.dumps(data, ensure_ascii=False, indent=2))
    else:
        print(json.dumps(data, ensure_ascii=False, indent=2))


def _job_warnings(job):
    """Warnings stored on the job itself or in its parsed outputs."""
    warns = list(job.get("warnings") or [])
    for item in (job.get("outputs") or {}).get("warnings") or []:
        if item not in warns:
            warns.append(item)
    return warns


def _emit_warnings(warnings):
    for line in warnings or []:
        print("WARNING: " + line, file=sys.stderr)


def _emit_error(job):
    err = (job or {}).get("error")
    if err:
        print("ERROR: " + str(err).strip().splitlines()[0], file=sys.stderr)


def _job_summary(job):
    return {
        "id": job.get("id"),
        "status": job.get("status"),
        "stage": job.get("stage"),
        "progress": job.get("progress"),
        "cell": job.get("cell") or (job.get("spec") or {}).get("cell"),
        "task_dir": job.get("task_dir"),
        "error": job.get("error"),
        "created": job.get("created"),
        "finished": job.get("finished"),
        "auto_plan_state": job.get("auto_plan_state"),
        "auto_plan_done": job.get("auto_plan_done"),
        "auto_plan_total": job.get("auto_plan_total"),
        "auto_plan_error": job.get("auto_plan_error"),
        "warnings": _job_warnings(job),
        "xcell_hits": job.get("xcell_hits") or (job.get("outputs") or {}).get("xcell_hits"),
        "extraction_mode": (job.get("outputs") or {}).get("extraction_mode"),
    }


def _run_auto_plan(mgr, job_id, cfg):
    """Build the default RC plan in this process (used by ``run --wait``)."""
    from . import auto_plan

    auto_plan.run(mgr, job_id, wait=True, max_attempts=1,
                  process_cap=cfg.get("plan_processes"))


def _submit_to_service(spec, cfg):
    """Hand a job to this user's running web service so it outlives the CLI."""
    port = int(cfg.get("web_port") or 8765)
    token = read_token(cfg) or ensure_token(cfg)
    url = "http://127.0.0.1:%d/api/run" % port
    request = urllib.request.Request(
        url, data=json.dumps(spec).encode("utf-8"),
        headers={"Content-Type": "application/json", "X-PEX88-Token": token})
    with urllib.request.urlopen(request, timeout=10) as response:
        return json.loads(response.read().decode("utf-8"))


def _preflight_warnings(spec, cfg, tech):
    """Warnings the CLI can raise before a job is queued (CDL already known)."""
    warns = []
    cdl = spec.get("cdl")
    if not cdl or not Path(cdl).is_file():
        return warns
    if spec.get("level") != "gate" and tech["id"] in ("t28", "t12"):
        from .backends.calibre import xcell_hits_for
        hits = xcell_hits_for(tech, cdl)
        if hits:
            summary = ", ".join("%s x%d" % (k, v) for k, v in sorted(hits.items()))
            if spec.get("xcell_ack") != "continue":
                raise SystemExit(
                    "transistor-level extraction keeps xcell-listed devices as compact "
                    "models while their layout is extracted again (%s); use --level gate "
                    "or --force to accept the bias" % summary)
            warns.append("transistor-level extraction keeps xcell-listed devices as "
                         "compact models while their layout is extracted again: " + summary)
    if not (spec.get("power_nets") or "").strip():
        sub = parse_subckt(Path(cdl), spec.get("cell") or "")
        if sub and not detect_power_info(sub["pins"], cfg)["nets"]:
            warns.append("no power/ground nets detected; POWER_NETS is empty and "
                         "the prepare stage may fail")
    return warns


def cmd_run(args, cfg):
    from .technologies import technology

    tech = technology(cfg, args.technology or "gf45")
    if not tech:
        raise SystemExit("Unknown technology: %s" % args.technology)
    profile.require_allowed(cfg, tech["id"])
    fmt = args.format or tech["default_format"]
    level = args.level or tech["default_level"]
    corner = args.corner or tech["default_corner"]
    try:
        threads = temperature.resolve_threads(args.threads, cfg["default_threads"])
        temp = temperature.resolve_temperature(args.temp, cfg["default_temp"])
    except temperature.ParameterError as exc:
        raise SystemExit(str(exc))
    if fmt not in [item["id"] for item in tech["formats"]]:
        raise SystemExit("%s does not support format %s" % (tech["label"], fmt))
    if level not in [item["id"] for item in tech["levels"]]:
        raise SystemExit("%s does not support level %s" % (tech["label"], level))
    if corner not in (tech.get("corners") or [corner]):
        raise SystemExit("%s does not support corner %s (allowed: %s)" % (
            tech["label"], corner, ", ".join(tech.get("corners") or [])))
    spec = {
        "technology": tech["id"],
        "format": fmt,
        "level": level,
        "mode": "lib" if args.lib else "file",
        "cell": args.cell,
        "gds": args.gds,
        "cdl": args.cdl,
        "lib": args.lib,
        "view": args.view,
        "cdl_view": args.cdl_view,
        "cdslib": args.cdslib or cfg.get("cdslib") or "",
        "out_root": args.out_root or tech["out_root"],
        "task_dir": args.task_dir,
        "power_nets": args.power_nets,
        "lvs_filter": args.lvs_filter,
        "xcell": getattr(args, "xcell", None),
        "hcell": getattr(args, "hcell", None),
        "xcell_ack": "continue" if getattr(args, "force", False) else "",
        "corner": corner,
        "lvs": {"virtual_connect": args.lvs_virtual_connect or
                lvs_settings(cfg, tech["id"])["virtual_connect"]},
        "temp": temp,
        "threads": threads,
        "auto_schrc_plan": bool(getattr(args, "auto_schrc_plan", False)) and fmt == "dspf",
    }
    if getattr(args, "auto_schrc_plan", False) and fmt != "dspf":
        print("auto schrc plan is available only for Format=DSPF; ignored.",
              file=sys.stderr)
    if args.lvs_virtual_connect:
        save_lvs_settings(tech["id"], spec["lvs"])
    if spec["mode"] == "file" and not spec["task_dir"] and (not spec["gds"] or not spec["cdl"]):
        raise SystemExit("File mode requires both --gds and --cdl; or use --lib/--view/--cdslib")
    if spec["mode"] == "lib" and not spec["cdslib"]:
        raise SystemExit("Library mode requires --cdslib")
    if spec["mode"] == "lib" or (spec["gds"] and spec["cdl"]):
        errors = preflight.check(spec, cfg)
        if errors:
            raise SystemExit("Preflight: " + "; ".join(errors))
    if getattr(args, "strict", False) and not args.wait:
        raise SystemExit("--strict needs --wait; a background job cannot report warnings")
    _emit_warnings(_preflight_warnings(spec, cfg, tech))

    if not args.wait:
        # A short-lived CLI process cannot keep worker threads alive: submit to
        # the user's service instead, or tell the user how to run it in-process.
        try:
            job = _submit_to_service(spec, cfg)
        except Exception as e:
            port = cfg.get("web_port") or 8765
            raise SystemExit(
                "Background submit needs the local web service on 127.0.0.1:%s "
                "(run `pex88 restart` first), or add --wait to run here. (%s)"
                % (port, e))
        _print(_job_summary(job), args.json)
        return 0
    try:
        mgr = JobManager(cfg, start_workers=True)
        job = mgr.new_job(spec)
    except Exception as e:
        raise SystemExit(str(e))
    res, timed_out = _wait_for_extraction(mgr, job["id"], args.timeout)
    if timed_out:
        summary = _job_summary(res or job)
        _emit_warnings(summary["warnings"])
        _print(summary, args.json)
        return 1
    if spec.get("auto_schrc_plan") and res:
        if res.get("status") == "done":
            print("Auto schrc plan: waiting for the default plan...", file=sys.stderr)
            _run_auto_plan(mgr, job["id"], cfg)
            res = mgr.get(job["id"]) or res
        elif res.get("status") in ("failed", "cancelled"):
            mgr.update(job["id"], auto_plan_state="skipped",
                       auto_plan_error="extraction did not finish")
            res = mgr.get(job["id"]) or res
    summary = _job_summary(res or job)
    _emit_warnings(summary["warnings"])
    _emit_error(res or job)
    _print(summary, args.json)
    if res and res.get("status") == "done" and getattr(args, "strict", False)             and summary["warnings"]:
        print("STRICT: %d warning(s); treated as failure" % len(summary["warnings"]),
              file=sys.stderr)
        return 2
    return 0 if res and res.get("status") == "done" else 1


def _wait_for_extraction(mgr, job_id, timeout):
    event = mgr.events[job_id]
    try:
        if event.wait(timeout):
            return mgr.get(job_id), False
    except KeyboardInterrupt:
        mgr.cancel(job_id)
        event.wait()
        raise
    print("Extraction wait timed out; cancelling and waiting for cleanup.", file=sys.stderr)
    mgr.cancel(job_id)
    event.wait()
    return mgr.get(job_id), True


def cmd_batch(args, cfg):
    """Submit a cell x corner x format x level matrix to the running service."""
    from .batch import expand, read_cells_file, split_list
    from .technologies import technology

    tech = technology(cfg, args.technology or "gf45")
    if not tech:
        raise SystemExit("Unknown technology: %s" % args.technology)
    profile.require_allowed(cfg, tech["id"])
    if not args.lib or not args.cdslib:
        raise SystemExit("batch runs in library mode: give --lib and --cdslib")

    cells = split_list(args.cells) if args.cells else []
    if args.cells_file:
        cells += [c for c in read_cells_file(args.cells_file) if c not in cells]
    try:
        limit = temperature._strict_int(args.limit, "limit")
        if limit < 1:
            raise temperature.ParameterError("limit must be positive")
        matrix = expand(tech, cells, args.corners, args.formats, args.levels, limit)
    except (ValueError, temperature.ParameterError) as e:
        raise SystemExit(str(e))

    try:
        batch_temp = temperature.resolve_temperature(
            args.temp, cfg["default_temp"] if tech.get("show_temperature")
            else tech.get("default_temp"))
        batch_threads = temperature.resolve_threads(args.threads, tech["default_threads"])
    except temperature.ParameterError as exc:
        raise SystemExit(str(exc))
    base = {
        "technology": tech["id"],
        "mode": "lib",
        "lib": args.lib,
        "view": args.view,
        "cdl_view": args.cdl_view,
        "cdslib": args.cdslib,
        "out_root": args.out_root or tech["out_root"],
        "power_nets": args.power_nets,
        "lvs_filter": args.lvs_filter,
        "xcell": getattr(args, "xcell", None),
        "hcell": getattr(args, "hcell", None),
        "xcell_ack": "continue" if getattr(args, "force", False) else "",
        "lvs": {"virtual_connect": args.lvs_virtual_connect or
                lvs_settings(cfg, tech["id"])["virtual_connect"]},
        "temp": batch_temp,
        "threads": batch_threads,
        "auto_schrc_plan": bool(args.auto_schrc_plan),
    }
    if args.lvs_virtual_connect:
        save_lvs_settings(tech["id"], base["lvs"])
    for cell in cells:
        spec = dict(base, cell=cell, format=matrix[0]["format"],
                    level=matrix[0]["level"], corner=matrix[0]["corner"])
        errors = preflight.check(spec, cfg)
        if errors:
            raise SystemExit("Preflight %s: %s" % (cell, "; ".join(errors)))

    if args.dry_run:
        rows = [{"cell": item["cell"], "corner": item["corner"],
                 "format": item["format"], "level": item["level"]}
                for item in matrix]
        _print({"jobs": len(rows), "matrix": rows}, args.json)
        return 0

    if args.strict and not args.wait:
        raise SystemExit("--strict needs --wait; a background matrix cannot report warnings")
    rows, failures = [], []
    mgr = JobManager(cfg, start_workers=True) if args.wait else None
    for item in matrix:
        spec = dict(base, cell=item["cell"], corner=item["corner"],
                    format=item["format"], level=item["level"])
        try:
            if mgr is None:
                job = _submit_to_service(spec, cfg)
                rows.append(dict(item, job=job.get("id"), status=job.get("status"),
                                 warnings=[], error=""))
                continue
            job = mgr.new_job(spec)
            res, timed_out = _wait_for_extraction(mgr, job["id"], args.timeout)
            res = res or job
            rows.append(dict(item, job=job.get("id"), status=res.get("status"),
                             warnings=_job_warnings(res),
                             error="timed out" if timed_out else (res.get("error") or "")))
        except Exception as exc:
            failures.append(dict(item, error=str(exc)))

    if args.json:
        _print({"submitted": rows, "failed": failures}, True)
    else:
        print("%-30s %-9s %-9s %-6s %-9s %-4s %s" % (
            "CELL", "CORNER", "FORMAT", "LEVEL", "STATUS", "WARN", "JOB"))
        for row in rows:
            print("%-30s %-9s %-9s %-6s %-9s %-4d %s" % (
                row["cell"], row["corner"], row["format"], row["level"],
                row["status"] or "", len(row.get("warnings") or []), row["job"]))
            _emit_warnings(row.get("warnings"))
            if row.get("error"):
                print("ERROR: %s %s %s %s: %s" % (
                    row["cell"], row["corner"], row["format"], row["level"], row["error"]),
                    file=sys.stderr)
        for row in failures:
            print("FAILED  %s %s %s %s: %s" % (
                row["cell"], row["corner"], row["format"], row["level"], row["error"]))
        print("")
        print("%d job(s) submitted, %d failed." % (len(rows), len(failures)))
    warned = [row for row in rows if row.get("warnings")]
    bad = [row for row in rows if row.get("status") != "done"] + failures
    if args.strict and warned:
        print("STRICT: %d job(s) finished with warnings; treated as failure"
              % len(warned), file=sys.stderr)
        return 2
    return 0 if not (failures or bad) else 1


def cmd_prepare(args, cfg):
    from .technologies import technology

    tech = technology(cfg, args.technology or "gf45")
    if not tech:
        raise SystemExit("Unknown technology: %s" % args.technology)
    layer_map = (tech.get("settings") or {}).get("layer_map") or cfg["layer_map"]
    errors = preflight.check({
        "technology": args.technology or "gf45", "mode": "lib", "cell": args.cell,
        "lib": args.lib, "view": args.view or "layout",
        "cdl_view": args.cdl_view or "schematic", "cdslib": args.cdslib}, cfg)
    if errors:
        raise SystemExit("Preflight: " + "; ".join(errors))
    cell = args.cell
    task = Path(args.task_dir).expanduser().resolve() if args.task_dir else new_task_dir(
        args.out_root or tech["out_root"], cell)
    task, gds, cdl = export_lib(task, cell, args.lib, args.view or "layout",
                                args.cdl_view or "schematic", args.cdslib, layer_map)
    result = {"task_dir": str(task), "cell": cell, "lib": args.lib,
              "view": args.view or "layout", "gds": str(gds), "cdl": str(cdl)}
    _print(result, args.json)
    return 0


def _service_status(cfg):
    home = user_home()
    token = read_token(cfg)
    pid = 0
    try:
        pid = int((home / "run" / "web.pid").read_text(encoding="utf-8").strip())
    except Exception:
        pid = 0
    alive = False
    if pid:
        try:
            os.kill(pid, 0)
            alive = True
        except OSError:
            alive = False
    jobs = []
    jobs_root = Path(cfg["out_root"]).expanduser() / ".pex88" / "jobs"
    if jobs_root.is_dir():
        try:
            jobs = JobManager(cfg, start_workers=False).list()
        except Exception:
            jobs = []
    active = sum(1 for j in jobs if j.get("status") in ("queued", "running"))
    try:
        from . import backup as snapshot_store
        check = snapshot_store.health()
    except Exception:
        check = {"ok": False, "reasons": ["backup module unavailable"]}
    return {
        "user": user_name(),
        "version": installed_version(),
        "tool_root": str(TOOL_ROOT),
        "menu_root": menu_root(),
        "config": cfg.get("_config_source") or str(home / "config.json"),
        "home": str(home),
        "out_root": cfg.get("out_root"),
        "web_host": cfg.get("web_host"),
        "web_port": cfg.get("web_port"),
        "service_pid": pid or None,
        "service_running": alive,
        "token_file": str(token_path(cfg)),
        "token_set": bool(token),
        "jobs_total": len(jobs),
        "jobs_active": active,
        "backup_ok": check.get("ok"),
        "backup_reasons": check.get("reasons") or [],
        "backup_heartbeat": check.get("heartbeat", ""),
    }


def _require_job_write(mgr, job):
    if not mgr.owns(job):
        raise SystemExit("Historical jobs are read-only")


def _require_job_write(mgr, job):
    if not mgr.owns(job):
        raise SystemExit("Historical jobs are read-only")


def cmd_status(args, cfg):
    """Job status when a job id is given, otherwise the user's service status."""
    if getattr(args, "job_id", None):
        mgr = JobManager(cfg, start_workers=False)
        job = mgr.get(args.job_id)
        if not job:
            print("Job not found: %s" % args.job_id, file=sys.stderr)
            return 2
        summary = _job_summary(job)
        _emit_warnings(summary["warnings"])
        _print(summary, args.json)
        return 0
    status = _service_status(cfg)
    _print(status, True)
    # Exit code stays 0: status is informational, and callers (menu, hooks)
    # must not treat a stale backup as a failed tool.
    for reason in status.get("backup_reasons") or []:
        print("warning: backup: %s" % reason, file=sys.stderr)
    return 0


def cmd_log(args, cfg):
    mgr = JobManager(cfg, start_workers=False)
    if not mgr.get(args.job_id):
        raise SystemExit("Job not found: %s" % args.job_id)
    offset = 0
    while True:
        data = mgr.log(args.job_id, offset=offset)
        if data.get("text"):
            sys.stdout.write(data["text"])
            sys.stdout.flush()
        offset = data.get("offset", offset)
        if not args.follow or data.get("eof"):
            break
        time.sleep(1)
    return 0


def cmd_list(args, cfg):
    mgr = JobManager(cfg, start_workers=False)
    jobs = [_job_summary(j) for j in mgr.list()]
    if args.json:
        _print(jobs, True)
    else:
        if not jobs:
            print("No jobs yet")
        for j in jobs:
            print("%-22s %-8s %-10s %3s%%  %-24s %s" % (
                j["id"], j["status"], j["stage"], j["progress"] or 0,
                j["cell"] or "", j["task_dir"] or ""))
    return 0


def algo_kwargs(args):
    """Algorithm options shared by reduce / rc-view / schematic commands."""
    return {"algorithm": getattr(args, "algorithm", "auto"),
            "ground_mode": getattr(args, "ground_mode", "rc"),
            "precision": getattr(args, "precision", "moderate")}


def cmd_schematic(args, cfg):
    mgr = JobManager(cfg, start_workers=False)
    job = mgr.get(args.job_id)
    if not job:
        raise SystemExit("Job not found: %s" % args.job_id)
    if not mgr.owns(job):
        raise SystemExit("Historical jobs are read-only")
    nets = [n for n in (args.nets or "").split(",") if n.strip()]
    plan = reduction.build_plan(job, kcc=args.kcc,
                                max_nodes=args.max_nodes, nets=nets,
                                max_r_error=args.max_r_error,
                                processes=getattr(args, "processes", 0),
                                process_cap=cfg.get("plan_processes"),
                                **algo_kwargs(args))
    _emit_warnings(getattr(plan, "warnings", None))
    result = reduction_schematic.create_schematic(
        job, plan, cfg, view_name=args.view_name, lib=args.lib,
        cell=args.cell, cdslib=args.cdslib)
    if args.json:
        _print(result, True)
    else:
        print("schematic: %s" % result["path"])
        print("netlist:   %s" % result["netlist"])
    return 0


def cmd_rc_view(args, cfg):
    mgr = JobManager(cfg, start_workers=False)
    job = mgr.get(args.job_id)
    if not job:
        raise SystemExit("Job not found: %s" % args.job_id)
    if not mgr.owns(job):
        raise SystemExit("Historical jobs are read-only")
    nets = [n for n in (args.nets or "").split(",") if n.strip()]
    plan = reduction.build_plan(job, kcc=args.kcc,
                                max_nodes=args.max_nodes, nets=nets,
                                max_r_error=args.max_r_error,
                                processes=getattr(args, "processes", 0),
                                process_cap=cfg.get("plan_processes"),
                                **algo_kwargs(args))
    out = Path(args.out_dir) if args.out_dir else Path(job.get("task_dir")) / "reduction"
    reduction.write_artifacts(plan, out)
    result = reduction_schematic.create_rc_view(
        job, plan, cfg, view_name=args.view_name, lib=args.lib,
        cell=args.cell, cdslib=args.cdslib, source=out / "reduced.dspf",
        overwrite=args.overwrite)
    if args.json:
        _print(result, True)
    else:
        print("RC view:   %s" % result["path"])
        print("DSPF:      %s" % result["netlist"])
        print("log:       %s" % result["log"])
    return 0


def cmd_rc_view_batch(args, cfg):
    """Create one reduced-RC DSPF view per job, sharing target settings."""
    mgr = JobManager(cfg, start_workers=False)
    ids = [item.strip() for item in (args.jobs or "").split(",") if item.strip()]
    if not ids:
        raise SystemExit("--jobs is required")
    results = []
    for job_id in ids:
        job = mgr.get(job_id)
        if not job:
            results.append({"job_id": job_id, "ok": False, "error": "job not found"})
            continue
        if not mgr.owns(job):
            results.append({"job_id": job_id, "ok": False, "error": "historical jobs are read-only"})
            continue
        if job.get("status") != "done":
            results.append({"job_id": job_id, "ok": False, "error": "job is not done"})
            continue
        try:
            plan = reduction.build_plan_cached(job, kcc=args.kcc,
                                               max_nodes=args.max_nodes,
                                               max_r_error=args.max_r_error,
                                               processes=getattr(args, "processes", 0),
                                               process_cap=cfg.get("plan_processes"),
                                               **algo_kwargs(args))
            out = Path(job.get("task_dir")) / "reduction"
            reduction.write_artifacts(plan, out)
            result = reduction_schematic.create_rc_view(
                job, plan, cfg, view_name=None, lib=args.lib, cell=args.cell,
                cdslib=args.cdslib, source=out / "reduced.dspf",
                overwrite=args.overwrite)
            results.append({"job_id": job_id, "ok": True, "view": result["view"],
                            "path": result["path"]})
        except Exception as exc:
            message = str(exc)
            skipped = "already exists" in message and not args.overwrite
            results.append({"job_id": job_id, "ok": False, "skipped": skipped,
                            "error": message})
    ok = sum(1 for item in results if item["ok"])
    skipped = sum(1 for item in results if item.get("skipped"))
    if args.json:
        _print({"generated": ok, "skipped": skipped,
                "failed": len(results) - ok - skipped, "results": results}, True)
    else:
        for item in results:
            state = "ok" if item["ok"] else ("skipped" if item.get("skipped") else "failed")
            print("%-9s %s  %s" % (state, item["job_id"],
                                   item.get("path") or item.get("error", "")))
        print("generated %d, skipped %d, failed %d" %
              (ok, skipped, len(results) - ok - skipped))
    return 0 if ok + skipped == len(results) else 1


def cmd_schematic_batch(args, cfg):
    """Create one sch_<view> per job, sharing library/cell/cds.lib."""
    mgr = JobManager(cfg, start_workers=False)
    ids = [item.strip() for item in (args.jobs or "").split(",") if item.strip()]
    if not ids:
        raise SystemExit("--jobs is required")
    results = []
    for job_id in ids:
        job = mgr.get(job_id)
        if not job:
            results.append({"job_id": job_id, "ok": False, "error": "job not found"})
            continue
        if not mgr.owns(job):
            results.append({"job_id": job_id, "ok": False, "error": "historical jobs are read-only"})
            continue
        if job.get("status") != "done":
            results.append({"job_id": job_id, "ok": False, "error": "job is not done"})
            continue
        try:
            plan = reduction.build_plan_cached(job, kcc=args.kcc,
                                               max_nodes=args.max_nodes,
                                               max_r_error=args.max_r_error,
                                               processes=getattr(args, "processes", 0),
                                               process_cap=cfg.get("plan_processes"),
                                               **algo_kwargs(args))
            result = reduction_schematic.create_schematic(
                job, plan, cfg, view_name=None, lib=args.lib, cell=args.cell,
                cdslib=args.cdslib)
            results.append({"job_id": job_id, "ok": True, "view": result["view"],
                            "path": result["path"]})
        except Exception as exc:
            message = str(exc)
            skipped = "already exists" in message
            results.append({"job_id": job_id, "ok": False, "skipped": skipped,
                            "error": message})
    ok = sum(1 for item in results if item["ok"])
    skipped = sum(1 for item in results if item.get("skipped"))
    if args.json:
        _print({"generated": ok, "skipped": skipped,
                "failed": len(results) - ok - skipped, "results": results}, True)
    else:
        for item in results:
            state = "ok" if item["ok"] else ("skipped" if item.get("skipped") else "failed")
            print("%-9s %s  %s" % (state, item["job_id"],
                                   item.get("path") or item.get("error", "")))
        print("generated %d, skipped %d, failed %d" %
              (ok, skipped, len(results) - ok - skipped))
    return 0 if ok + skipped == len(results) else 1


def cmd_reduce(args, cfg):
    mgr = JobManager(cfg, start_workers=False)
    job = mgr.get(args.job_id)
    if not job:
        raise SystemExit("Job not found: %s" % args.job_id)
    if not mgr.owns(job):
        raise SystemExit("Historical jobs are read-only")
    nets = [n for n in (args.nets or "").split(",") if n.strip()]
    plan = reduction.build_plan(job, kcc=args.kcc,
                                max_nodes=args.max_nodes, nets=nets,
                                max_r_error=args.max_r_error,
                                processes=getattr(args, "processes", 0),
                                process_cap=cfg.get("plan_processes"),
                                **algo_kwargs(args))
    out = Path(args.out_dir) if args.out_dir else Path(job.get("task_dir")) / "reduction"
    reduction.write_artifacts(plan, out)
    data = plan.as_dict()
    data["artifacts"] = {
        "dir": str(out),
        "reduced_dspf": str(out / "reduced.dspf"),
        "plan": str(out / "reduction.json"),
        "csv": str(out / "reduction.csv"),
        "mapping": str(out / "mapping.csv"),
    }
    warns = list(data.get("warnings") or [])
    _emit_warnings(warns)
    if args.json:
        _print(data, True)
        return 2 if (args.strict and warns) else 0
    totals = data["totals"]
    print("%s  %s  reduced %d/%d nets  R=%d  CC=%d  max_R_err=%.1f%%" % (
        plan.job_id, plan.design, totals["nets_reduced"],
        totals["nets_in_dspf"], totals["r_branches"], totals["cc_pairs"],
        totals["max_r_error"] * 100.0))
    print("reduced DSPF: %s" % (out / "reduced.dspf"))
    print("plan:         %s" % (out / "reduction.json"))
    if plan.skipped:
        print("skipped:      %d nets (see reduction.json)" % len(plan.skipped))
    if args.strict and warns:
        print("STRICT: %d warning(s); treated as failure" % len(warns), file=sys.stderr)
        return 2
    return 0


def cmd_parasitics(args, cfg):
    mgr = JobManager(cfg, start_workers=False)
    job = mgr.get(args.job_id)
    if job and args.refresh:
        _require_job_write(mgr, job)
    if not job:
        raise SystemExit("Job not found: %s" % args.job_id)
    summary = parasitics.analyze_job(job, cfg, refresh=args.refresh)
    if args.net:
        detail = parasitics.net_detail(job, args.net)
        if args.json:
            _print(detail, True)
        else:
            net = detail["net"]
            print("%s  C=%.4g fF  ground=%.4g fF  coupling=%.4g fF  R_path=%.4g ohm  RC=%.4g ps" % (
                net["name"], net["c_total"] * 1e15, net["c_ground"] * 1e15,
                net["c_coupling"] * 1e15, net["r_path"], net["rc"] * 1e12))
            print("fanout=%d  nodes=%d  R=%d" %
                  (net["fanout"], net["nodes"], net["r_edges"]))
            for item in detail["coupling"][:10]:
                print("  coupling  %-32s %.4g fF" % (item["name"], item["c"] * 1e15))
        return 0
    if args.json:
        _print(parasitics.public_summary(summary), True)
        return 0
    totals = summary["totals"]
    print("%s  %s  nets=%d  R=%d  C=%d" % (
        job.get("id"), summary["meta"].get("design") or "",
        totals["nets"], totals["r_elements"],
        summary["meta"].get("capacitor_count") or 0))
    print("C_total=%.4g fF  ground=%.4g fF  coupling=%.4g fF  coupling_ratio=%.1f%%" % (
        totals["c_total"] * 1e15, totals["c_ground"] * 1e15,
        totals["c_coupling"] * 1e15, totals["coupling_ratio"] * 100))
    for label, key, factor in (("C", "c", 1e15), ("R", "r", 1.0), ("RC", "rc", 1e12)):
        print("Top %s:" % label)
        for net in summary["top"][key][:10]:
            value = {"c": net["c_total"], "r": net["r_path"], "rc": net["rc"]}[key]
            print("  %-36s %10.4g" % (net["name"], value * factor))
    return 0


def cmd_template(args, cfg):
    out = args.out or str(Path(args.spf).with_name("postsim.scs"))
    info = write_postsim(args.spf, out, cfg,
                         temp=temperature.resolve_temperature(args.temp, cfg["default_temp"]))
    _print(info, args.json)
    return 0


# ---------------------------------------------------------------------------
# Per-user setup: config, token, port, symlink, optional ~/.cdsinit line
# ---------------------------------------------------------------------------

def _port_free(host, port):
    s = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
    s.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
    try:
        s.bind((host, int(port)))
        return True
    except OSError:
        return False
    finally:
        s.close()


def _pick_port(host, base):
    for port in range(base, base + 50):
        if _port_free(host, port):
            return port
    raise SystemExit("No free port in %d-%d on %s" % (base, base + 49, host))


def _user_config_path():
    return user_home() / "config.json"


def cmd_setup(args, cfg):
    home = user_home()
    for sub in ("", "logs", "run", "state"):
        (home / sub).mkdir(parents=True, exist_ok=True)
    try:
        os.chmod(home, 0o700)
    except OSError:
        pass

    data = read_json(_user_config_path(), {})
    if not isinstance(data, dict):
        data = {}
    data.setdefault("out_root", cfg.get("out_root") or default_out_root())
    for key in ("max_parallel", "default_threads", "default_temp",
                "default_corner", "stage_timeout_sec", "web_host", "cdslib"):
        if key not in data and key in cfg:
            data[key] = cfg[key]
    if not data.get("web_port"):
        uid = os.getuid() if hasattr(os, "getuid") else 0
        data["web_port"] = _pick_port(data.get("web_host") or "127.0.0.1",
                                      8800 + uid % 100)
    atomic_write_json(_user_config_path(), data)

    ensure_token(cfg)

    link_dir = Path.home() / ".local" / "bin"
    link_dir.mkdir(parents=True, exist_ok=True)
    link = link_dir / "pex88"
    # Point at `current`, not this version, so an upgrade needs only
    # `pex88 restart` and not another `install.sh`.
    link_target = Path(menu_root()) / "bin" / "pex88"
    if link.is_symlink():
        link.unlink()
    elif link.exists():
        backup = link.with_name("pex88.bak.%s" % now_stamp())
        link.rename(backup)
        print("Backed up existing %s -> %s" % (link, backup))
    link.symlink_to(link_target)

    host = data.get("web_host") or "127.0.0.1"
    port = data.get("web_port")
    print()
    print("PEX88 setup for %s" % user_name())
    print("  config : %s" % _user_config_path())
    print("  out    : %s" % data.get("out_root"))
    print("  web    : http://%s:%s/" % (host, port))
    print("  token  : %s (0600)" % token_path(cfg))
    print("  link   : %s -> %s" % (link, link_target))
    print()
    print("Next:")
    print("  pex88 restart        # start the web service in the background")
    print("  pex88 url            # print the local address and token file path")
    print("  pex88 status         # show user, port, out_root and job counts")
    return 0


def cmd_restart(args, cfg):
    port = int(cfg.get("web_port") or 8765)
    base = "http://127.0.0.1:%d" % port
    if getattr(args, "restart_parent", None) is not None:
        parent = args.restart_parent
        if parent <= 1 or parent != os.getppid():
            raise ToolError("Restart launcher must be started by the owning service")
        os.kill(parent, 15)
        for _ in range(40):
            if os.getppid() != parent:
                break
            time.sleep(0.1)
        else:
            raise ToolError("Old Web service did not exit")
        return _start_web(cfg, int(os.environ.pop("PEX88_RESTART_PORT", port)))

    token = read_token(cfg)
    headers = {"X-PEX88-Token": token} if token else {}
    try:
        request = urllib.request.Request(base + "/api/memory", headers=headers)
        with urllib.request.urlopen(request, timeout=3) as response:
            service = json.load(response)
    except urllib.error.URLError as exc:
        reason = exc.reason
        if not isinstance(reason, OSError) or reason.errno not in (errno.ECONNREFUSED, 10061):
            raise ToolError("Cannot verify the Web service at %s: %s" % (base, reason)) from exc
        return _start_web(cfg, port)

    if not service.get("guarded_restart"):
        raise ToolError("This running service does not advertise guarded restart. Stop it once idle, then run restart to start the new version.")
    request = urllib.request.Request(base + "/api/restart", data=b"{}", headers=headers,
                                     method="POST")
    try:
        with urllib.request.urlopen(request, timeout=5) as response:
            result = json.load(response)
    except urllib.error.HTTPError as exc:
        if exc.code == 409:
            raise ToolError("Restart blocked by active work or an already scheduled restart") from exc
        raise
    if not result.get("ok"):
        raise ToolError("The Web service did not schedule a restart")
    previous_pid = service["pid"]
    deadline = time.monotonic() + 30
    while time.monotonic() < deadline:
        time.sleep(0.25)
        try:
            request = urllib.request.Request(base + "/api/memory", headers=headers)
            with urllib.request.urlopen(request, timeout=2) as response:
                current = json.load(response)
            if current.get("pid") != previous_pid and current.get("guarded_restart"):
                print("pid=%d port=%d http=ok" % (current["pid"], port))
                return 0
        except (OSError, ValueError):
            continue
    raise ToolError("Replacement Web service did not become ready")


def _start_web(cfg, port):
    home = user_home()
    pidfile = home / "run" / "web.pid"
    logdir = home / "logs"
    logdir.mkdir(parents=True, exist_ok=True)
    log = logdir / "web.log"
    try:
        if log.is_file() and log.stat().st_size > 20 * 1024 * 1024:
            os.replace(log, logdir / "web.log.1")
    except OSError:
        pass
    env = os.environ.copy()
    if cfg.get("_config_source"):
        env["PEX88_CONFIG"] = str(Path(cfg["_config_source"]).resolve())
    with open(log, "ab") as f:
        proc = subprocess.Popen(
            [str(TOOL_ROOT / "bin" / "pex88"), "serve", "--port", str(port)],
            stdin=subprocess.DEVNULL, stdout=f, stderr=subprocess.STDOUT,
            start_new_session=True,
            env=env)
    pidfile.parent.mkdir(parents=True, exist_ok=True)
    pidfile.write_text("%d\n" % proc.pid, encoding="utf-8")

    url = "http://127.0.0.1:%d/api/memory" % port
    deadline = time.monotonic() + 15
    ok = False
    while proc.poll() is None and time.monotonic() < deadline:
        token = read_token(cfg)
        request = urllib.request.Request(url, headers={"X-PEX88-Token": token} if token else {})
        try:
            with urllib.request.urlopen(request, timeout=1) as response:
                ok = json.load(response).get("pid") == proc.pid
        except (OSError, ValueError):
            pass
        if ok:
            break
        time.sleep(0.2)
    print("pid=%d port=%d http=%s" % (proc.pid, port, "ok" if ok else "failed"))
    print("log: %s" % log)
    return 0 if ok else 1


def cmd_url(args, cfg):
    token = read_token(cfg) or ensure_token(cfg)
    host = cfg.get("web_host") or "127.0.0.1"
    if host in ("0.0.0.0", "::"):
        host = "127.0.0.1"
    print("http://%s:%s/" % (host, int(cfg.get("web_port") or 8765)))
    if cfg.get("peer_auth") is False:
        print("Authentication: open the URL, then paste the token from %s "
              "into the browser prompt." % token_path(cfg))
    else:
        print("Authentication: a browser running as this account signs in by "
              "uid; other accounts need the token in %s." % token_path(cfg))
    return 0


def cmd_show(args, cfg):
    value = cfg.get(args.key, "")
    print("" if value is None else value)
    return 0


def cmd_serve(args, cfg):
    from .web import serve
    serve(cfg, host=args.host or cfg["web_host"], port=args.port or cfg["web_port"],
          open_browser=args.open)
    return 0


def cmd_triage(args, cfg):
    result = kb.triage(cfg, args.since, outdir=args.out)
    if args.json:
        print(json.dumps(result, ensure_ascii=False, indent=2))
    else:
        print("summaries: %d" % result["total"])
        for group in result["groups"]:
            print("%4d  %-28s %-20s %s" % (
                group["count"], group.get("cause_id") or "unknown",
                ",".join(group.get("users") or []), group["signature"]))
        print("report: %s" % result["report_md"])
    return 0


def cmd_help(args, cfg):
    if args.list or not args.cause_id:
        causes, path, version = kb.list_causes(cfg)
        print("KB v%s  %s" % (version, path))
        for cause in causes:
            print("%-28s %s" % (cause["id"], cause.get("title", "")))
        return 0
    cause = kb.describe(cfg, args.cause_id)
    if not cause:
        print("Unknown cause: %s" % args.cause_id, file=sys.stderr)
        return 2
    print("%s: %s" % (cause["id"], cause.get("title", "")))
    if cause.get("cause"):
        print()
        print(cause["cause"])
    for step in cause.get("fix") or []:
        print("  - %s" % step)
    return 0


def cmd_detect(args, cfg):
    sub = parse_subckt(args.cdl, args.cell)
    if not sub:
        print(".SUBCKT not found", file=sys.stderr)
        return 2
    _print({"cell": sub["name"], "pins": sub["pins"],
            "power_nets": detect_power_nets(sub["pins"])}, args.json)
    return 0


def cmd_access(args, cfg):
    """Show the technology visibility policy for one account."""
    from . import profile

    account = args.account or user_name()
    host, host_sources = profile.select_host(cfg, args.host)
    policy = profile.load_access()
    allowed = profile.allowed_technologies(cfg, account, host)
    payload = {
        "account": account,
        "host": host.get("id", ""),
        "host_sources": host_sources,
        "policy": policy,
        "allowed": allowed,
        "config_files": [str(path) for path in
                         (profile.CONFIG_DIR / "access.yaml",
                          profile.SITE_DIR / "access.yaml")],
    }
    if args.json:
        print(json.dumps(payload, ensure_ascii=False, indent=2))
        return 0
    print("account: %s" % account)
    print("host:    %s" % payload["host"])
    print("default: %s" % policy.get("default_policy", "deny"))
    if account in (policy.get("admins") or []):
        print("role:    admin (all technologies)")
    print("allowed: %s" % (", ".join(allowed) if allowed else "(none)"))
    for path in payload["config_files"]:
        print("policy:  %s" % path)
    return 0


def cmd_config(args, cfg):
    """Inspect or validate the technology/host profiles."""
    from . import config_check, profile

    action = getattr(args, "config_action", "check")
    if action == "paths":
        host, host_sources = profile.select_host(cfg, args.host)
        print(json.dumps({
            "config_dir": str(profile.CONFIG_DIR),
            "site_dir": str(profile.SITE_DIR),
            "user_config": cfg.get("_config_source", ""),
            "host": host.get("id", ""),
            "host_sources": host_sources,
            "technologies": {
                item["id"]: profile._raw_technologies()[1].get(item["id"], [])
                for item in profile.builtin_technologies()
            },
        }, ensure_ascii=False, indent=2))
        return 0
    if action == "show":
        tech = profile.resolve(cfg, args.tech or "", args.host, strict=False)
        if not tech:
            print("Unknown technology: %s" % args.tech, file=sys.stderr)
            return 1
        print(json.dumps(tech, ensure_ascii=False, indent=2, default=str))
        return 0
    report = config_check.check(cfg, host_name=args.host, deep=args.deep,
                                tech_ids=args.tech or None)
    if args.json:
        print(json.dumps(report, ensure_ascii=False, indent=2))
    else:
        print(config_check.format_report(report))
    return 0 if report["ok"] else 1


def cmd_backup(args, cfg):
    from . import backup
    action = args.backup_action
    kb_dir = cfg.get("kb_dir")
    if action == "list":
        data = backup.entries(args.key)
        if args.json:
            _print({key: [{"stamp": s, "reason": r, "bytes": n}
                          for s, r, n, _ in rows] for key, rows in data.items()}, True)
            return 0
        for key in sorted(data):
            for stamp, reason, size, path in data[key]:
                print("%-28s %-22s %-10s %8d  %s" % (key, stamp, reason, size, path))
        if not data:
            print("no snapshots yet in %s" % backup.store())
        return 0
    if action == "snapshot":
        written = backup.snapshot_all(reason=args.reason, kb_dir=kb_dir,
                                      site_only=args.site)
        for key, path in written:
            print("snapshot %-24s %s" % (key, path))
        print("done: %d file(s)" % len(written))
        return 0
    if action == "restore":
        if not args.key:
            print("restore needs --key", file=sys.stderr)
            return 2
        rows = backup.entries(args.key).get(args.key) or []
        stamp = args.stamp or (rows[-1][0] if rows else "")
        if not stamp:
            print("no snapshot for %s" % args.key, file=sys.stderr)
            return 1
        target = backup.restore(args.key, stamp, kb_dir=kb_dir)
        print("restored %s -> %s (previous copy kept)" % (stamp, target))
        return 0
    if action == "prune":
        removed = backup.prune(keep_days=args.days)
        print("pruned %d snapshot(s) older than %d days" % (removed, args.days))
        return 0
    data = backup.status(kb_dir=kb_dir)
    check = backup.health()
    data["health"] = check
    if args.json:
        _print(data, True)
        return 0 if check["ok"] else 1
    print("store    : %s" % data["store"])
    print("objects  : %d   snapshots: %d   size: %.1f KB"
          % (data["keys"], data["snapshots"], data["bytes"] / 1024.0))
    for key, item in data["objects"].items():
        print("  %-28s %4d snapshots  latest %s" % (key, item["snapshots"], item["latest"]))
    if check["ok"]:
        print("health   : ok (last baseline %s, %.1f h ago)"
              % (check["heartbeat"] or "-", check["age_hours"] or 0))
    else:
        print("health   : FAILED")
        for reason in check["reasons"]:
            print("  - %s" % reason)
        if check["error_last"]:
            print("  last error: %s" % check["error_last"])
    return 0 if check["ok"] else 1


def cmd_compare(args, cfg):
    """Compare two DSPF/SPF netlists up to net renaming."""
    from . import netcompare
    try:
        if args.map:
            report, rename = netcompare.mapping(
                args.a, args.b, rounds=args.rounds, digits=args.digits)
        else:
            report = netcompare.compare(
                args.a, args.b, rounds=args.rounds, digits=args.digits)
            rename = None
    except ToolError as exc:
        print("Error: %s" % exc, file=sys.stderr)
        return 2
    if args.json:
        data = dict(report)
        if rename is not None:
            data["rename"] = rename
        _print(data, True)
        return 0 if report["ok"] else 1
    print("a: %s  nets=%d R=%d C=%d devices=%d"
          % (report["a"]["path"], report["a"]["nets"], report["a"]["resistors"],
             report["a"]["capacitors"], report["a"]["devices"]))
    print("b: %s  nets=%d R=%d C=%d devices=%d"
          % (report["b"]["path"], report["b"]["nets"], report["b"]["resistors"],
             report["b"]["capacitors"], report["b"]["devices"]))
    print("nets       : %d/%d matched" % (report["nets_matched"], report["nets_total"]))
    print("resistors  : %s" % ("match" if report["resistors_match"] else "DIFFER"))
    print("ground caps: %s" % ("match" if report["ground_caps_match"] else "DIFFER"))
    if report["ok"]:
        print("result     : EQUIVALENT")
        if rename is not None:
            print("renamed    : %d nodes (%d ambiguous groups)"
                  % (report.get("mapped", 0), report.get("ambiguous_groups", 0)))
            for old, new in sorted(rename.items())[:20]:
                print("  %-16s -> %s" % (old, new))
    else:
        print("result     : DIFFERENT")
        only_a = report.get("only_a") or report["examples_a"]
        only_b = report.get("only_b") or report["examples_b"]
        for label, names in (("a", only_a), ("b", only_b)):
            if not names:
                continue
            shown = names[:50]
            more = len(names) - len(shown)
            tail = " (+%d more, use --json)" % more if more > 0 else ""
            print("  only in %s (%d): %s%s"
                  % (label, len(names), ", ".join(shown), tail))
    return 0 if report["ok"] else 1


def build_parser():
    p = argparse.ArgumentParser(prog="pex88", description="PEX88 multi-process parasitic extraction workbench v%s" % __version__)
    p.add_argument("--version", action="version", version="PEX88 %s" % __version__)
    p.add_argument("--config", help="Path to config.json")
    sub = p.add_subparsers(dest="cmd")

    r = sub.add_parser("run", help="Submit an extraction job")
    r.add_argument("--technology", default="gf45")
    r.add_argument("--format")
    r.add_argument("--level")
    r.add_argument("--cell", required=True)
    r.add_argument("--gds")
    r.add_argument("--cdl")
    r.add_argument("--lib")
    r.add_argument("--view", default="layout")
    r.add_argument("--cdl-view", default="schematic")
    r.add_argument("--cdslib")
    r.add_argument("--out-root")
    r.add_argument("--task-dir", help="Reuse a prepared/exported task directory")
    r.add_argument("--power-nets", "--power-ground-nets", dest="power_nets", default="")
    r.add_argument("--lvs-filter", action="append", default=[],
                   help="Opt-in LVS FILTER line, e.g. 'egncap OPEN' (GF22)")
    r.add_argument("--xcell", help="Extra xcell list merged with the PDK one (needed for --level gate)")
    r.add_argument("--hcell", help="hcell list passed to LVS and xRC for gate-level extraction")
    r.add_argument("--force", action="store_true",
                   help="Continue transistor-level extraction despite xcell-listed devices")
    r.add_argument("--corner")
    r.add_argument("--lvs-virtual-connect", choices=LVS_VC_MODES,
                   help="Virtual connect: off, power_ground (default) or all_nets")
    r.add_argument("--temp", type=int)
    r.add_argument("--threads", type=int)
    r.add_argument("--auto-schrc-plan", action="store_true",
                   help="After a DSPF job finishes, build the default RC plan "
                        "(auto / keep RC / K=3 / 600 nodes / 25%%) in the background")
    r.add_argument("--wait", action="store_true", help="Wait until the job finishes")
    r.add_argument("--strict", action="store_true",
                   help="With --wait: exit 2 when the job finishes with warnings")
    r.add_argument("--timeout", type=int, default=None)
    r.add_argument("--json", action="store_true")
    r.set_defaults(func=cmd_run)

    b = sub.add_parser("batch", help="Submit a cell x corner x format x level matrix")
    b.add_argument("--technology", default="gf45")
    b.add_argument("--lib", required=True, help="Library that holds every cell")
    b.add_argument("--cdslib", required=True)
    b.add_argument("--cells", help="Comma or space separated cell names")
    b.add_argument("--cells-file", help="One cell per line; # comments allowed")
    b.add_argument("--corners", help="Comma separated, e.g. typical,cworst")
    b.add_argument("--formats", help="Comma separated, e.g. dspf,spectre")
    b.add_argument("--levels", help="Comma separated, e.g. tran,gate")
    b.add_argument("--lvs-virtual-connect", choices=LVS_VC_MODES,
                   help="Virtual connect: off, power_ground (default) or all_nets")
    b.add_argument("--view", default="layout")
    b.add_argument("--cdl-view", default="schematic")
    b.add_argument("--out-root")
    b.add_argument("--power-nets", "--power-ground-nets", dest="power_nets", default="")
    b.add_argument("--lvs-filter", action="append", default=[])
    b.add_argument("--xcell", help="Extra xcell list merged with the PDK one")
    b.add_argument("--hcell", help="hcell list for gate-level extraction")
    b.add_argument("--force", action="store_true",
                   help="Continue transistor-level extraction despite xcell-listed devices")
    b.add_argument("--temp", type=int)
    b.add_argument("--threads", type=int)
    b.add_argument("--auto-schrc-plan", action="store_true",
                   help="Build the default RC plan after each DSPF job in the matrix")
    b.add_argument("--limit", type=int, default=64,
                   help="Refuse a matrix larger than this")
    b.add_argument("--dry-run", action="store_true", help="Print the matrix, submit nothing")
    b.add_argument("--wait", action="store_true",
                   help="Run the matrix in this process and wait for every job")
    b.add_argument("--strict", action="store_true",
                   help="With --wait: treat any warning as a failure")
    b.add_argument("--timeout", type=int, default=None,
                   help="Per-job timeout for --wait")
    b.add_argument("--json", action="store_true")
    b.set_defaults(func=cmd_batch)

    pr = sub.add_parser("prepare", help="Export GDS/CDL only and return the task directory")
    pr.add_argument("--cell", required=True)
    pr.add_argument("--lib", required=True)
    pr.add_argument("--technology", default="gf45",
                    help="gf45 (default), t28, t12 or gf22")
    pr.add_argument("--view", default="layout")
    pr.add_argument("--cdl-view", default="schematic")
    pr.add_argument("--cdslib", required=True)
    pr.add_argument("--out-root")
    pr.add_argument("--task-dir")
    pr.add_argument("--json", action="store_true")
    pr.set_defaults(func=cmd_prepare)

    s = sub.add_parser("status", help="Show service status, or one job status")
    s.add_argument("job_id", nargs="?")
    s.add_argument("--json", action="store_true")
    s.set_defaults(func=cmd_status)

    l = sub.add_parser("log", help="Show job log")
    l.add_argument("job_id")
    l.add_argument("-f", "--follow", action="store_true")
    l.set_defaults(func=cmd_log)

    ls = sub.add_parser("list", help="List jobs")
    ls.add_argument("--json", action="store_true")
    ls.set_defaults(func=cmd_list)

    pp = sub.add_parser("parasitics", help="Analyze DSPF/SPF parasitics of a completed job")
    pp.add_argument("job_id")
    pp.add_argument("--net", help="Show one net in detail")
    pp.add_argument("--refresh", action="store_true", help="Ignore the analysis cache")
    pp.add_argument("--json", action="store_true")
    pp.set_defaults(func=cmd_parasitics)

    rd = sub.add_parser("reduce", help="Generate a reduced DSPF from a completed job (no simulation)")
    rd.add_argument("job_id")
    rd.add_argument("--kcc", type=int, default=20, help="Coupling pairs per victim (default 20)")
    rd.add_argument("--max-nodes", type=int, default=600, help="Exact-reduction node limit (default 600)")
    rd.add_argument("--max-r-error", type=float, default=None, help="Override the preset star R-error gate (default: preset value)")
    rd.add_argument("--processes", type=int, default=0,
                      help="Plan worker processes (0 = auto, default 0)")
    rd.add_argument("--algorithm", default="auto", choices=reduction_core.ALGORITHMS,
                    help="RC synthesis algorithm (default auto)")
    rd.add_argument("--precision", default="moderate",
                    choices=("conservative", "moderate", "liberal"),
                    help="Error/size preset (default moderate; conservative is most accurate)")
    rd.add_argument("--ground-mode", default="rc", choices=reduction_core.GROUND_MODES,
                    help="Ground net handling: rc / rc_sparse / ideal (default rc)")
    rd.add_argument("--nets", help="Comma-separated net names; default all")
    rd.add_argument("--strict", action="store_true",
                    help="Exit 2 when the plan reports warnings")
    rd.add_argument("--out-dir", help="Artifact directory (default <task_dir>/reduction)")
    rd.add_argument("--json", action="store_true")
    rd.set_defaults(func=cmd_reduce)

    rv = sub.add_parser("rc-view",
                        help="Create an ADE-instantiable DSPF view from the reduced RC netlist")
    rv.add_argument("job_id")
    rv.add_argument("--view-name", help="Target view name (default pex88_schrc_<alg>_<gnd>_k<KCC>_<post-view>)")
    rv.add_argument("--lib", help="Target library (default job spec)")
    rv.add_argument("--cell", help="Target cell (default job cell)")
    rv.add_argument("--cdslib", help="cds.lib (default job spec)")
    rv.add_argument("--kcc", type=int, default=20)
    rv.add_argument("--max-nodes", type=int, default=600)
    rv.add_argument("--max-r-error", type=float, default=None)
    rv.add_argument("--processes", type=int, default=0,
                      help="Plan worker processes (0 = auto, default 0)")
    rv.add_argument("--algorithm", default="auto", choices=reduction_core.ALGORITHMS)
    rv.add_argument("--precision", default="moderate", choices=("conservative", "moderate", "liberal"))
    rv.add_argument("--ground-mode", default="rc", choices=reduction_core.GROUND_MODES)
    rv.add_argument("--nets", help="Comma-separated net names; default all")
    rv.add_argument("--out-dir", help="Artifact directory (default <task_dir>/reduction)")
    rv.add_argument("--overwrite", action="store_true", help="Replace an existing RC view")
    rv.add_argument("--json", action="store_true")
    rv.set_defaults(func=cmd_rc_view)

    rb = sub.add_parser("rc-view-batch",
                        help="Create reduced-RC DSPF views for several corners")
    rb.add_argument("--jobs", required=True, help="Comma-separated job ids")
    rb.add_argument("--lib", required=True, help="Target library")
    rb.add_argument("--cell", required=True, help="Target cell")
    rb.add_argument("--cdslib", required=True, help="cds.lib path")
    rb.add_argument("--kcc", type=int, default=20)
    rb.add_argument("--max-nodes", type=int, default=600)
    rb.add_argument("--max-r-error", type=float, default=None)
    rb.add_argument("--processes", type=int, default=0,
                      help="Plan worker processes (0 = auto, default 0)")
    rb.add_argument("--algorithm", default="auto", choices=reduction_core.ALGORITHMS)
    rb.add_argument("--precision", default="moderate", choices=("conservative", "moderate", "liberal"))
    rb.add_argument("--ground-mode", default="rc", choices=reduction_core.GROUND_MODES)
    rb.add_argument("--overwrite", action="store_true", help="Replace existing RC views")
    rb.add_argument("--json", action="store_true")
    rb.set_defaults(func=cmd_rc_view_batch)

    sc = sub.add_parser("schematic",
                        help="Legacy: create a sch_<view> RC sketch with spiceIn")
    sc.add_argument("job_id")
    sc.add_argument("--view-name", help="Target view name (default sch_<post-view>)")
    sc.add_argument("--lib", help="Target library (default job spec)")
    sc.add_argument("--cell", help="Target cell (default job cell)")
    sc.add_argument("--cdslib", help="cds.lib (default job spec)")
    sc.add_argument("--kcc", type=int, default=20)
    sc.add_argument("--max-nodes", type=int, default=600)
    sc.add_argument("--max-r-error", type=float, default=None)
    sc.add_argument("--processes", type=int, default=0,
                      help="Plan worker processes (0 = auto, default 0)")
    sc.add_argument("--algorithm", default="auto", choices=reduction_core.ALGORITHMS)
    sc.add_argument("--precision", default="moderate", choices=("conservative", "moderate", "liberal"))
    sc.add_argument("--ground-mode", default="rc", choices=reduction_core.GROUND_MODES)
    sc.add_argument("--nets", help="Comma-separated net names; default all")
    sc.add_argument("--json", action="store_true")
    sc.set_defaults(func=cmd_schematic)

    sb = sub.add_parser("schematic-batch",
                        help="Legacy: create sch_<view> RC schematics for several corners")
    sb.add_argument("--jobs", required=True, help="Comma-separated job ids")
    sb.add_argument("--lib", required=True, help="Target library")
    sb.add_argument("--cell", required=True, help="Target cell")
    sb.add_argument("--cdslib", required=True, help="cds.lib path")
    sb.add_argument("--kcc", type=int, default=20)
    sb.add_argument("--max-nodes", type=int, default=600)
    sb.add_argument("--max-r-error", type=float, default=None)
    sb.add_argument("--processes", type=int, default=0,
                      help="Plan worker processes (0 = auto, default 0)")
    sb.add_argument("--algorithm", default="auto", choices=reduction_core.ALGORITHMS)
    sb.add_argument("--precision", default="moderate", choices=("conservative", "moderate", "liberal"))
    sb.add_argument("--ground-mode", default="rc", choices=reduction_core.GROUND_MODES)
    sb.add_argument("--json", action="store_true")
    sb.set_defaults(func=cmd_schematic_batch)

    t = sub.add_parser("template", help="Generate a post-layout simulation template from .spf")
    t.add_argument("spf")
    t.add_argument("--out")
    t.add_argument("--temp", type=int)
    t.add_argument("--json", action="store_true")
    t.set_defaults(func=cmd_template)

    tr = sub.add_parser("triage", help="Group failure summaries from the shared inbox")
    tr.add_argument("--since", type=int, default=30, help="Days to include (default 30)")
    tr.add_argument("--out", help="Directory for the report (default: shared pending, else ~/.pex88/state)")
    tr.add_argument("--json", action="store_true")
    tr.set_defaults(func=cmd_triage)

    hp = sub.add_parser("help", help="Show one known cause, or list all causes")
    hp.add_argument("cause_id", nargs="?")
    hp.add_argument("--list", action="store_true")
    hp.set_defaults(func=cmd_help)

    d = sub.add_parser("detect", help="Detect pins and power nets from CDL")
    d.add_argument("--cdl", required=True)
    d.add_argument("--cell")
    d.add_argument("--json", action="store_true")
    d.set_defaults(func=cmd_detect)

    sv = sub.add_parser("serve", help="Start the local web UI")
    sv.add_argument("--host")
    sv.add_argument("--port", type=int)
    sv.add_argument("--open", action="store_true")
    sv.set_defaults(func=cmd_serve)

    su = sub.add_parser("setup", help="Create the per-user config, token, port and symlink")
    su.set_defaults(func=cmd_setup)

    rs = sub.add_parser("restart", help="Restart this user's web service")
    rs.add_argument("--restart-parent", type=int, help=argparse.SUPPRESS)
    rs.set_defaults(func=cmd_restart)

    u = sub.add_parser("url", help="Print the local web URL and token file path")
    u.set_defaults(func=cmd_url)

    sh = sub.add_parser("show", help="Print one config value")
    sh.add_argument("key")
    sh.set_defaults(func=cmd_show)

    ac = sub.add_parser("access", help="Show technology visibility for one account")
    ac.add_argument("--account")
    ac.add_argument("--host", help="Host profile id (default: auto-detect)")
    ac.add_argument("--json", action="store_true", help="Print JSON")
    ac.set_defaults(func=cmd_access)

    cf = sub.add_parser("config", help="Inspect or validate technology/host profiles")
    cf.add_argument("config_action", nargs="?", default="check",
                    choices=("check", "paths", "show"))
    cf.add_argument("--host", help="Host profile id (default: auto-detect)")
    cf.add_argument("--tech", action="append",
                    help="Limit to one technology id (repeatable)")
    cf.add_argument("--deep", action="store_true",
                    help="Also check required files, commands and versions")
    cf.add_argument("--json", action="store_true", help="Print JSON")
    cf.set_defaults(func=cmd_config)

    bk = sub.add_parser("backup", help="Snapshot or restore the small state files")
    bk.add_argument("backup_action", nargs="?", default="status",
                    choices=("status", "list", "snapshot", "restore", "prune"))
    bk.add_argument("--key", help="Object key, e.g. config.json or kb/causes.json")
    bk.add_argument("--stamp", help="Snapshot stamp (default: latest)")
    bk.add_argument("--reason", default="manual", help="Label stored with the snapshot")
    bk.add_argument("--all", action="store_true",
                    help="Snapshot every covered file (the default)")
    bk.add_argument("--site", action="store_true", help="Only snapshot the site policy dir")
    bk.add_argument("--days", type=int, default=360, help="Retention for prune")
    bk.add_argument("--json", action="store_true", help="Print JSON")
    bk.set_defaults(func=cmd_backup)

    cp = sub.add_parser("compare", help="Compare two DSPF/SPF netlists up to renaming")
    cp.add_argument("a")
    cp.add_argument("b")
    cp.add_argument("--rounds", type=int, default=5,
                    help="Neighbourhood rounds for the structural fingerprint")
    cp.add_argument("--digits", type=int, default=4,
                    help="Significant digits kept when bucketing values")
    cp.add_argument("--map", action="store_true",
                    help="Also print the suggested node renaming")
    cp.add_argument("--json", action="store_true", help="Print JSON")
    cp.set_defaults(func=cmd_compare)
    return p


def main(argv=None):
    argv = list(sys.argv[1:] if argv is None else argv)
    parser = build_parser()
    args = parser.parse_args(argv)
    if not getattr(args, "cmd", None):
        parser.print_help()
        return 2
    cfg = load_config(args.config)
    try:
        return args.func(args, cfg)
    except KeyboardInterrupt:
        print("\nInterrupted", file=sys.stderr)
        return 130
    except SystemExit:
        raise
    except Exception as e:
        print("Error: %s" % e, file=sys.stderr)
        return 1
