"""Create post-sim views in a Virtuoso library from a finished PEX job.

View names follow ``pex88_<viewType>_<level>_<corner>_p<temp>C``:

* Every technology labels the level.  GF45 has a single level
  (transistor, written ``tran``): ``pex88_dspf_tran_nominal_p27C``.
* Calibre technologies use the same layout:
  ``pex88_dspf_tran_nominal_p27C``, ``pex88_calibre_gate_nominal_p27C``.

DSPF and SPECTRE views are Virtuoso *text* views: a directory holding the
extracted netlist plus a ``master.tag`` that points at it.  CALIBREVIEW is a
real CalibreView: ``fdiBA`` reads the RVE netlist and the PDK cellmap and
writes an OpenAccess schematic view (``sch.oa``).  T28 and GF22 ship a
Calibre-format cellmap; T12 ships a TSMC iCellmap YAML, which is converted
to the Calibre form in the staging directory before fdiBA runs.
"""

import os
import re
import shutil
import subprocess
import uuid
from pathlib import Path

from . import cellmap, paths, technologies, viewmeta
from .export import resolved_cdslib
from .parallel_lock import lock_for_path
from .util import ToolError, now_iso

MASTER_TAG = "-- Master.tag File, Rev:1.0\n%s\n"

VIEW_TYPES = {"dspf": "dspf", "spectre": "spectre", "calibreview": "calibre"}
VIEW_FILES = {"dspf": "design.dspf", "spectre": "netlist", "calibre": "sch.oa"}
# A same-target writer may be running the one-hour fdiBA conversion.
VIEW_LOCK_TIMEOUT = 3660.0
LEVEL_TAGS = {"gate": "gate", "transistor": "tran"}


def _safe(text, default="nominal"):
    text = re.sub(r"[^A-Za-z0-9_]+", "_", str(text or "")).strip("_")
    return text or default


RC_ALGORITHM_CODES = {
    "auto": "a", "star": "s", "tree": "t", "kstar": "k", "ticer_sparse": "x",
}
RC_GROUND_CODES = {"rc": "rc", "rc_sparse": "rs", "ideal": "id"}


_BUILTIN_CAPS = {item["id"]: technologies.capabilities(item)
                 for item in technologies.TECHNOLOGIES}


def default_rc_view_name(tech_id, level=None, corner=None, temp=27,
                         algorithm="auto", ground_mode="rc", kcc=3,
                         precision="moderate"):
    """Build the view name for a reduced-RC (back-annotated) DSPF view.

    Format: ``pex88_schrc_<algorithm>_<ground>_k<kcc>_<post-view>``, for
    example ``pex88_schrc_a_rc_k3_dspf_tran_nominal_p27C``.  The reduction
    setup comes first, the post-view setup second; every tag is written even
    when it holds the default value, so two different setups can never share
    one view name.
    """
    alg = RC_ALGORITHM_CODES.get(str(algorithm or "auto").lower(), "a")
    gnd = RC_GROUND_CODES.get(str(ground_mode or "rc").lower(), "rc")
    # Non-default precision changes the netlist, so it must not share a view
    # name with moderate.  The default preset keeps the historical name.
    pre = {"conservative": "c", "liberal": "l"}.get(
        str(precision or "moderate").lower())
    try:
        k = int(kcc)
    except (TypeError, ValueError):
        k = 3
    post = default_view_name(tech_id, "dspf", level, corner, temp)
    if post.startswith("pex88_"):
        post = post[len("pex88_"):]
    head = "pex88_schrc_" + (pre + "_" if pre else "")
    return head + "%s_%s_k%d_%s" % (alg, gnd, k, post)


def _temp(value):
    try:
        return int(float(value))
    except (TypeError, ValueError):
        return 27


