"""Export GDS/CDL from a Virtuoso library, or stage user-provided files."""

import re
import shutil
import uuid
from pathlib import Path

from .util import ToolError, now_stamp, read_text, run_cmd, safe_name, tail_lines, which


V2_DIRS = ("in", "pdk", "decks", "lvs", "out", "reduction", "logs")


def new_task_dir(out_root, cell, layout="v2"):
    out_root = Path(out_root).expanduser().resolve()
    out_root.mkdir(parents=True, exist_ok=True)
    # Time and serial come first so jobs sort naturally; the cell name follows.
    name = "%s-%s_%s" % (now_stamp(), uuid.uuid4().hex[:6], safe_name(cell))
    task = out_root / name
    task.mkdir(parents=True, exist_ok=False)
    for sub in (V2_DIRS if layout == "v2" else ("in", "logs", "sim")):
        (task / sub).mkdir()
    return task


def ensure_task_dir(task_dir, layout="v2"):
    task = Path(task_dir).expanduser().resolve()
    task.mkdir(parents=True, exist_ok=True)
    for sub in (V2_DIRS if layout == "v2" else ("in", "logs", "sim")):
        (task / sub).mkdir(parents=True, exist_ok=True)
    return task


def stage_inputs_file(task_dir, cell, gds, cdl, layout="v2"):
    """Copy user-provided GDS/CDL into in/."""
    task = ensure_task_dir(task_dir, layout)
    in_dir = task / "in"
    gds_src = Path(gds).expanduser().resolve()
    cdl_src = Path(cdl).expanduser().resolve()
    if not gds_src.is_file():
        raise ToolError("GDS not found: %s" % gds_src)
    if not cdl_src.is_file():
        raise ToolError("CDL not found: %s" % cdl_src)

    gds_dst = in_dir / ("%s.gds" % safe_name(cell))
    cdl_dst = in_dir / ("%s.cdl" % safe_name(cell))
    if gds_src != gds_dst:
        shutil.copy2(gds_src, gds_dst)
    if cdl_src != cdl_dst:
        shutil.copy2(cdl_src, cdl_dst)
    return task, gds_dst, cdl_dst


def _absolute_cdslib_target(value, base):
    import os
    text = os.path.expandvars(os.path.expanduser(str(value)))
    path = Path(text)
    if not path.is_absolute():
        path = Path(base) / path
    return path.resolve()


def _cdslib_lines(path, depth=0):
    """Yield cds.lib lines with DEFINE/INCLUDE targets made absolute.

    Cadence resolves a relative target against the process working directory,
    while PEX88 launches strmout/si from a run directory.  Anchoring every
    target at the file that declared it keeps the meaning after relocation.
    INCLUDE files are inlined because their own relative targets would still
    be read against the new cwd.
    """
    lines = []
    for raw in Path(path).read_text(encoding="utf-8", errors="replace").splitlines():
        stripped = raw.strip()
        if not stripped or stripped.startswith(("#", "//")):
            lines.append(raw)
            continue
        parts = stripped.split()
        head = parts[0].upper()
        if head == "DEFINE" and len(parts) >= 3:
            target = _absolute_cdslib_target(parts[2], Path(path).parent)
            lines.append("%s %s %s" % (parts[0], parts[1], target))
            continue
        if head == "INCLUDE" and len(parts) >= 2 and depth < 5:
            sub = _absolute_cdslib_target(parts[1], Path(path).parent)
            if sub.is_file():
                lines.append("// PEX88: inlined %s" % sub)
                lines.extend(_cdslib_lines(sub, depth + 1))
                continue
            lines.append("INCLUDE %s" % sub)
            continue
        lines.append(raw)
    return lines


def resolved_cdslib(cdslib, run_dir):
    """Write a run-local cds.lib whose relative paths survive the cwd change."""
    source = Path(cdslib).expanduser().resolve()
    if not source.is_file():
        raise ToolError("cds.lib not found: %s" % source)
    run_dir = Path(run_dir).resolve()
    run_dir.mkdir(parents=True, exist_ok=True)
    target = run_dir / "cds.lib"
    target.write_text("\n".join(_cdslib_lines(source)) + "\n", encoding="utf-8")
    return target


