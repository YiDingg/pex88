"""Create reduced-RC views from a reduction plan.

The default path writes ``reduced.dspf`` and lets :mod:`pex88.views` build an
ADE-instantiable DSPF view with ``dspf2oa``.  The older ``spiceIn`` path is
kept as a legacy sketch generator.
"""

import os
import shutil
import subprocess
from pathlib import Path

from ..util import ToolError
from ..views import (create_dspf_view as _create_dspf_view,
                     default_rc_view_name, inspect_dspf_view,
                     resolve_lib_path)
from . import netlist, spice


def _which_spicein():
    exe = shutil.which("spiceIn")
    if not exe:
        raise ToolError("spiceIn not found on PATH; cannot create a schematic")
    return exe


def _write_aux(work, cdslib):
    target = work / "cds.lib"
    try:
        if target.is_symlink() or target.exists():
            target.unlink()
        os.symlink(Path(cdslib).resolve(), target)
    except OSError:
        shutil.copy2(cdslib, target)
    (work / "dev.map").write_text(
        "devSelect := resistor res\n"
        "devSelect := capacitor cap\n", encoding="utf-8")
    (work / "c2sParam.il").write_text(
        "sheet_symbol := none\n"
        "page_row_limit := 1024\n"
        "page_col_limit := 1024\n"
        "label_height := 10\n"
        "line_line_spacing := 0.200000\n"
        "line_component_spacing := 0.500000\n"
        "density_level := 0\n"
        "pin_placement := left_and_right_sides\n", encoding="utf-8")


def _reduction_meta(plan=None, algorithm=None, ground_mode=None, kcc=None,
                    max_nodes=None, max_r_error=None, totals=None):
    """Settings (and plan totals when available) recorded in the view."""
    data = {
        "algorithm": algorithm or getattr(plan, "algorithm", None),
        "ground_mode": ground_mode or getattr(plan, "ground_mode", None),
        "kcc": kcc if kcc is not None else getattr(plan, "kcc", None),
        "max_nodes": (max_nodes if max_nodes is not None
                      else getattr(plan, "max_nodes", None)),
        "max_r_error": (max_r_error if max_r_error is not None
                        else getattr(plan, "max_r_error", None)),
    }
    if plan is not None:
        values = plan.as_dict()
        data["ground_net"] = values.get("ground_net")
        data["source_dspf"] = values.get("source")
        data["design"] = values.get("design")
        data["totals"] = values.get("totals")
        data["warnings"] = values.get("warnings") or []
    elif totals:
        data["totals"] = totals
    return {key: value for key, value in data.items() if value is not None}


def inspect_rc_view(job, plan=None, cfg=None, view_name=None, lib=None,
                    cell=None, cdslib=None, algorithm=None, ground_mode=None,
                    kcc=None, max_nodes=None, max_r_error=None):
    """Report whether the reduced-RC target view already exists."""
    spec = job.get("spec") or {}
    alg = algorithm or getattr(plan, "algorithm", "auto") or "auto"
    gnd = ground_mode or getattr(plan, "ground_mode", "rc") or "rc"
    cc = kcc if kcc is not None else getattr(plan, "kcc", 3)
    name = view_name or default_rc_view_name(
        spec.get("technology") or "", spec.get("level"), spec.get("corner"),
        spec.get("temp", 27), algorithm=alg, ground_mode=gnd, kcc=cc)
    task = Path(job.get("task_dir") or "")
    body = {"view_name": view_name, "lib": lib, "cell": cell,
            "cdslib": cdslib}
    reduction = _reduction_meta(plan, algorithm=alg, ground_mode=gnd, kcc=cc,
                                max_nodes=max_nodes, max_r_error=max_r_error)
    return inspect_dspf_view(job, cfg or {}, body=body, default_name=name,
                             kind="rc_view", reduction=reduction,
                             source=task / "reduction" / "reduced.dspf")