def default_view_name(tech_id, fmt, level=None, corner=None, temp=27, caps=None):
    """Build the view name for one job spec.

    The level and corner are always part of the name, so a multi-corner or
    multi-level sweep does not overwrite one view with the next. GF45 has a
    single level (transistor); it is labelled ``tran`` exactly like the
    Calibre technologies, and older GF45 specs without a level default to it.
    """
    parts = ["pex88", VIEW_TYPES.get(fmt, fmt)]
    # Every technology writes its level tag; all four default to transistor,
    # so an old spec without a level still gets the "tran" tag.
    if not level:
        level = "transistor"
    tag = LEVEL_TAGS.get(level or "")
    if tag:
        parts.append(tag)
    parts.append(_safe(corner, "nominal"))
    t = _temp(temp)
    parts.append(("%s%dC" % ("n" if t < 0 else "p", abs(t))))
    return "_".join(parts)


def _expand(path, base=None):
    import os

    text = os.path.expandvars(os.path.expanduser(str(path)))
    p = Path(text)
    if not p.is_absolute() and base is not None:
        p = Path(base) / p
    return p.resolve()


def resolve_lib_path(cdslib, lib, depth=0):
    """Find the library directory for lib, following DEFINE/INCLUDE in cds.lib."""
    p = _expand(cdslib)
    if not p.is_file():
        raise ToolError("cds.lib not found: %s" % p)
    for raw in p.read_text(encoding="utf-8", errors="replace").splitlines():
        line = raw.strip()
        if not line or line.startswith(("#", "//")):
            continue
        parts = line.split()
        head = parts[0].upper()
        if head == "DEFINE" and len(parts) >= 3 and parts[1] == lib:
            return _expand(parts[2], p.parent)
        if head == "INCLUDE" and len(parts) >= 2 and depth < 5:
            sub = _expand(parts[1], p.parent)
            if sub.is_file():
                try:
                    return resolve_lib_path(sub, lib, depth + 1)
                except ToolError:
                    continue
    raise ToolError("Library %s is not defined in %s" % (lib, p))


def _join_continuations(lines):
    """Join SPICE ``+`` continuation lines so a header parses as one line."""
    merged = []
    for line in lines:
        if line.lstrip().startswith("+") and merged:
            merged[-1] = merged[-1].rstrip() + " " + line.lstrip()[1:].strip()
        else:
            merged.append(line)
    return merged


def _cdl_ports(job, cell):
    """Return the port order of the exported CDL's top-level .SUBCKT."""
    spec = job.get("spec") or {}
    task = Path(job.get("task_dir") or "")
    candidates = []
    cdl = (spec.get("cdl") or "").strip()
    if cdl:
        candidates.append(Path(cdl))
    if str(task):
        candidates.append(task / "in" / ("%s.cdl" % cell))
    for path in candidates:
        if not path.is_file():
            continue
        try:
            text = path.read_text(encoding="utf-8", errors="replace")
        except OSError:
            continue
        for line in _join_continuations(text.splitlines()):
            parts = line.strip().split()
            if (len(parts) >= 3 and parts[0].upper() == ".SUBCKT"
                    and parts[1].lower() == cell.lower()):
                return parts[2:]
    return []


def _subckt_parts(lines, idx):
    """Join a SPICE .subckt statement and its ``+`` continuation lines."""
    parts = lines[idx].strip().split()
    end = idx + 1
    while end < len(lines) and lines[end].lstrip().startswith("+"):
        parts.extend(lines[end].lstrip()[1:].split())
        end += 1
    return parts, end


def _rewrite_dspf_ports(text, cell, cdl_ports):
    """Return (new_text, dspf_ports, changed) with .subckt reordered to CDL.

    The DSPF body refers to ports by name, so only the top-level .subckt line
    changes.  Calibre may wrap a long port list with ``+`` continuation lines;
    join them first, then rewrite the whole statement as one line.  A different
    port set is refused: reordering cannot repair missing or extra pins, and
    silently proceeding would produce a wrong netlist.
    """
    lines = text.splitlines()
    for idx, line in enumerate(lines):
        parts = line.strip().split()
        if len(parts) < 3 or parts[0].lower() != ".subckt":
            continue
        if parts[1].lower() != cell.lower():
            continue
        parts, end = _subckt_parts(lines, idx)
        dspf_ports = parts[2:]
        if set(dspf_ports) != set(cdl_ports):
            missing = sorted(set(cdl_ports) - set(dspf_ports))
            extra = sorted(set(dspf_ports) - set(cdl_ports))
            raise ToolError(
                "DSPF/CDL port set mismatch for %s: missing=%s extra=%s"
                % (cell, missing, extra))
        if dspf_ports == cdl_ports and end == idx + 1:
            return text, dspf_ports, False
        indent = line[:len(line) - len(line.lstrip())]
        block = [indent + ".subckt %s %s" % (cell, " ".join(cdl_ports))]
        lines = lines[:idx] + block + lines[end:]
        return "\n".join(lines) + "\n", dspf_ports, True
    raise ToolError("DSPF has no .subckt for cell %s" % cell)


