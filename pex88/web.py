"""Local web UI: a single-page app plus JSON API on 127.0.0.1."""

import getpass
import hmac
import json
import mimetypes
import os
import re
import shutil
import stat
import subprocess
import threading
import time
import webbrowser
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import parse_qs, urlparse

from . import auto_plan
from . import __version__, docs as docs_data, kb, peerauth, preflight, profile, temperature, views
from .parasitics import layout as parasitics_layout
from .parasitics import service as parasitics
from .reduction import core as reduction_core
from .reduction import service as reduction_service
from .reduction import schematic as reduction_schematic
from .cdl import detect_power_info, parse_subckt
from .config import (CORNER_CHOICES, CORNER_LABELS, LVS_VC_LABELS, LVS_VC_MODES,
                     TOOL_ROOT, clean_lvs_filter, ensure_token, installed_version,
                     lvs_settings, save_form_prefs, save_lvs_settings,
                     token_path, user_home)
from .details import build_details, job_totals, step_log_stats
from .export import export_cdl, export_lib, new_task_dir
from .jobs import JobManager
from .log import warn
from .technologies import DEFAULT_TECHNOLOGY, public_technologies, technology
from .util import ToolError, now_iso

WEB_ROOT = Path(__file__).resolve().parent.parent / "web"

# Request bodies are small JSON documents; refuse anything larger.
MAX_BODY_BYTES = 8 * 1024 * 1024

# Background RC-plan jobs.  The browser polls /plan; closing the dialog only
# stops the polling, while the worker keeps reducing and fills the plan cache.
_PLAN_TASKS = {}
_PLAN_TASKS_LOCK = threading.Lock()
_PLAN_TASKS_MAX = 8

# Post-sim view naming and the text-view layout live in views.py.


def _size_text(n):
    if n >= 1048576:
        return "%.1f MB" % (n / 1048576.0)
    if n >= 1024:
        return "%.1f KB" % (n / 1024.0)
    return "%d B" % n


def _proc_rss_mb(pid):
    """Resident set size of one process in MiB, or None when /proc is absent."""
    try:
        with open("/proc/%d/status" % int(pid), encoding="utf-8") as fh:
            for line in fh:
                if line.startswith("VmRSS:"):
                    return round(int(line.split()[1]) / 1024.0, 1)
    except (OSError, ValueError):
        pass
    return None


def _user_display(sockdir="/tmp/.X11-unix"):
    """Return the user's local X display (:N) when DISPLAY is unset.

    TigerVNC creates one socket per session, owned by that account.  The Web
    service normally starts from an SSH shell, so DISPLAY is unset; pick the
    highest-numbered socket owned by this user.
    """
    uid = os.getuid()
    try:
        names = os.listdir(sockdir)
    except OSError:
        return ""
    best = None
    for name in names:
        if not name.startswith("X"):
            continue
        try:
            num = int(name[1:])
            st = os.stat(os.path.join(sockdir, name))
        except (ValueError, OSError):
            continue
        if st.st_uid != uid or not stat.S_ISSOCK(st.st_mode):
            continue
        if best is None or num > best:
            best = num
    return ":%d" % best if best is not None else ""


# Fields that only the per-job endpoints need; the list poll ships 131 records
# every few seconds and log_tail/diagnosis alone were half of the payload.
_JOB_LIST_SKIP = ("log_tail", "diagnosis", "cdl_subckt", "pins",
                  "source_task_dir", "kb_report", "cmd_pid", "owner_pid",
                  "user")


def _job_brief(job):
    return {key: value for key, value in job.items()
            if key not in _JOB_LIST_SKIP}