def create_rc_view(job, plan, cfg=None, view_name=None, lib=None, cell=None,
                   cdslib=None, source=None, overwrite=False, work_root=None):
    """Create an ADE-instantiable DSPF view from the reduced netlist.

    The reduced DSPF keeps the original device instance section and all nets
    that were not reduced, so the resulting OA view is a complete, simulatable
    netlist rather than a schematic sketch.  ``source`` may point at an
    already-written ``reduced.dspf``; otherwise this function writes one under
    ``<task>/reduction/``.
    """
    netlist.validate_cap_budget(plan.reductions)
    if not plan.reductions:
        raise ToolError("no net was reduced; nothing to generate")
    task = Path(job.get("task_dir") or "")
    if not task.is_dir():
        raise ToolError("task directory not found: %s" % task)
    spec = job.get("spec") or {}
    source = Path(source) if source else task / "reduction" / "reduced.dspf"
    if not source.is_file():
        source.parent.mkdir(parents=True, exist_ok=True)
        source.write_text(
            netlist.render_reduced_dspf(plan.source, plan.reductions,
                                        plan.ground_net),
            encoding="utf-8")
    body = {"view_name": view_name, "lib": lib, "cell": cell,
            "cdslib": cdslib}
    name = view_name or default_rc_view_name(
        spec.get("technology") or "", spec.get("level"), spec.get("corner"),
        spec.get("temp", 27), algorithm=getattr(plan, "algorithm", "auto"),
        ground_mode=getattr(plan, "ground_mode", "rc"),
        kcc=getattr(plan, "kcc", 3))
    result = _create_dspf_view(job, cfg or {}, source, body=body,
                               default_name=name, overwrite=overwrite,
                               work_name=".dspf2oa_rc", kind="rc_view",
                               reduction=_reduction_meta(plan),
                               work_root=work_root)
    result["view"] = result.get("view") or result.get("view_name")
    result["path"] = result.get("path") or result.get("view_path")
    result["netlist"] = str(source)
    return result


def create_schematic(job, plan, cfg=None, view_name=None, lib=None, cell=None,
                     cdslib=None, timeout=1800):
    """Legacy RC sketch with spiceIn; kept for existing CLI workflows."""

    spec = job.get("spec") or {}
    lib = lib or spec.get("library")
    cell = cell or job.get("cell") or spec.get("cell")
    cdslib = cdslib or spec.get("cdslib")
    if not lib or not cell or not cdslib:
        raise ToolError("schematic generation needs library, cell and cds.lib")
    netlist.validate_cap_budget(plan.reductions)
    if not plan.reductions:
        raise ToolError("no net was reduced; nothing to draw")
    task = Path(job.get("task_dir") or "")
    if not task.is_dir():
        raise ToolError("task directory not found: %s" % task)
    view_name = view_name or default_rc_view_name(
        spec.get("technology") or "", spec.get("level"),
        spec.get("corner"), spec.get("temp", 27),
        algorithm=getattr(plan, "algorithm", "auto"),
        ground_mode=getattr(plan, "ground_mode", "rc"),
        kcc=getattr(plan, "kcc", 3))
    lib_path = resolve_lib_path(cdslib, lib)
    view_dir = lib_path / cell / view_name
    if view_dir.exists():
        raise ToolError("schematic view already exists: %s" % view_dir)
    # spiceIn also creates a default ``top`` cell when the imported netlist
    # has no top-level instances.  Record what was there so the cleanup below
    # removes only what this run added.
    top_dir = lib_path / "top"
    top_view = top_dir / view_name
    top_view_existed = top_view.exists()

    work = task / ".reduction_spicein"
    if work.exists():
        shutil.rmtree(work, ignore_errors=True)
    work.mkdir(parents=True, exist_ok=True)
    netlist = work / "reduced.scs"
    spice.write_spectre(plan, job, cell, netlist)
    _write_aux(work, cdslib)
    param = work / "param.il"
    param.write_text("""spiceInParams = list(nil
  'conn2schArgs "-asg +PLACE_ONLY -NOSQUARE -MIN_CROSSOVERS -FAST_LABELS +NOXTRSCH -VERBOSE"
  'conn2schParamFile "./c2sParam.il"
  'language "SPECTRE"
  'netlistFile "./reduced.scs"
  'importSubcktList "%s"
  'outputLib "%s"
  'refLibList "analogLib basic"
  'outputViewName "%s"
  'simName "spectre"
  'devMapFile "./dev.map"
  'overwriteCells "ALL"
  'masterCellForGnd "gnd"
  'outputViewType "schematic"
  'logFile "./spicein.log"
)
""" % (cell, lib, view_name), encoding="utf-8")

    cmd = [_which_spicein(), "-param", "param.il"]
    log = work / "spicein.log"
    with open(log, "w", encoding="utf-8", errors="replace") as fh:
        fh.write(" ".join(cmd) + "\n\n")
        fh.flush()
        proc = subprocess.run(cmd, cwd=str(work), stdout=fh,
                              stderr=subprocess.STDOUT, timeout=timeout)
    if proc.returncode != 0 or not (view_dir / "sch.oa").is_file():
        tail = log.read_text(encoding="utf-8", errors="replace")[-2000:]
        raise ToolError("spiceIn failed (exit %d):\n%s" % (proc.returncode, tail))
    if not top_view_existed and top_view.is_dir():
        shutil.rmtree(top_view, ignore_errors=True)
        try:
            top_dir.rmdir()
        except OSError:
            pass
    return {
        "view": view_name,
        "path": str(view_dir),
        "netlist": str(netlist),
        "log": str(log),
    }