def _rewrite_spectre_ports(text, cell, cdl_ports):
    """Return (new_text, source_ports, changed) with Spectre subckt in CDL order.

    Calibre writes ``subckt cell ( VDD VSS Y A )`` while the schematic symbol
    uses ``A VDD VSS Y``.  ADE connects by position, so the header must match.
    """
    lines = text.splitlines()
    for idx, line in enumerate(lines):
        parts = line.strip().split()
        if len(parts) < 2 or parts[0].lower().lstrip(".") != "subckt":
            continue
        if parts[1].lower() != cell.lower():
            continue
        tokens = parts[2:]
        paren = bool(tokens) and tokens[0].startswith("(")
        if tokens:
            tokens[0] = tokens[0].lstrip("(")
            tokens[-1] = tokens[-1].rstrip(")")
        ports = [t for t in tokens if t]
        if set(ports) != set(cdl_ports):
            missing = sorted(set(cdl_ports) - set(ports))
            extra = sorted(set(ports) - set(cdl_ports))
            raise ToolError(
                "SPECTRE/CDL port set mismatch for %s: missing=%s extra=%s"
                % (cell, missing, extra))
        if ports == cdl_ports:
            return text, ports, False
        indent = line[:len(line) - len(line.lstrip())]
        head = parts[0]
        if paren:
            lines[idx] = indent + "%s %s ( %s )" % (head, cell, " ".join(cdl_ports))
        else:
            lines[idx] = indent + "%s %s %s" % (head, cell, " ".join(cdl_ports))
        return "\n".join(lines) + "\n", ports, True
    raise ToolError("SPECTRE netlist has no subckt for cell %s" % cell)


def _source_file(job, tech_id, fmt):
    spec = job.get("spec") or {}
    task = Path(job.get("task_dir") or "")
    if not str(task) or not task.is_dir():
        raise ToolError("Task directory is not available")
    cell = job.get("cell") or spec.get("cell") or ""
    caps = _BUILTIN_CAPS.get(tech_id) or {}
    ext = caps.get("netlist_ext") or fmt
    candidates = []
    recorded = (job.get("outputs") or {}).get("netlist")
    if recorded:
        candidates.append(Path(recorded))
    candidates.append(paths.netlist(task, cell, ext))
    candidates.append(task / ("%s.%s" % (cell, ext)))
    for path in candidates:
        if path.suffix.lstrip(".").lower() == ext.lower() and path.is_file():
            return cell, path
    raise ToolError("No %s netlist found for this job: %s" % (fmt.upper(), candidates[-1]))