def export_gds(cell, lib, view, cdslib, out_gds, log_path, layer_map, run_dir=None):
    strmout = which("strmout")
    cdslib = Path(cdslib).expanduser().resolve()
    if not cdslib.is_file():
        raise ToolError("cds.lib not found: %s" % cdslib)
    out_gds = Path(out_gds).resolve()
    out_gds.parent.mkdir(parents=True, exist_ok=True)
    # strmout only reads a file named cds.lib in the current directory and does
    # not support -cdslib. Write a run-local copy with absolute DEFINE/INCLUDE
    # targets: a symlink would make Cadence resolve relative paths against the
    # run directory instead of the directory that holds the original file.
    if run_dir is None:
        run_dir = Path(log_path).resolve().parent / "strmout_run"
    run_dir = Path(run_dir).resolve()
    run_dir.mkdir(parents=True, exist_ok=True)
    resolved_cdslib(cdslib, run_dir)
    cmd = [
        strmout,
        "-library", lib,
        "-strmFile", str(out_gds),
        "-topCell", cell,
        "-view", view or "layout",
        "-layerMap", str(layer_map),
        "-logFile", str(Path(log_path).resolve()),
    ]
    run_cmd(cmd, cwd=str(run_dir), log_path=log_path)
    if not out_gds.is_file() or out_gds.stat().st_size == 0:
        raise ToolError("strmout did not produce GDS: %s" % out_gds)
    # A schematic (or any non-layout) view still yields a valid but empty
    # GDS of ~2 KB, which then fails LVS with an unrelated message. Catch it
    # here and name the real problem.
    cells = re.findall(r"Cells:\s*(\d+)", read_text(log_path))
    if cells and int(cells[-1]) == 0:
        raise ToolError(
            "strmout exported 0 cells from view '%s' of %s/%s; "
            "that view has no layout geometry. Use the layout view (usually "
            "'layout') for GDS export." % (view or "layout", lib, cell),
            tail_lines(log_path, 25))
    return out_gds


def _si_env(cell, lib, view, out_cdl):
    def q(v):
        return '"%s"' % str(v).replace('"', '\\"')
    return "\n".join([
        "simLibName = %s" % q(lib),
        "simCellName = %s" % q(cell),
        "simViewName = %s" % q(view or "schematic"),
        "hnlNetlistFileName = %s" % q(out_cdl.name),
        "simRunDir = %s" % q(str(out_cdl.parent)),
        'simSimulator = "auCdl"',
        "simViewList = '(\"auCdl\" \"schematic\")",
        "simStopList = '(\"auCdl\")",
        'auCdlDefNetlistProc = "ansCdlSubcktCall"',
        "simNetlistHier = t",
        "displayPININFO = t",
        "cdlSimViewList = '(\"auCdl\" \"schematic\")",
        "cdlSimStopList = '(\"auCdl\")",
        "simPrintInhConnAttributes = nil",
        'simNetNamePrefix = ""',
        'simInstNamePrefix = "X"',
        'simModelNamePrefix = "M"',
        "hnlMaxLineLength = 1024",
        "preserveALL = nil",
        "preserveRES = nil",
        "shortRES = 2000",
        "checkRESSIZE = nil",
        "preserveCAP = nil",
        "checkCAPAREA = nil",
        "preserveDIO = nil",
        "checkDIOAREA = nil",
        "retainBusses = t",
        "CDLUsePortOrderForPinList = t",
        "",
    ])


def export_cdl(cell, lib, view, cdslib, out_cdl, log_path, run_dir):
    si = which("si")
    cdslib = Path(cdslib).expanduser().resolve()
    if not cdslib.is_file():
        raise ToolError("cds.lib not found: %s" % cdslib)
    run_dir = Path(run_dir).resolve()
    run_dir.mkdir(parents=True, exist_ok=True)
    out_cdl = Path(out_cdl).resolve()
    out_cdl.parent.mkdir(parents=True, exist_ok=True)

    env_path = run_dir / "si.env"
    env_path.write_text(_si_env(cell, lib, view, out_cdl), encoding="utf-8")
    cmd = [si, "-batch", "-command", "netlist", "-cdslib",
           str(resolved_cdslib(cdslib, run_dir))]
    run_cmd(cmd, cwd=str(run_dir), log_path=log_path)
    if not out_cdl.is_file() or out_cdl.stat().st_size == 0:
        raise ToolError("si did not produce CDL: %s" % out_cdl)
    return out_cdl


def export_lib(task_dir, cell, lib, view, cdl_view, cdslib, layer_map):
    """Export GDS/CDL into in/ with strmout + si."""
    task = ensure_task_dir(task_dir)
    in_dir = task / "in"
    gds = in_dir / ("%s.gds" % safe_name(cell))
    cdl = in_dir / ("%s.cdl" % safe_name(cell))
    export_gds(cell, lib, view or "layout", cdslib, gds,
               task / "logs" / "export_gds.log", layer_map,
               run_dir=task / "logs" / "strmout_run")
    export_cdl(cell, lib, cdl_view or "schematic", cdslib, cdl,
               task / "logs" / "export_cdl.log", task / "logs" / "si_run")
    return task, gds, cdl