class Handler(BaseHTTPRequestHandler):
    server_version = "PEX88/%s" % __version__

    def log_message(self, fmt, *args):
        pass

    def _authorized(self):
        """Token auth via bootstrap header or cookie; never query-string token."""
        token = getattr(self.server, "token", "") or ""
        if not token:
            return True
        supplied = self.headers.get("X-PEX88-Token", "")
        if supplied and hmac.compare_digest(supplied, token):
            self._grant_cookie = True
            return True
        cookie = self.headers.get("Cookie") or ""
        for part in cookie.split(";"):
            name, sep, value = part.strip().partition("=")
            if name == "pex88_token" and sep and hmac.compare_digest(value, token):
                return True
        if self._peer_authorized():
            self._grant_cookie = True
            return True
        return False

    def _peer_authorized(self):
        """Admit callers whose socket belongs to this account.

        The server listens on 127.0.0.1 and runs as the account it serves, so
        a browser opened by that account connects from a socket with the same
        uid.  Another account's socket carries a different uid and is
        rejected.  ``peer_auth: false`` in config.json disables the path.
        """
        if self.cfg.get("peer_auth") is False:
            return False
        origin = self.headers.get("Origin")
        if origin:
            # Cross-site requests must not ride on the socket's uid.
            if urlparse(origin).netloc != (self.headers.get("Host") or ""):
                return False
        try:
            client_port = int(self.client_address[1])
            server_port = int(self.server.server_address[1])
        except (IndexError, TypeError, ValueError):
            return False
        return peerauth.same_user(client_port, server_port)

    @property
    def mgr(self):
        return self.server.manager

    @property
    def cfg(self):
        return self.server.cfg

    def _send(self, code, body, ctype="application/json; charset=utf-8", headers=None):
        if isinstance(body, (dict, list)):
            body = json.dumps(body, ensure_ascii=False).encode("utf-8")
        elif isinstance(body, str):
            body = body.encode("utf-8")
        self.send_response(code)
        self.send_header("Content-Type", ctype)
        self.send_header("Content-Length", str(len(body)))
        self.send_header("X-Content-Type-Options", "nosniff")
        self.send_header("Referrer-Policy", "no-referrer")
        self.send_header("X-Frame-Options", "SAMEORIGIN")
        for name, value in (headers or {}).items():
            self.send_header(name, value)
        if getattr(self, "_grant_cookie", False):
            token = getattr(self.server, "token", "") or ""
            self.send_header("Set-Cookie",
                             "pex88_token=%s; Path=/; HttpOnly; SameSite=Strict" % token)
        self.end_headers()
        try:
            self.wfile.write(body)
        except BrokenPipeError:
            pass

    def _json_body(self):
        n = int(self.headers.get("Content-Length") or 0)
        if not n:
            return {}
        if n > MAX_BODY_BYTES:
            raise ValueError("request body exceeds %d bytes" % MAX_BODY_BYTES)
        return json.loads(self.rfile.read(n).decode("utf-8"))

    def _static(self, name):
        path = (WEB_ROOT / name).resolve()
        if not str(path).startswith(str(WEB_ROOT.resolve())) or not path.is_file():
            self._send(404, "not found", "text/plain; charset=utf-8")
            return
        ctype = mimetypes.guess_type(str(path))[0] or "application/octet-stream"
        data = path.read_bytes()
        if name in ("index.html", "docs.html", "paras-window.html"):
            # Bust browser caches on every release; otherwise an old app.js /
            # style.css keeps running after the server is upgraded.
            text = data.decode("utf-8")
            text = text.replace('href="/style.css"', 'href="/style.css?v=%s"' % __version__)
            text = text.replace('href="/parasitics.css"', 'href="/parasitics.css?v=%s"' % __version__)
            text = text.replace('href="/reduction.css"', 'href="/reduction.css?v=%s"' % __version__)
            text = text.replace('src="/app.js"', 'src="/app.js?v=%s"' % __version__)
            text = text.replace('src="/app-core.js"', 'src="/app-core.js?v=%s"' % __version__)
            text = text.replace('src="/app-jobs.js"', 'src="/app-jobs.js?v=%s"' % __version__)
            text = text.replace('src="/fmt.js"', 'src="/fmt.js?v=%s"' % __version__)
            text = text.replace('src="/viewmeta.js"', 'src="/viewmeta.js?v=%s"' % __version__)
            text = text.replace('src="/window-state.js"', 'src="/window-state.js?v=%s"' % __version__)
            text = text.replace('src="/parasitics.js"', 'src="/parasitics.js?v=%s"' % __version__)
            text = text.replace('src="/reduction.js"', 'src="/reduction.js?v=%s"' % __version__)
            data = text.encode("utf-8")
        self._send(200, data, ctype + "; charset=utf-8")

    def _parasitics_get(self, u):
        """Read-only parasitic analysis endpoints.

        Paths use a query parameter for the net name because DSPF net names
        commonly contain ``/`` and ``:`` (for example ``X77/X1/X1:rx``).
        """
        parts = u.path.strip("/").split("/")
        if len(parts) < 3:
            return self._send(404, {"error": "not found"})
        job_id = parts[2]
        job = self.mgr.get(job_id)
        if not job:
            return self._send(404, {"error": "job not found"})
        if not self.mgr.owns(job):
            return self._send(403, {"error": "historical jobs are read-only"})
        if job.get("status") != "done":
            return self._send(409, {"error": "Parasitics are available only for completed jobs"})
        qs = parse_qs(u.query)
        refresh = (qs.get("refresh", [""])[0] or "").lower() in ("1", "true", "yes")
        action = parts[3] if len(parts) > 3 else ""
        if action == "layout":
            try:
                x0 = float(qs.get("x0", [""])[0])
                y0 = float(qs.get("y0", [""])[0])
                x1 = float(qs.get("x1", [""])[0])
                y1 = float(qs.get("y1", [""])[0])
            except (TypeError, ValueError):
                return self._send(400, {"error": "x0, y0, x1, y1 are required"})
            svg = parasitics_layout.render_svg(
                job, (x0, y0, x1, y1), cfg=self.cfg)
            if not svg:
                return self._send(404, {"error": "layout GDS not found for this job"})
            return self._send(200, svg, "image/svg+xml; charset=utf-8")
        try:
            summary = parasitics.analyze_job(job, self.cfg, refresh=refresh)
            if not action:
                return self._send(200, parasitics.public_summary(summary))
            if action == "nets":
                def number(name, default=0.0):
                    try:
                        return float(qs.get(name, [default])[0])
                    except (TypeError, ValueError):
                        return default
                try:
                    offset = int(qs.get("offset", ["0"])[0] or 0)
                    limit = int(qs.get("limit", ["50"])[0] or 50)
                except (TypeError, ValueError):
                    return self._send(400, {"error": "offset and limit must be integers"})
                if offset < 0 or limit < 1 or limit > 1000:
                    return self._send(400, {"error": "offset must be >=0 and limit must be 1..1000"})
                return self._send(200, parasitics.list_nets(
                    summary, offset=offset, limit=limit,
                    sort=qs.get("sort", ["c_total"])[0],
                    query=qs.get("q", [""])[0],
                    min_c=number("min_c") * 1e-15,
                    min_r=number("min_r"),
                    min_coupling=number("min_coupling"),
                    desc=(qs.get("desc", ["1"])[0] or "1") not in ("0", "false", "no")))
            if action == "net":
                name = qs.get("name", [""])[0]
                if not name:
                    return self._send(400, {"error": "Missing net name"})
                data = parasitics.net_detail(job, name,
                                             qs.get("a", [""])[0] or None,
                                             qs.get("b", [""])[0] or None)
                return self._send(200, data)
            if action == "coupling":
                try:
                    limit = int(qs.get("limit", ["200"])[0] or 200)
                except (TypeError, ValueError):
                    return self._send(400, {"error": "limit must be an integer"})
                if not 1 <= limit <= 1000:
                    return self._send(400, {"error": "limit must be 1..1000"})
                return self._send(200, parasitics.coupling_pairs(summary, limit))
            if action == "export":
                kind = qs.get("type", ["nets"])[0]
                net = qs.get("net", [""])[0] or None
                text = parasitics.export_csv(summary, kind, net=net, job=job)
                filename = "pex88_%s_%s.csv" % (job_id, kind)
                return self._send(200, text, "text/csv; charset=utf-8",
                                  {"Content-Disposition": 'attachment; filename="%s"' % filename})
            return self._send(404, {"error": "not found"})
        except ToolError as exc:
            return self._send(400, {"error": exc.message})
        except Exception as exc:
            return self._send(500, {"error": str(exc)})

    @staticmethod
    def _reduction_options(data):
        """Parse reduction options from a query dict or a JSON body."""
        def value(name, default):
            raw = data.get(name, default)
            if isinstance(raw, list):
                raw = raw[0] if raw else default
            return raw

        def as_int(name, default, low, high):
            raw = value(name, default)
            if isinstance(raw, bool) or not (isinstance(raw, int) or
                    isinstance(raw, str) and re.fullmatch(r"[+-]?\d+", raw.strip())):
                raise ValueError("%s must be an integer" % name)
            num = int(raw)
            if not low <= num <= high:
                raise ValueError("%s must be %d..%d" % (name, low, high))
            return num

        def as_float(name, default, low, high):
            raw = value(name, default)
            try:
                num = float(raw)
            except (TypeError, ValueError):
                raise ValueError("%s must be a number" % name)
            if not low <= num <= high:
                raise ValueError("%s must be %.2f..%.2f" % (name, low, high))
            return num

        nets = value("nets", "")
        if isinstance(nets, str):
            nets = [item.strip() for item in nets.split(",") if item.strip()]
        if not isinstance(nets, list):
            nets = []
        algorithm = str(value("algorithm", "auto") or "auto").strip().lower()
        if algorithm not in reduction_core.ALGORITHMS:
            raise ValueError("algorithm must be one of %s" %
                             ", ".join(reduction_core.ALGORITHMS))
        ground_mode = str(value("ground_mode", "rc") or "rc").strip().lower()
        if ground_mode not in reduction_core.GROUND_MODES:
            raise ValueError("ground_mode must be one of %s" %
                             ", ".join(reduction_core.GROUND_MODES))
        precision = str(value("precision", "moderate") or "moderate").strip().lower()
        if precision not in reduction_service.PRECISION_PRESETS:
            raise ValueError("precision must be one of %s" %
                             ", ".join(sorted(reduction_service.PRECISION_PRESETS)))
        return {
            "kcc": as_int("kcc", 20, 0, 64),
            "max_nodes": as_int("max_nodes", 600, 32, 50000),
            "max_r_error": as_float("max_r_error", 0.25, 0.0, 1.0),
            "algorithm": algorithm,
            "ground_mode": ground_mode,
            "precision": precision,
            "nets": nets,
            "processes": as_int("processes", 0, 0, 64),
        }

    @staticmethod
    def _reduction_preview(plan, cached=False):
        data = plan.as_dict()
        for net in data["nets"]:
            for key in ("external_caps", "r_edges", "c_nodes"):
                net.pop(key, None)
        data["cached"] = cached
        return data

    @staticmethod
    def _default_schematic_view(job, options=None):
        spec = job.get("spec") or {}
        options = options or {}
        return views.default_rc_view_name(
            spec.get("technology") or "", spec.get("level"),
            spec.get("corner"), spec.get("temp", 27),
            algorithm=options.get("algorithm", "auto"),
            ground_mode=options.get("ground_mode", "rc"),
            kcc=options.get("kcc", 20),
            precision=options.get("precision", "moderate"))

    def _reduction_target(self, job):
        spec = job.get("spec") or {}
        cell = job.get("cell") or spec.get("cell") or ""
        lib = spec.get("lib") or spec.get("library") or ""
        cdslib = spec.get("cdslib") or ""
        # File-mode jobs have no library in their spec.  Reuse the saved
        # form values only when they describe this same cell, so the
        # dialog never suggests a library that cannot contain it.
        form = (self.cfg.get("form_last") or {}).get(
            spec.get("technology") or "", {})
        if form.get("cell") == cell:
            lib = lib or form.get("lib", "")
            cdslib = cdslib or form.get("cdslib", "")
        return {"lib": lib, "cell": cell, "cdslib": cdslib}

    def _plan_result(self, plan, job):
        data = self._reduction_preview(
            plan, cached=getattr(plan, "cache_hit", False))
        data["default_view"] = self._default_schematic_view(
            job, data.get("options"))
        data["target"] = self._reduction_target(job)
        data["source_bytes"] = reduction_service.source_dspf_size(job)
        data["reduced_bytes"] = reduction_service.reduced_dspf_size(plan)
        data["created"] = getattr(plan, "created", "") or ""
        data["elapsed_sec"] = getattr(plan, "elapsed_sec", None)
        return data

    @staticmethod
    def _options_key(job_id, options):
        return (job_id, int(options["kcc"]), int(options["max_nodes"]),
                float(options["max_r_error"]), options.get("algorithm", "auto"),
                options.get("ground_mode", "rc"), options.get("precision", "moderate"),
                tuple(sorted(options["nets"])))

    def _plan_task(self, job_id, options):
        key = self._options_key(job_id, options)
        with _PLAN_TASKS_LOCK:
            task = _PLAN_TASKS.get(key)
            if not task:
                return None, key
            return dict(task), key

    def _plan_status(self, job, options):
        task, key = self._plan_task(job.get("id") or "", options)
        if not task:
            return self._send(200, {"job_id": job.get("id"), "state": "idle",
                                    "done": 0, "total": 0})
        return self._send(200, self._plan_payload(task, job))

    def _plan_payload(self, task, job):
        payload = {
            "job_id": job.get("id"),
            "state": task.get("state"),
            "done": task.get("done", 0),
            "total": task.get("total", 0),
            "current": task.get("current", ""),
            "started": task.get("started"),
            "finished": task.get("finished"),
            "error": task.get("error"),
        }
        if task.get("state") == "done" and task.get("result"):
            payload.update(task["result"])
            payload["state"] = "done"
        return payload

    def _start_plan(self, job, options, retry=False):
        key = self._options_key(job.get("id") or "", options)
        with _PLAN_TASKS_LOCK:
            task = _PLAN_TASKS.get(key)
            if task and (task.get("state") in ("running", "done")
                         or (task.get("state") == "error" and not retry)):
                return self._plan_payload(dict(task), job)
            task = {
                "key": key,
                "job_id": job.get("id"),
                "options": dict(options),
                "state": "running",
                "done": 0,
                "total": 0,
                "current": "starting",
                "started": now_iso(),
                "started_ts": time.time(),
                "finished": None,
                "error": None,
                "result": None,
            }
            _PLAN_TASKS[key] = task
            while len(_PLAN_TASKS) > _PLAN_TASKS_MAX:
                victim = next((k for k, item in _PLAN_TASKS.items()
                               if item.get("state") != "running"), None)
                if victim is None:
                    break
                _PLAN_TASKS.pop(victim, None)
            worker = threading.Thread(target=self._run_plan,
                                      args=(job, options, task), daemon=True)
            worker.start()
        return self._plan_payload(dict(task), job)

    def _run_plan(self, job, options, task):
        def progress(done, total, current):
            with _PLAN_TASKS_LOCK:
                task["done"] = done
                task["total"] = total
                task["current"] = current

        try:
            plan = reduction_service.build_plan_cached(
                job, progress=progress,
                process_cap=self.cfg.get("plan_processes"), **options)
            result = self._plan_result(plan, job)
            with _PLAN_TASKS_LOCK:
                total = len(plan.reductions) + len(plan.skipped)
                task.update(state="done", done=total, total=total,
                            current="done", finished=now_iso(),
                            result=result)
        except Exception as exc:
            with _PLAN_TASKS_LOCK:
                task.update(state="error", error=str(exc),
                            finished=now_iso(), current="failed")

    def _plan_running(self, job_id, options):
        task, _ = self._plan_task(job_id, options)
        return bool(task and task.get("state") == "running")

    def _reduction_get(self, u):
        """Preview the reduced RC plan of a completed job (read-only)."""
        parts = u.path.strip("/").split("/")
        if len(parts) < 3:
            return self._send(404, {"error": "not found"})
        job_id = parts[2]
        job = self.mgr.get(job_id)
        if not job:
            return self._send(404, {"error": "job not found"})
        action = parts[3] if len(parts) > 3 else ""
        if action not in ("siblings", "plans", "plan") and not self.mgr.owns(job):
            return self._send(403, {"error": "historical jobs are read-only"})
        if job.get("status") != "done":
            return self._send(409, {"error": "RC reduction is available only for completed jobs"})
        if len(parts) > 3 and parts[3] == "siblings":
            return self._reduction_siblings(job)
        if len(parts) > 3 and parts[3] == "plans":
            if not self.mgr.owns(job):
                return self._send(403, {"error": "historical jobs are read-only"})
            if len(parts) > 4:
                try:
                    return self._send(200, reduction_service.plan_details(
                        job, parts[4]))
                except ToolError as exc:
                    return self._send(400, {"error": exc.message})
            return self._send(200, {"job_id": job.get("id"),
                                    "plans": self._plan_rows(job)})
        try:
            options = self._reduction_options(parse_qs(u.query))
            if len(parts) > 3 and parts[3] == "plan":
                return self._plan_status(job, options)
            plan = reduction_service.build_plan_cached(
                job, process_cap=self.cfg.get("plan_processes"), **options)
            return self._send(200, self._plan_result(plan, job))
        except ToolError as exc:
            return self._send(400, {"error": exc.message})
        except ValueError as exc:
            return self._send(400, {"error": str(exc)})
        except Exception as exc:
            return self._send(500, {"error": str(exc)})

    def _plan_rows(self, job):
        """Cached plans of one job plus the plans still running in memory."""
        rows = reduction_service.list_plan_caches(job)
        now = time.time()
        with _PLAN_TASKS_LOCK:
            tasks = [dict(item) for item in _PLAN_TASKS.values()
                     if item.get("job_id") == job.get("id")
                     and item.get("state") in ("running", "error")]
        for task in tasks:
            running = task.get("state") == "running"
            started_ts = task.get("started_ts") or 0
            rows.insert(0, {
                "file": "",
                "path": "",
                "size": None,
                "time": task.get("started") or "",
                "elapsed_sec": (now - started_ts) if running and started_ts else None,
                "state": "running" if running else "failed",
                "options": task.get("options") or {},
                "nets_reduced": task.get("done") or 0,
                "nets_in_dspf": task.get("total") or 0,
                "current": task.get("current") or "",
                "error": task.get("error") or "",
                "source": (job.get("outputs") or {}).get("netlist") or "",
                "source_bytes": reduction_service.source_dspf_size(job),
            })
        return rows

    def _reduction_siblings(self, job):
        """Completed jobs of the same cell that can use the same target library."""
        cell = job.get("cell") or (job.get("spec") or {}).get("cell") or ""
        tech = (job.get("spec") or {}).get("technology") or ""
        items = []
        seen = {}
        for other in self.mgr.list():
            if other.get("status") != "done":
                continue
            other_cell = other.get("cell") or (other.get("spec") or {}).get("cell") or ""
            other_tech = (other.get("spec") or {}).get("technology") or ""
            if other_cell != cell or other_tech != tech:
                continue
            try:
                parasitics.discover(other)
            except Exception:
                continue
            spec = other.get("spec") or {}
            item = {
                "id": other.get("id"),
                "corner": spec.get("corner"),
                "temp": spec.get("temp"),
                "cell": other_cell,
                "created": other.get("created"),
                "view": self._default_schematic_view(other),
            }
            key = (item["corner"], item["temp"])
            old = seen.get(key)
            if old is None or (item["created"] or "") > (old["created"] or ""):
                seen[key] = item
        items = list(seen.values())
        items.sort(key=lambda item: (item.get("corner") or "", item.get("temp") or 0))
        return self._send(200, {"cell": cell, "technology": tech, "jobs": items})

    def _run_generation(self, job_id, body, options=None):
        """Generate one reduced-RC DSPF view and return its JSON payload."""
        job = self.mgr.get(job_id)
        if not job:
            raise ToolError("job not found: %s" % job_id)
        if not self.mgr.owns(job):
            raise ToolError("historical jobs are read-only")
        if job.get("status") != "done":
            raise ToolError("job is not done: %s" % job_id)
        options = options or self._reduction_options(body)
        if self._plan_running(job_id, options):
            raise ToolError("plan generation is still running; wait for it to finish")
        view_name = (body.get("view_name") or "").strip() or None
        lib = (body.get("lib") or "").strip() or None
        cell = (body.get("cell") or "").strip() or None
        cdslib = (body.get("cdslib") or "").strip() or None
        plan = reduction_service.build_plan_cached(
            job, process_cap=self.cfg.get("plan_processes"), **options)
        task = Path(job.get("task_dir") or "")
        out = task / "reduction"
        reduction_service.write_artifacts(plan, out)
        result = reduction_schematic.create_rc_view(
            job, plan, self.cfg, view_name=view_name, lib=lib, cell=cell,
            cdslib=cdslib, source=out / "reduced.dspf",
            overwrite=bool(body.get("overwrite")))
        data = plan.as_dict()
        totals = data["totals"]
        self.mgr.update(job_id, rc_view=result["view"],
                        rc_view_path=result["path"],
                        rc_view_time=now_iso(),
                        rc_view_kind="dspf",
                        rc_view_topology={
                            "nets": totals["nets_reduced"],
                            "skipped": totals["nets_skipped"],
                            "r_branches": totals["r_branches"],
                            "cc_pairs": totals["cc_pairs"],
                        })
        cache = reduction_service.plan_cache_path(job, options)
        if cache and cache.is_file():
            reduction_service.mark_plan_applied(
                job, cache.name, result["view"], result["path"])
        view_dir = Path(result["path"])
        view_files = 0
        view_size = 0
        if view_dir.is_dir():
            for item in view_dir.rglob("*"):
                if item.is_file():
                    view_files += 1
                    view_size += item.stat().st_size
        return {
            "job_id": job_id,
            "view": result["view"],
            "path": result["path"],
            "master": result.get("master", ""),
            "netlist": result["netlist"],
            "log": result["log"],
            "view_kind": "dspf",
            "view_files": view_files,
            "view_size": view_size,
            "reduced_bytes": ((out / "reduced.dspf").stat().st_size
                              if (out / "reduced.dspf").is_file() else 0),
            "totals": totals,
            "artifacts": {
                "dir": str(out),
                "plan": str(out / "reduction.json"),
                "reduced_dspf": str(out / "reduced.dspf"),
                "csv": str(out / "reduction.csv"),
                "mapping": str(out / "mapping.csv"),
            },
        }

    def _reduction_generate(self, job_id, body):
        """Write reduction artifacts and create the reduced-RC DSPF view."""
        job = self.mgr.get(job_id)
        if not job:
            return self._send(404, {"error": "job not found"})
        if not self.mgr.owns(job):
            return self._send(403, {"error": "historical jobs are read-only"})
        if job.get("status") != "done":
            return self._send(409, {"error": "RC reduction is available only for completed jobs"})
        try:
            return self._send(200, self._run_generation(job_id, body))
        except ToolError as exc:
            return self._send(400, {"error": exc.message})
        except ValueError as exc:
            return self._send(400, {"error": str(exc)})
        except Exception as exc:
            return self._send(500, {"error": str(exc)})

    def _reduction_batch_generate(self, body):
        """Generate one reduced-RC DSPF view per corner for a list of jobs."""
        ids = body.get("job_ids") or []
        if isinstance(ids, str):
            ids = [item.strip() for item in ids.split(",") if item.strip()]
        if not ids:
            return self._send(400, {"error": "job_ids is required"})
        options = self._reduction_options(body)
        results = []
        for job_id in ids:
            # Each corner gets its own default sch_pex88_dspf_<corner>_p<temp>C view.
            item_body = dict(body)
            item_body.pop("view_name", None)
            try:
                payload = self._run_generation(job_id, item_body, options)
                results.append({"job_id": job_id, "ok": True,
                                "view": payload["view"], "path": payload["path"],
                                "totals": payload["totals"]})
            except Exception as exc:
                results.append({"job_id": job_id, "ok": False, "error": str(exc)})
        ok = sum(1 for item in results if item["ok"])
        return self._send(200, {"generated": ok, "failed": len(results) - ok,
                                "results": results})

    def do_GET(self):
        self._grant_cookie = False
        parsed = urlparse(self.path)
        if "token" in parse_qs(parsed.query):
            return self._send(400, {"error": "query-string tokens are not accepted"})
        if parsed.path == "/api/auth":
            return self._send(401, {"error": "use POST with X-PEX88-Token"})
        path = parsed.path
        if path in ("/", "/index.html"):
            return self._static("index.html")
        if path in ("/app.js", "/app-core.js", "/app-jobs.js", "/fmt.js",
                    "/viewmeta.js", "/window-state.js", "/style.css",
                    "/parasitics.js", "/parasitics.css", "/reduction.js",
                    "/reduction.css"):
            return self._static(path.lstrip("/"))
        if not self._authorized():
            return self._send(401, {"error": "unauthorized"})
        u = parsed
        if path == "/paras-window.html":
            return self._static("paras-window.html")
        if path.startswith("/docs/assets/"):
            name = path[len("/docs/assets/"):]
            if ("/" in name or ".." in name or not name.lower().endswith(
                    (".png", ".jpg", ".jpeg", ".svg", ".webp", ".gif"))):
                return self._send(404, "not found", "text/plain; charset=utf-8")
            return self._static("docs/assets/" + name)
        if path in ("/docs", "/docs/"):
            return self._static("docs.html")
        if path.startswith("/docs/") and "." not in path.rsplit("/", 1)[-1]:
            return self._static("docs.html")
        if path == "/api/docs":
            return self._send(200, docs_data.index())
        if path.startswith("/api/docs/"):
            doc_id = path.rsplit("/", 1)[-1]
            doc = docs_data.get(doc_id)
            if not doc:
                return self._send(404, {"error": "doc not found"})
            return self._send(200, doc)
        if path == "/api/browse":
            qs = parse_qs(u.query)
            raw = (qs.get("path", [""])[0] or os.path.expanduser("~")).strip()
            target = Path(raw).expanduser()
            if not target.is_absolute():
                return self._send(400, {"error": "Path must be absolute"})
            if not target.is_dir():
                return self._send(400, {"error": "Not a directory: %s" % target})
            entries = []
            try:
                for entry in os.scandir(str(target)):
                    name = entry.name
                    if name.startswith("."):
                        continue
                    try:
                        is_dir = entry.is_dir()
                        size = "" if is_dir else _size_text(entry.stat().st_size)
                    except OSError:
                        continue
                    entries.append({"name": name, "path": entry.path, "dir": is_dir,
                                    "lib": name.startswith("cds.lib"), "size": size})
            except PermissionError:
                return self._send(400, {"error": "Permission denied: %s" % target})
            entries.sort(key=lambda item: (not item["dir"], item["name"].lower()))
            parent = str(target.parent) if target.parent != target else ""
            return self._send(200, {"path": str(target), "parent": parent, "entries": entries})
        if path == "/api/memory":
            jobs = self.mgr.list()
            return self._send(200, {
                "rss_mb": _proc_rss_mb(os.getpid()),
                "guarded_restart": True,
                "pid": os.getpid(),
                "running_jobs": sum(1 for job in jobs
                                    if job.get("status") == "running"),
                "queued_jobs": sum(1 for job in jobs
                                   if job.get("status") in ("queued", "pending")),
                "version": __version__,
            })
        if path == "/api/config":
            kb_data, kb_path = kb.load_kb(self.cfg)
            return self._send(200, {
                "out_root": self.cfg["out_root"],
                "default_threads": self.cfg["default_threads"],
                "default_temp": self.cfg["default_temp"],
                "default_corner": self.cfg["default_corner"],
                "corners": CORNER_CHOICES,
                "corner_labels": CORNER_LABELS,
                "max_parallel": self.cfg["max_parallel"],
                "user": getpass.getuser(),
                "port": self.server.server_address[1],
                "running_version": __version__,
                "installed_version": installed_version(),
                "tool_root": str(TOOL_ROOT),
                "home": str(user_home()),
                "config_source": self.cfg.get("_config_source", ""),
                "kb_version": kb_data.get("version", 0),
                "kb_path": str(kb_path),
                "technologies": public_technologies(self.cfg),
                "default_technology": DEFAULT_TECHNOLOGY,
                "lvs_modes": list(LVS_VC_MODES),
                "lvs_labels": LVS_VC_LABELS,
                "lvs_last": self.cfg.get("lvs_last") or {},
                "last_technology": self.cfg.get("last_technology") or "",
                "form_last": self.cfg.get("form_last") or {},
            })
        if path == "/api/infer-tech":
            qs = parse_qs(u.query)
            lib = (qs.get("lib", [""])[0] or "").strip()
            cdslib = (qs.get("cdslib", [""])[0] or "").strip()
            tech_id, source = preflight.infer_technology(lib, cdslib)
            return self._send(200, {"technology": tech_id, "source": source,
                                    "lib": lib, "cdslib": cdslib})
        if path == "/api/jobs":
            return self._send(200, [_job_brief(job) for job in self.mgr.list()])
        if path.startswith("/api/jobs/"):
            parts = path.strip("/").split("/")
            if len(parts) == 3:
                job = self.mgr.get(parts[2])
                if not job:
                    return self._send(404, {"error": "job not found"})
                return self._send(200, job)
            if len(parts) == 4 and parts[3] in ("details", "steps", "totals", "log"):
                job = self.mgr.get(parts[2])
                if not job:
                    return self._send(404, {"error": "job not found"})
                if parts[3] == "details":
                    return self._send(200, build_details(
                        job, self.cfg, with_totals=False, with_log_stats=False))
                if parts[3] == "steps":
                    return self._send(200, step_log_stats(job, self.cfg))
                if parts[3] == "totals":
                    return self._send(200, job_totals(job))
                qs = parse_qs(u.query)
                offset = int(qs.get("offset", ["0"])[0] or 0)
                return self._send(200, self.mgr.log(parts[2], offset=offset))
        if path.startswith("/api/parasitics/"):
            return self._parasitics_get(u)
        if path.startswith("/api/reduction/"):
            return self._reduction_get(u)
        return self._send(404, {"error": "not found"})

    _POST_ROUTES = {
        "/api/auth": "_post_auth",
        "/api/restart": "_post_restart",
        "/api/prefs": "_post_prefs",
        "/api/lvs": "_post_lvs",
        "/api/detect": "_post_detect",
        "/api/extract": "_post_extract",
        "/api/export-cdl": "_post_export_cdl",
        "/api/run": "_post_run",
        "/api/xcell-check": "_post_xcell_check",
        "/api/reduction/batch/generate": "_post_reduction_batch",
    }

    _POST_ACTIONS = {
        ("reduction", "plan"): "_post_reduction_plan",
        ("reduction", "check-view"): "_post_reduction_check_view",
        ("reduction", "generate"): "_post_reduction_generate",
        ("jobs", "cancel"): "_post_job_cancel",
        ("jobs", "open-folder"): "_post_job_open_folder",
        ("jobs", "create-view"): "_post_job_create_view",
        ("jobs", "check-view"): "_post_job_check_view",
    }

    def _post_handler(self, path):
        """Resolve a POST path to (handler method, path)."""
        name = self._POST_ROUTES.get(path)
        if name:
            return getattr(self, name), path
        parts = path.strip("/").split("/")
        if len(parts) == 4 and parts[0] == "api":
            name = self._POST_ACTIONS.get((parts[1], parts[3]))
            if name:
                return getattr(self, name), path
        if (len(parts) == 5 and parts[0] == "api" and parts[1] == "reduction"
                and parts[3] == "plans" and parts[4] == "delete"):
            return self._post_reduction_plan_delete, path
        return None, path

    def do_POST(self):
        self._grant_cookie = False
        parsed = urlparse(self.path)
        if "token" in parse_qs(parsed.query):
            return self._send(400, {"error": "query-string tokens are not accepted"})
        if not self._authorized():
            return self._send(401, "PEX88: unauthorized. Open the URL printed by: pex88 url\n",
                              "text/plain; charset=utf-8")
        path = urlparse(self.path).path
        try:
            body = self._json_body()
            handler, handler_path = self._post_handler(path)
            if handler is None:
                return self._send(404, {"error": "not found"})
            # Simple routes take (body); path-based actions take (path, body).
            if path in self._POST_ROUTES:
                return handler(body)
            return handler(handler_path, body)
        except (ToolError, ValueError) as e:
            return self._send(400, {"error": str(e)})
        except Exception as e:
            return self._send(500, {"error": str(e)})

    def _post_auth(self, body):
        supplied = self.headers.get("X-PEX88-Token", "")
        token = getattr(self.server, "token", "") or ""
        if not token or not supplied or not hmac.compare_digest(supplied, token):
            return self._send(401, {"error": "unauthorized"})
        self._grant_cookie = True
        return self._send(200, {"authenticated": True})

    def _post_restart(self, body):
        """Restart the web service only when its worker queue is idle."""
        allowed, running, queued = self.mgr.reserve_restart()
        if not allowed:
            return self._send(409, {"error": "Restart blocked by active jobs or a pending restart",
                                    "running_jobs": running, "queued_jobs": queued})
        launcher_root = TOOL_ROOT.parent / "current"
        exe = (launcher_root if launcher_root.is_dir() else TOOL_ROOT) / "bin" / "pex88"
        env = os.environ.copy()
        env["PEX88_RESTART_PORT"] = str(self.server.server_address[1])
        if self.cfg.get("_config_source"):
            env["PEX88_CONFIG"] = str(Path(self.cfg["_config_source"]).resolve())
        try:
            if not exe.is_file():
                self.mgr.release_restart()
                return self._send(500, {"error": "launcher not found: %s" % exe})
            proc = subprocess.Popen(
                ["/bin/sh", "-c", 'sleep 1; exec "$0" restart --restart-parent "$1"',
                 str(exe), str(os.getpid())],
                stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL,
                stderr=subprocess.DEVNULL, start_new_session=True,
                env=env)
        except OSError:
            self.mgr.release_restart()
            raise
        # If the launcher exits without replacing this process, reopen admission.
        def release_on_exit():
            proc.wait()
            self.mgr.release_restart()

        threading.Thread(target=release_on_exit, daemon=True).start()
        return self._send(200, {"ok": True, "running_jobs": running,
                                "queued_jobs": queued})

    def _post_prefs(self, body):
        tech_id = (body.get("technology") or DEFAULT_TECHNOLOGY).strip()
        tech = technology(self.cfg, tech_id)
        if tech and not profile.is_allowed(self.cfg, tech_id):
            return self._send(403, {"error": "technology %r is not "
                                      "enabled for this account" % tech_id})
        if not tech:
            return self._send(400, {"error": "Unknown technology: %s" % tech_id})
        settings = {}
        fmt = (body.get("format") or "").strip().lower()
        if fmt:
            if fmt not in [item["id"] for item in tech["formats"]]:
                return self._send(400, {"error": "%s does not support format %s" %
                                        (tech["label"], fmt)})
            settings["format"] = fmt
        level = (body.get("level") or "").strip().lower()
        if level:
            if level not in [item["id"] for item in tech["levels"]]:
                return self._send(400, {"error": "%s does not support level %s" %
                                        (tech["label"], level)})
            settings["level"] = level
        threads = body.get("threads")
        if threads not in (None, ""):
            try:
                settings["threads"] = temperature.resolve_threads(threads, tech["default_threads"])
            except temperature.ParameterError as exc:
                return self._send(400, {"error": str(exc)})
        temp = body.get("temp")
        if temp not in (None, ""):
            try:
                settings["temp"] = temperature.resolve_temperature(temp, tech.get("default_temp"))
            except temperature.ParameterError as exc:
                return self._send(400, {"error": str(exc)})
        auto = body.get("auto_plan")
        if auto is not None:
            if not isinstance(auto, bool):
                return self._send(400, {"error": "auto_plan must be boolean"})
            settings["auto_plan"] = auto
        for key in ("cell", "lib", "cdslib"):
            value = body.get(key)
            if isinstance(value, str) and value.strip():
                settings[key] = value.strip()[:4096]
        remember = bool(body.get("remember_technology"))
        save_form_prefs(tech_id, settings, remember)
        if remember:
            self.cfg["last_technology"] = tech_id
        entry = self.cfg.setdefault("form_last", {}).setdefault(tech_id, {})
        entry.update(settings)
        return self._send(200, {"technology": tech_id, "saved": settings,
                                "last_technology": self.cfg.get("last_technology"),
                                "form_last": self.cfg.get("form_last")})

    def _post_lvs(self, body):
        tech_id = (body.get("technology") or DEFAULT_TECHNOLOGY).strip()
        tech = technology(self.cfg, tech_id)
        if tech and not profile.is_allowed(self.cfg, tech_id):
            return self._send(403, {"error": "technology %r is not "
                                      "enabled for this account" % tech_id})
        if not tech:
            return self._send(400, {"error": "Unknown technology: %s" % tech_id})
        settings = body.get("lvs") or body
        mode = (settings.get("virtual_connect") or "").strip()
        if mode not in LVS_VC_MODES:
            return self._send(400, {"error": "virtual_connect must be one of %s" %
                                    ", ".join(LVS_VC_MODES)})
        raw = settings.get("lvs_filter")
        if isinstance(raw, str):
            raw = [part.strip() for part in re.split(r"[,;]+", raw)]
        raw = [part for part in (raw or []) if part]
        bad = [part for part in raw
               if not isinstance(part, str)
               or not re.fullmatch(r"[A-Za-z0-9_.]+ OPEN", part.strip())]
        if bad:
            return self._send(400, {"error": "lvs_filter entries must look like "
                                             "'egncap OPEN'"})
        filters = clean_lvs_filter(raw)
        stored = {"virtual_connect": mode, "lvs_filter": filters}
        save_lvs_settings(tech_id, stored)
        self.cfg.setdefault("lvs_last", {})[tech_id] = stored
        return self._send(200, {"technology": tech_id, "virtual_connect": mode,
                                "lvs_filter": filters, "saved": True})

    def _post_detect(self, body):
        cdl = body.get("cdl") or ""
        if not cdl:
            return self._send(400, {"error": "Missing cdl path"})
        sub = parse_subckt(cdl, body.get("cell"))
        if not sub:
            return self._send(400, {"error": ".SUBCKT not found in CDL"})
        info = detect_power_info(sub["pins"], self.cfg)
        return self._send(200, {
            "cell": sub["name"],
            "pins": sub["pins"],
            "power_nets": info["nets"],
            "power_candidates": info["candidates"],
            "power_suspects": [c for c in info["candidates"] if c["suspect"]],
        })

    def _post_extract(self, body):
        cell = (body.get("cell") or "").strip()
        lib = (body.get("lib") or "").strip()
        cdslib = (body.get("cdslib") or self.cfg.get("cdslib") or "").strip()
        if not cell:
            return self._send(400, {"error": "Missing cell name"})
        if not lib:
            return self._send(400, {"error": "Missing library name"})
        if not cdslib:
            return self._send(400, {"error": "Missing cds.lib path"})
        tech_id = (body.get("technology") or DEFAULT_TECHNOLOGY).strip()
        tech = technology(self.cfg, tech_id)
        if tech and not profile.is_allowed(self.cfg, tech_id):
            return self._send(403, {"error": "technology %r is not "
                                      "enabled for this account" % tech_id})
        if not tech:
            return self._send(400, {"error": "Unknown technology: %s" % tech_id})
        layer_map = (tech.get("settings") or {}).get("layer_map") or self.cfg["layer_map"]
        errors = preflight.check({
            "technology": tech_id, "mode": "lib", "cell": cell, "lib": lib,
            "view": body.get("view") or "layout",
            "cdl_view": body.get("cdl_view") or "schematic",
            "cdslib": cdslib}, self.cfg)
        if errors:
            return self._send(400, {"error": "Preflight: " + "; ".join(errors)})
        out_root = (body.get("out_root") or tech["out_root"]).strip()
        task = new_task_dir(out_root, cell)
        task, gds, cdl = export_lib(
            task, cell, lib,
            (body.get("view") or "layout").strip(),
            (body.get("cdl_view") or "schematic").strip(),
            cdslib, layer_map)
        return self._send(200, {
            "task_dir": str(task),
            "cell": cell,
            "gds": str(gds),
            "cdl": str(cdl),
        })

    def _post_export_cdl(self, body):
        cell = (body.get("cell") or "").strip()
        lib = (body.get("lib") or "").strip()
        cdslib = (body.get("cdslib") or self.cfg.get("cdslib") or "").strip()
        if not cell:
            return self._send(400, {"error": "Missing cell name"})
        if not lib:
            return self._send(400, {"error": "Missing library name"})
        if not cdslib:
            return self._send(400, {"error": "Missing cds.lib path"})
        tech_id = (body.get("technology") or DEFAULT_TECHNOLOGY).strip()
        errors = preflight.check({
            "technology": tech_id, "mode": "lib", "cell": cell, "lib": lib,
            "view": body.get("view") or "layout",
            "cdl_view": body.get("cdl_view") or "schematic",
            "cdslib": cdslib}, self.cfg)
        if errors:
            return self._send(400, {"error": "Preflight: " + "; ".join(errors)})
        out_root = (body.get("out_root") or self.cfg["out_root"]).strip()
        task = new_task_dir(out_root, cell)
        cdl = task / "in" / ("%s.cdl" % cell)
        export_cdl(cell, lib, (body.get("cdl_view") or "schematic").strip(),
                   cdslib, cdl, task / "logs" / "export_cdl.log",
                   task / "logs" / "si_run")
        sub = parse_subckt(cdl, cell)
        if not sub:
            return self._send(400, {"error": ".SUBCKT not found in exported CDL"})
        info = detect_power_info(sub["pins"], self.cfg)
        return self._send(200, {
            "task_dir": str(task),
            "cdl": str(cdl),
            "cell": sub["name"],
            "pins": sub["pins"],
            "power_nets": info["nets"],
            "power_candidates": info["candidates"],
            "power_suspects": [c for c in info["candidates"] if c["suspect"]],
        })

    def _post_xcell_check(self, body):
        """Preflight: report xcell-listed devices before a transistor job starts."""
        tech_id = (body.get("technology") or DEFAULT_TECHNOLOGY).strip()
        tech = technology(self.cfg, tech_id)
        if tech and not profile.is_allowed(self.cfg, tech_id):
            return self._send(403, {"error": "technology %r is not enabled for this account" % tech_id})
        if not tech or not tech.get("enabled"):
            return self._send(400, {"error": "Unknown or disabled technology: %s" % tech_id})
        level = (body.get("level") or tech["default_level"]).strip().lower()
        hits = {}
        cdl = (body.get("cdl") or "").strip()
        if level != "gate" and tech_id in ("t28", "t12") and cdl:
            from .backends.calibre import xcell_hits_for
            hits = xcell_hits_for(tech, cdl)
        return self._send(200, {"hits": hits, "level": level})

    def _post_run(self, body):
        tech_id = (body.get("technology") or DEFAULT_TECHNOLOGY).strip()
        tech = technology(self.cfg, tech_id)
        if tech and not profile.is_allowed(self.cfg, tech_id):
            return self._send(403, {"error": "technology %r is not "
                                      "enabled for this account" % tech_id})
        if not tech or not tech.get("enabled"):
            return self._send(400, {"error": "Unknown or disabled technology: %s" % tech_id})
        formats = [item["id"] for item in tech.get("formats", [])]
        levels = [item["id"] for item in tech.get("levels", [])]
        fmt = (body.get("format") or tech["default_format"]).strip().lower()
        level = (body.get("level") or tech["default_level"]).strip().lower()
        if fmt not in formats:
            return self._send(400, {"error": "%s does not support format %s" % (tech["label"], fmt)})
        if level not in levels:
            return self._send(400, {"error": "%s does not support level %s" % (tech["label"], level)})
        spec = {
            "technology": tech_id,
            "format": fmt,
            "level": level,
            "out_root": (body.get("out_root") or tech["out_root"]).strip(),
            "mode": body.get("mode") or "file",
            "cell": (body.get("cell") or "").strip(),
            "gds": (body.get("gds") or "").strip(),
            "cdl": (body.get("cdl") or "").strip(),
            "lib": (body.get("lib") or "").strip(),
            "view": (body.get("view") or "layout").strip(),
            "cdl_view": (body.get("cdl_view") or "schematic").strip(),
            "cdslib": (body.get("cdslib") or "").strip(),
            "task_dir": (body.get("task_dir") or "").strip(),
            "power_nets": (body.get("power_nets") or "").strip(),
            "lvs_filter": body.get("lvs_filter") or [],
            "xcell": (body.get("xcell") or "").strip(),
            "hcell": (body.get("hcell") or "").strip(),
            "xcell_ack": (body.get("xcell_ack") or "").strip(),
            "corner": body.get("corner"),
            "temp": body.get("temp"),
            "threads": body.get("threads"),
            # Only a DSPF job has a netlist the RC reducer can read; other
            # formats ignore the switch even if the client sends it.
            "auto_schrc_plan": bool(body.get("auto_schrc_plan")) and fmt == "dspf",
        }
        spec["corner"] = spec["corner"] or tech["default_corner"]
        if spec["corner"] not in (tech.get("corners") or [spec["corner"]]):
            return self._send(400, {"error": "%s does not support corner %s (allowed: %s)" % (
                tech["label"], spec["corner"], ", ".join(tech.get("corners") or []))})
        lvs_mode = ((body.get("lvs") or {}).get("virtual_connect") or "").strip()
        if not lvs_mode:
            lvs_mode = lvs_settings(self.cfg, tech_id)["virtual_connect"]
        if lvs_mode not in LVS_VC_MODES:
            return self._send(400, {"error": "virtual_connect must be one of %s" %
                                    ", ".join(LVS_VC_MODES)})
        spec["lvs"] = {"virtual_connect": lvs_mode}
        try:
            spec["threads"] = temperature.resolve_threads(
                spec["threads"], tech["default_threads"])
            spec["temp"] = (None if spec["temp"] in (None, "") and
                             not tech.get("show_temperature") else
                             temperature.resolve_temperature(
                                 spec["temp"], tech.get("default_temp")))
        except temperature.ParameterError as exc:
            return self._send(400, {"error": str(exc)})
        if not spec["cell"]:
            return self._send(400, {"error": "Missing cell name"})
        if spec["mode"] == "file" and (not spec["gds"] or not spec["cdl"]):
            return self._send(400, {"error": "File mode requires GDS and CDL"})
        if spec["mode"] == "lib" and (not spec["lib"] or not spec["cdslib"]):
            return self._send(400, {"error": "Library mode requires library and cds.lib"})
        errors = preflight.check(spec, self.cfg)
        if errors:
            return self._send(400, {"error": "Preflight: " + "; ".join(errors)})
        job = self.mgr.new_job(spec)
        stored = dict(spec["lvs"])
        stored["lvs_filter"] = clean_lvs_filter(spec.get("lvs_filter"))
        save_lvs_settings(tech_id, stored)
        self.cfg.setdefault("lvs_last", {})[tech_id] = stored
        return self._send(200, job)

    def _post_reduction_batch(self, body):
        return self._reduction_batch_generate(body)

    def _post_reduction_plan(self, path, body):
        parts = path.strip("/").split("/")
        if len(parts) == 4:
            job = self.mgr.get(parts[2])
            if not job:
                return self._send(404, {"error": "job not found"})
            if not self.mgr.owns(job):
                return self._send(403, {"error": "historical jobs are read-only"})
            if job.get("status") != "done":
                return self._send(409, {
                    "error": "RC reduction is available only for completed jobs"})
            options = self._reduction_options(body)
            plan = self._start_plan(job, options, retry=bool((body or {}).get("retry")))
            spec = job.get("spec") or {}
            plan["job_meta"] = {"technology": spec.get("technology"),
                                "corner": spec.get("corner"),
                                "temp": spec.get("temp"),
                                "cell": spec.get("cell")}
            return self._send(200, plan)

    def _post_reduction_plan_delete(self, path, body):
        parts = path.strip("/").split("/")
        if len(parts) != 5:
            return self._send(404, {"error": "not found"})
        job = self.mgr.get(parts[2])
        if not job:
            return self._send(404, {"error": "job not found"})
        if not self.mgr.owns(job):
            return self._send(403, {"error": "historical jobs are read-only"})
        name = (body or {}).get("file")
        options = next((row.get("options") for row
                        in reduction_service.list_plan_caches(job)
                        if row.get("file") == name), None)
        try:
            removed = reduction_service.delete_plan_cache(job, name)
        except ToolError as exc:
            return self._send(400, {"error": exc.message})
        if options:
            # Drop the finished in-memory task too; otherwise the next
            # Generate plan would return its stale "done" result without
            # writing a new cache file.
            key = self._options_key(job.get("id") or "", options)
            with _PLAN_TASKS_LOCK:
                _PLAN_TASKS.pop(key, None)
        return self._send(200, {"deleted": removed.name,
                                "plans": self._plan_rows(job)})

    def _post_reduction_check_view(self, path, body):
        parts = path.strip("/").split("/")
        if len(parts) == 4:
            job = self.mgr.get(parts[2])
            if not job:
                return self._send(404, {"error": "job not found"})
            if not self.mgr.owns(job):
                return self._send(403, {"error": "historical jobs are read-only"})
            if job.get("status") != "done":
                return self._send(409, {
                    "error": "RC reduction is available only for completed jobs"})
            options = self._reduction_options(body)
            return self._send(200, reduction_schematic.inspect_rc_view(
                job, cfg=self.cfg,
                view_name=(body.get("view_name") or "").strip() or None,
                lib=(body.get("lib") or "").strip() or None,
                cell=(body.get("cell") or "").strip() or None,
                cdslib=(body.get("cdslib") or "").strip() or None,
                algorithm=options.get("algorithm"),
                ground_mode=options.get("ground_mode"),
                kcc=options.get("kcc"),
                max_nodes=options.get("max_nodes"),
                max_r_error=options.get("max_r_error")))

    def _post_reduction_generate(self, path, body):
        parts = path.strip("/").split("/")
        if len(parts) == 4:
            return self._reduction_generate(parts[2], body)

    def _post_job_cancel(self, path, body):
        parts = path.strip("/").split("/")
        if len(parts) == 4:
            ok = self.mgr.cancel(parts[2])
            return self._send(200, {"cancelled": ok})

    def _post_job_open_folder(self, path, body):
        parts = path.strip("/").split("/")
        if len(parts) == 4:
            job = self.mgr.get(parts[2])
            if not job:
                return self._send(404, {"error": "job not found"})
            if not self.mgr.owns(job):
                return self._send(403, {"error": "historical jobs are read-only"})
            task_text = job.get("task_dir") or ""
            task = Path(task_text)
            if not task_text or not task.is_dir():
                return self._send(400, {"error": "Task directory is not available yet"})
            env = os.environ.copy()
            display = env.get("DISPLAY") or ""
            if not display:
                # The service usually starts over SSH without DISPLAY.
                # Fall back to this account's VNC socket and xauth file.
                display = _user_display()
                if display:
                    env["DISPLAY"] = display
                    xauth = Path.home() / ".Xauthority"
                    if xauth.is_file() and not env.get("XAUTHORITY"):
                        env["XAUTHORITY"] = str(xauth)
            if not display:
                return self._send(400, {
                    "error": "No X display found for this account; open it manually: %s" % task})
            opener = shutil.which("xdg-open") or shutil.which("nautilus")
            if not opener:
                return self._send(400, {"error": "xdg-open / nautilus not found on this host"})
            cmd = [opener]
            if os.path.basename(opener) == "nautilus":
                cmd.append("--no-desktop")
            cmd.append(str(task))
            subprocess.Popen(cmd, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
                             start_new_session=True, env=env)
            return self._send(200, {"opened": True, "path": str(task), "display": display})

    def _post_job_create_view(self, path, body):
        parts = path.strip("/").split("/")
        if len(parts) == 4:
            job = self.mgr.get(parts[2])
            if not job:
                return self._send(404, {"error": "job not found"})
            if not self.mgr.owns(job):
                return self._send(403, {"error": "historical jobs are read-only"})
            if job.get("status") != "done":
                return self._send(400, {"error": "Only completed jobs can create a view"})
            result = views.create(job, self.cfg, body)
            if result.get("exists") and not result.get("created"):
                return self._send(400, {
                    "error": "View %s/%s already exists" % (result["lib"], result["view_name"]),
                    "exists": True,
                    "view_path": result["view_path"],
                })
            self.mgr.update(parts[2],
                            postsim_view=result["view_name"],
                            postsim_view_path=result["view_path"],
                            postsim_view_type=result["view_type"],
                            postsim_view_created=result.get("created"))
            return self._send(200, result)

    def _post_job_check_view(self, path, body):
        parts = path.strip("/").split("/")
        if len(parts) == 4:
            job = self.mgr.get(parts[2])
            if not job:
                return self._send(404, {"error": "job not found"})
            if not self.mgr.owns(job):
                return self._send(403, {"error": "historical jobs are read-only"})
            result = views.inspect(job, self.cfg, body)
            return self._send(200, result)