def inspect(job, cfg, body=None, *, target_only=False):
    """Return whether the target view exists, with its master file details."""
    body = body or {}
    spec = job.get("spec") or {}
    tech_id = spec.get("technology") or cfg.get("default_technology") or "gf45"
    fmt = (spec.get("format") or "dspf").lower()
    if fmt not in VIEW_TYPES:
        raise ToolError("View creation is not defined for format %s" % fmt)
    if fmt == "calibreview":
        settings = (technologies.technology(cfg, tech_id) or {}).get("settings") or {}
        if not settings.get("calview_cellmap") and not settings.get("calview_icellmap"):
            raise ToolError("%s has no Calibre cellmap; use DSPF or SPECTRE" % tech_id.upper())
    cell, source = _source_file(job, tech_id, fmt)
    lib = (body.get("lib") or spec.get("lib") or "").strip()
    cdslib = (body.get("cdslib") or spec.get("cdslib") or "").strip()
    if not lib:
        raise ToolError("Missing library name")
    if not cdslib:
        raise ToolError("Missing cds.lib path")
    name = (body.get("view_name") or default_view_name(
        tech_id, fmt, spec.get("level"), spec.get("corner"), spec.get("temp"),
        caps=technologies.capabilities(technologies.technology(cfg, tech_id)))).strip()
    if not name or "/" in name or name in (".", ".."):
        raise ToolError("Invalid view name: %r" % name)
    lib_path = resolve_lib_path(cdslib, lib)
    cell_dir = lib_path / cell
    if not cell_dir.is_dir():
        raise ToolError("Cell directory not found: %s" % cell_dir)
    view_dir = cell_dir.resolve() / name
    if target_only:
        return {"view_path": str(view_dir)}
    master = view_dir / VIEW_FILES[VIEW_TYPES[fmt]]
    if fmt == "dspf" and (view_dir / "layout.oa").is_file():
        master = view_dir / "layout.oa"
    if fmt == "spectre" and (view_dir / "netlist.oa").is_file():
        master = view_dir / "netlist.oa"
    exists = view_dir.is_dir() and any(view_dir.iterdir())
    info = {"exists": exists, "lib": lib, "cell": cell, "view_name": name,
            "view_path": str(view_dir), "view_type": VIEW_TYPES[fmt].upper(),
            "format": fmt, "source": str(source), "lib_path": str(lib_path),
            "cdslib": str(_expand(cdslib))}
    if exists:
        info["master"] = str(master) if master.is_file() else ""
        info["size"] = master.stat().st_size if master.is_file() else 0
        if master.is_file():
            from datetime import datetime

            info["mtime"] = datetime.fromtimestamp(master.stat().st_mtime).strftime(
                "%Y-%m-%d %H:%M:%S")
        else:
            info["mtime"] = ""
        info.update(_view_meta_info(job, cfg, info, kind="post_view",
                                    source=source))
    return info


def create(job, cfg, body=None):
    """Create (or overwrite) the view; refuse an existing one unless asked."""
    body = body or {}
    target = inspect(job, cfg, body, target_only=True)
    view_dir = Path(target["view_path"])
    with lock_for_path(view_dir, timeout=VIEW_LOCK_TIMEOUT):
        info = inspect(job, cfg, body)
        if info["exists"] and not body.get("overwrite"):
            return info
        if info["format"] == "calibreview":
            return _create_calview(job, cfg, info, view_dir)
        if info["format"] == "dspf":
            return _create_dspf_oa(job, cfg, info, view_dir)
        if info["format"] == "spectre":
            return _create_spectre_view(job, info, view_dir, cfg=cfg)
        raise ToolError("View creation is not defined for format %s" % info["format"])


def _backup_view(view_dir):
    if not view_dir.exists():
        return None
    backup = view_dir.with_name(
        "%s.pex88bak.%d.%s" % (view_dir.name, os.getpid(), uuid.uuid4().hex))
    view_dir.rename(backup)
    return backup


def _swap_view(temp_dir, view_dir):
    """Publish the staged view with the target lock held by the caller."""
    backup = _backup_view(view_dir)
    try:
        temp_dir.rename(view_dir)
    except BaseException:
        if backup is not None:
            try:
                if view_dir.exists():
                    raise FileExistsError(view_dir)
                backup.rename(view_dir)
            except OSError as exc:
                raise ToolError("View replacement failed; previous view retained at %s"
                                % backup) from exc
        raise
    if backup is not None:
        shutil.rmtree(backup, ignore_errors=True)


def _new_temp_view(view_dir):
    """Return a per-invocation stage name so concurrent writers never collide."""
    return view_dir.with_name(
        "%s_pex88new_%d_%s" % (view_dir.name, os.getpid(), uuid.uuid4().hex))


def _new_staging_dir(base, work_name):
    """Give each conversion its own scratch directory, including shared RC work roots."""
    return Path(base) / work_name / ("%d.%s" % (os.getpid(), uuid.uuid4().hex))


def _view_meta_info(job, cfg, info, kind="post_view", reduction=None,
                    source=None):
    """Old ``pex88_info.json`` plus the diff against the settings of this run."""
    view_dir = Path(info.get("view_path") or "")
    old = viewmeta.read(view_dir) if view_dir.is_dir() else None
    probe = dict(info)
    if source:
        probe["source"] = str(source)
    expected = viewmeta.expected(job, cfg, probe, kind=kind, reduction=reduction)
    return {"pex88_info": old,
            "pex88_summary": viewmeta.summary(old),
            "pex88_missing": old is None,
            "pex88_expected": expected,
            "pex88_diff": viewmeta.diff(old, expected)}


def _write_meta(job, cfg, info, view_dir, kind="post_view", reduction=None):
    """Write ``pex88_info.json`` into a finished view; never fail the view."""
    try:
        meta = viewmeta.build(job, cfg, info, kind=kind, reduction=reduction)
        path = viewmeta.write(view_dir, meta)
        return {"pex88_info": str(path), "pex88_info_error": ""}
    except Exception as exc:
        return {"pex88_info": "", "pex88_info_error": str(exc)}


def _create_spectre_view(job, info, view_dir, cfg=None):
    """Build an ADE-instantiable Spectre view with cdsTextTo5x.

    cdsTextTo5x writes an OA shadow (netlist.oa) that carries the terminal
    interface, so ADE can bind an instance and emit ``I0 (A VDD VSS Y)``.
    The text netlist and its .pex/.pxi companions stay in the view for CLI use.
    If the tool is missing or fails, fall back to the old text-only view and
    report ``ade_ready=False``.
    """
    source = Path(info["source"])
    task = Path(job.get("task_dir") or "")
    work = _new_staging_dir(task, ".spectre2oa")
    work.mkdir(parents=True)

    staged = work / "netlist"
    text = source.read_text(encoding="utf-8", errors="replace")
    port_info = {"checked": False}
    cdl_ports = _cdl_ports(job, info["cell"])
    if cdl_ports:
        new_text, source_ports, changed = _rewrite_spectre_ports(
            text, info["cell"], cdl_ports)
        port_info = {"checked": True, "cdl": cdl_ports,
                     "dspf": source_ports, "reordered": changed}
        staged.write_text(new_text, encoding="utf-8")
    else:
        port_info = {"checked": False, "reason": "CDL .SUBCKT not found"}
        staged.write_bytes(source.read_bytes())

    companions, missing = [], []
    for ext in (".pex", ".pxi"):
        sibling = Path(str(source) + ext)
        if sibling.is_file():
            shutil.copy2(sibling, work / sibling.name)
            companions.append(sibling.name)
        else:
            missing.append(sibling.name)

    exe = shutil.which("cdsTextTo5x")
    if not exe:
        return _create_spectre_text(job, cfg, info, view_dir, staged, companions,
                                    missing, port_info,
                                    "cdsTextTo5x not found on PATH")
    temp_dir = _new_temp_view(view_dir)
    try:
        log = work / "cdsTextTo5x.log"
        cmd = [exe, "-LIB", info["lib"], "-CELL", info["cell"], "-VIEW", temp_dir.name,
               "-LANG", "spectre", "-CDSLIB", info["cdslib"], str(staged)]
        with open(log, "w", encoding="utf-8", errors="replace") as fh:
            fh.write(" ".join(cmd) + "\n\n")
            fh.flush()
            proc = subprocess.run(cmd, cwd=str(work), stdout=fh,
                                  stderr=subprocess.STDOUT, timeout=1800)
        if proc.returncode != 0 or not (temp_dir / "netlist.oa").is_file():
            tail = log.read_text(encoding="utf-8", errors="replace")[-1500:]
            return _create_spectre_text(
                job, cfg, info, view_dir, staged, companions, missing, port_info,
                "cdsTextTo5x failed (exit %d):\n%s" % (proc.returncode, tail))

        # Keep the view self-contained: real netlist and companions, not a symlink
        # back into the task directory.
        shutil.copy2(staged, temp_dir / "netlist")
        for name in companions:
            shutil.copy2(work / name, temp_dir / name)
        scs = temp_dir / "spectre.scs"
        if scs.is_symlink() or scs.exists():
            scs.unlink()
        shutil.copy2(staged, scs)
        _swap_view(temp_dir, view_dir)

    finally:
        shutil.rmtree(temp_dir, ignore_errors=True)

    master = view_dir / "netlist.oa"
    result = dict(info)
    result.update(exists=True, created=now_iso(), size=master.stat().st_size,
                  master=str(master), view_kind="oa", ade_ready=True,
                  port_order=port_info, companions=companions, log=str(log))
    if missing:
        result["companions_missing"] = missing
    result.update(_write_meta(job, cfg, info, view_dir))
    return result