def _auto_plan_once(mgr, process_cap=None, stop=None):
    """Run eligible plans synchronously, keeping each lease until completion."""
    for job in mgr.list():
        if stop is not None and stop.is_set():
            return
        if auto_plan.pending(mgr, job):
            if not mgr.begin_background_work():
                return
            try:
                auto_plan.run(mgr, job["id"], process_cap=process_cap)
            except Exception as exc:
                warn("automatic plan state update failed for %s: %s", job["id"], exc)
            finally:
                mgr.end_background_work()


def _auto_plan_loop(mgr, process_cap, stop):
    while not stop.wait(2.0):
        try:
            _auto_plan_once(mgr, process_cap, stop)
        except Exception as exc:
            warn("automatic plan scan failed: %s", exc)


def serve(cfg, host="127.0.0.1", port=8765, open_browser=False):
    mgr = JobManager(cfg, start_workers=True)
    httpd = ThreadingHTTPServer((host, int(port)), Handler)
    httpd.manager = mgr
    httpd.cfg = cfg
    httpd.token = ensure_token(cfg)
    auto_stop = threading.Event()
    threading.Thread(target=_auto_plan_loop,
                     args=(mgr, cfg.get("plan_processes"), auto_stop),
                     name="pex88-auto-plan", daemon=True).start()
    url = "http://%s:%s/" % (host, port)
    print("PEX88 Web UI: %s" % url)
    print("Token URL   : run `pex88 url` (token file: %s)" % token_path(cfg))
    print("Press Ctrl+C to stop")
    if open_browser:
        try:
            webbrowser.open(url)
        except Exception:
            pass
    try:
        httpd.serve_forever()
    except KeyboardInterrupt:
        print("\nStopped")
    finally:
        auto_stop.set()
        httpd.server_close()