def _create_spectre_text(job, cfg, info, view_dir, staged, companions, missing,
                         port_info, reason):
    """Create the text-only Spectre view used before v0.2.2."""
    temp_dir = _new_temp_view(view_dir)
    try:
        temp_dir.mkdir()
        shutil.copy2(staged, temp_dir / "netlist")
        for name in companions:
            shutil.copy2(staged.parent / name, temp_dir / name)
        (temp_dir / "master.tag").write_text(MASTER_TAG % "netlist", encoding="utf-8")
        _swap_view(temp_dir, view_dir)
    finally:
        shutil.rmtree(temp_dir, ignore_errors=True)
    master = view_dir / "netlist"
    result = dict(info)
    result.update(exists=True, created=now_iso(), size=master.stat().st_size,
                  master=str(master), view_kind="text", ade_ready=False,
                  ade_error=reason[-500:], port_order=port_info,
                  companions=companions)
    if missing:
        result["companions_missing"] = missing
    result.update(_write_meta(job, cfg, info, view_dir))
    return result


def inspect_dspf_view(job, cfg, body=None, default_name=None,
                      kind="post_view", reduction=None, source=None, *,
                      target_only=False):
    """Resolve a DSPF view target and report whether it already exists."""
    body = body or {}
    cfg = cfg or {}
    spec = job.get("spec") or {}
    tech_id = spec.get("technology") or cfg.get("default_technology") or "gf45"
    cell = (body.get("cell") or job.get("cell") or spec.get("cell") or "").strip()
    lib = (body.get("lib") or spec.get("lib") or spec.get("library") or "").strip()
    cdslib = (body.get("cdslib") or spec.get("cdslib") or "").strip()
    if not cell:
        raise ToolError("Missing cell name")
    if not lib:
        raise ToolError("Missing library name")
    if not cdslib:
        raise ToolError("Missing cds.lib path")
    name = (body.get("view_name") or default_name or default_view_name(
        tech_id, "dspf", spec.get("level"), spec.get("corner"),
        spec.get("temp"),
        caps=technologies.capabilities(technologies.technology(cfg, tech_id)))).strip()
    if not name or "/" in name or name in (".", ".."):
        raise ToolError("Invalid view name: %r" % name)
    lib_path = resolve_lib_path(cdslib, lib)
    cell_dir = lib_path / cell
    if not cell_dir.is_dir():
        raise ToolError("Cell directory not found: %s" % cell_dir)
    view_dir = cell_dir.resolve() / name
    if target_only:
        return {"view_path": str(view_dir)}
    exists = view_dir.is_dir() and any(view_dir.iterdir())
    info = {
        "exists": exists,
        "lib": lib,
        "cell": cell,
        "view_name": name,
        "view_path": str(view_dir),
        "view_type": "DSPF",
        "format": "dspf",
        "lib_path": str(lib_path),
        "cdslib": str(_expand(cdslib)),
    }
    if exists:
        master = view_dir / "layout.oa"
        if not master.is_file():
            master = view_dir / "design.dspf"
        if master.is_file():
            from datetime import datetime

            info["master"] = str(master)
            info["size"] = master.stat().st_size
            info["mtime"] = datetime.fromtimestamp(
                master.stat().st_mtime).strftime("%Y-%m-%d %H:%M:%S")
        info.update(_view_meta_info(job, cfg, info, kind=kind,
                                    reduction=reduction, source=source))
    return info


def create_dspf_view(job, cfg, source, body=None, default_name=None,
                     overwrite=False, work_name=".dspf2oa", kind="post_view",
                     reduction=None, work_root=None):
    """Create an OA DSPF view from an arbitrary DSPF file.

    This is the shared entry point for both the full extracted DSPF and the
    reduced-RC DSPF.  The caller supplies the source file; the target view is
    resolved from the job spec and the request body exactly like the regular
    post-sim view path.  Existing views are refused unless ``overwrite`` is
    set, because a silent overwrite would hide a stale-simulation mistake.
    """
    body = body or {}
    source = Path(source)
    if not source.is_file():
        raise ToolError("DSPF source not found: %s" % source)
    target = inspect_dspf_view(job, cfg, body=body, default_name=default_name,
                               target_only=True)
    view_dir = Path(target["view_path"])
    with lock_for_path(view_dir, timeout=VIEW_LOCK_TIMEOUT):
        info = inspect_dspf_view(job, cfg, body=body, default_name=default_name)
        if info["exists"] and not overwrite:
            raise ToolError("DSPF view already exists: %s" % view_dir)
        info["source"] = str(source)
        return _create_dspf_oa(job, cfg, info, view_dir,
                               work_name=work_name, kind=kind,
                               reduction=reduction, work_root=work_root)


def _create_dspf_oa(job, cfg, info, view_dir, work_name=".dspf2oa",
                    kind="post_view", reduction=None, work_root=None):
    """Build an OA DSPF smart view and keep design.dspf in the same directory.

    Maestro/ADE can instantiate the OA view; command-line Spectre can still
    read the retained design.dspf with ``dspf_include``.
    """
    exe = shutil.which("dspf2oa")
    if not exe:
        raise ToolError("dspf2oa not found on PATH; cannot build an OA DSPF view")
    source = Path(info["source"])
    base = Path(work_root) if work_root else Path(job.get("task_dir") or "")
    work = _new_staging_dir(base, work_name)
    work.mkdir(parents=True)

    # The extraction deck may order the top-level ports differently from the
    # schematic CDL (T12 writes VDD VSS Y A for a symbol A VDD VSS Y).  ADE
    # connects instances by position, so align the DSPF to the CDL order before
    # dspf2oa records the pin order in data.dm.  The task's original DSPF is
    # left untouched; the reordered copy lives in .dspf2oa/.
    ordered_source = source
    port_info = {"checked": False}
    cdl_ports = _cdl_ports(job, info["cell"])
    if cdl_ports:
        text = source.read_text(encoding="utf-8", errors="replace")
        new_text, dspf_ports, changed = _rewrite_dspf_ports(text, info["cell"], cdl_ports)
        port_info = {"checked": True, "cdl": cdl_ports, "dspf": dspf_ports,
                     "reordered": changed}
        if changed:
            ordered_source = work / ("%s.ordered.dspf" % info["cell"])
            ordered_source.write_text(new_text, encoding="utf-8")
    else:
        port_info = {"checked": False, "reason": "CDL .SUBCKT not found"}

    # Build into a temporary view first: a failed run must leave the target
    # untouched. Only after the OA files exist do we swap it into place.
    temp_dir = _new_temp_view(view_dir)
    try:
        cmd = [exe, "--file", str(ordered_source), "--lib", info["lib"],
               "--view", temp_dir.name, "--cdslib", info["cdslib"]]
        log = work / "dspf2oa.log"
        with open(log, "w", encoding="utf-8", errors="replace") as fh:
            fh.write(" ".join(cmd) + "\n\n")
            fh.flush()
            proc = subprocess.run(cmd, cwd=str(work), stdout=fh,
                                  stderr=subprocess.STDOUT, timeout=1800)
        temp_master = temp_dir / "layout.oa"
        if proc.returncode != 0 or not temp_master.is_file() or not (temp_dir / "data.dm").is_file():
            tail = log.read_text(encoding="utf-8", errors="replace")[-1500:]
            raise ToolError("dspf2oa failed (exit %d):\n%s" % (proc.returncode, tail))
        shutil.copy2(ordered_source, temp_dir / "design.dspf")

        _swap_view(temp_dir, view_dir)
    finally:
        shutil.rmtree(temp_dir, ignore_errors=True)
    master = view_dir / "layout.oa"
    result = dict(info)
    result.update(exists=True, created=now_iso(), size=master.stat().st_size,
                  master=str(master), dspf=str(view_dir / "design.dspf"),
                  log=str(log), port_order=port_info)
    result.update(_write_meta(job, cfg, info, view_dir, kind=kind,
                              reduction=reduction))
    # Keep the short dspf2oa log in logs/ and remove the scratch directory.
    # Keep per-request logs under a supplied root or when logs/ is absent.
    if work_root is None:
        try:
            log_dir = Path(job.get("task_dir") or "") / "logs"
            if log.is_file() and log_dir.is_dir():
                kept = log_dir / ("%s_%s_%s.log" % (work_name.strip("."), info["view_name"], work.name))
                shutil.copy2(log, kept)
                result["log"] = str(kept)
                shutil.rmtree(work, ignore_errors=True)
        except OSError:
            pass
    return result


def _create_calview(job, cfg, info, view_dir):
    """Run fdiBA so Calibre writes a real OA CalibreView into the library."""
    tech_id = (job.get("spec") or {}).get("technology") or ""
    tech = technologies.technology(cfg, tech_id) or {}
    settings = tech.get("settings") or {}
    cellmap_path = str(settings.get("calview_cellmap") or "").strip()
    icellmap = str(settings.get("calview_icellmap") or "").strip()

    task = Path(job.get("task_dir") or "")
    cdslib = Path(info["cdslib"])
    if not cdslib.is_file():
        raise ToolError("cds.lib not found: %s" % cdslib)

    work = _new_staging_dir(task, ".calview")
    work.mkdir(parents=True)
    if not cellmap_path:
        if not icellmap or not Path(icellmap).is_file():
            raise ToolError("Calibre cellmap not found for %s: %s"
                            % (tech_id.upper(), icellmap or cellmap_path))
        cellmap_path = str(cellmap.convert(icellmap, work / "cellmap.calibre"))
    elif not Path(cellmap_path).is_file():
        raise ToolError("Calibre cellmap not found for %s: %s"
                        % (tech_id.upper(), cellmap_path))
    # fdiBA resolves -oaLib through cds.lib in its working directory; relative
    # DEFINE/INCLUDE paths must be anchored at the original file's directory.
    resolved_cdslib(cdslib, work)
    cmd = ["fdiBA", "-system", "OA", "-64",
           "-calibreView", info["source"],
           "-cellMap", cellmap_path,
           "-oaLib", info["lib"],
           "-oaSchematic",
           "-oaView", info["view_name"],
           "-schematicLibrary", info["lib"]]
    log = work / "calview.log"
    backup = _backup_view(view_dir)
    try:
        with open(log, "w", encoding="utf-8", errors="replace") as fh:
            fh.write(" ".join(cmd) + "\n\n")
            fh.flush()
            proc = subprocess.run(cmd, cwd=str(work), stdout=fh,
                                  stderr=subprocess.STDOUT, timeout=3600)
        master = view_dir / "sch.oa"
        if proc.returncode != 0 or not master.is_file():
            tail = log.read_text(encoding="utf-8", errors="replace")[-1500:]
            raise ToolError("CalibreView generation failed (exit %d):\n%s" % (proc.returncode, tail))
    except BaseException:
        if view_dir.exists():
            shutil.rmtree(view_dir, ignore_errors=True)
        if backup is not None and backup.exists():
            backup.rename(view_dir)
        raise
    if backup is not None:
        shutil.rmtree(backup, ignore_errors=True)
    result = dict(info)
    result.update(exists=True, created=now_iso(), size=master.stat().st_size,
                  master=str(master), log=str(log))
    return result
