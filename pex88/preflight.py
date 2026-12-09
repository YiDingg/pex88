"""Submit-time checks that stop wrong library/technology jobs early.

Library mode is checked before a job is created: the library must be defined in
the cds.lib, the cell and both views must exist, and the library's
``techLibName`` in ``data.dm`` must match the selected technology.  File mode
only checks that the GDS/CDL files exist and are non-empty.
"""

import re
from pathlib import Path

from .technologies import technology
from .util import ToolError
from .views import resolve_lib_path


def tech_lib_name(lib_path):
    """Read techLibName from a Cadence library's data.dm ('' when unreadable)."""
    data_dm = Path(lib_path) / "data.dm"
    if not data_dm.is_file():
        return ""
    try:
        data = data_dm.read_bytes()
    except OSError:
        return ""
    match = re.search(rb"techLibName[\x00-\x20]*([A-Za-z0-9_.]+)", data)
    return match.group(1).decode("ascii", "ignore") if match else ""


_TECH_LIB_PATTERNS = (
    ("tsmcn12", "t12"),
    ("tsmc12", "t12"),
    ("tsmcn28", "t28"),
    ("tsmc28", "t28"),
    ("cmos22fdsoi", "gf22"),
    ("22fdx", "gf22"),
    ("45spclo", "gf45"),
    ("gf45", "gf45"),
)


def _match_technology(text):
    low = (text or "").lower()
    for needle, tech_id in _TECH_LIB_PATTERNS:
        if needle in low:
            return tech_id
    return ""


def infer_technology(lib, cdslib):
    """Best-effort technology for a Virtuoso library.

    Prefer the library's ``data.dm`` techLibName; fall back to the library
    name and cds.lib path.  Returns ``(tech_id, source)``; tech_id is "" when
    it cannot be inferred.
    """
    lib = (lib or "").strip()
    cdslib = (cdslib or "").strip()
    if lib and cdslib:
        try:
            path = resolve_lib_path(cdslib, lib)
            tech_id = _match_technology(tech_lib_name(path))
            if tech_id:
                return tech_id, "data.dm"
        except ToolError:
            pass
    tech_id = _match_technology(lib + " " + cdslib)
    if tech_id:
        return tech_id, "path"
    return "", "none"


def _check_view(cell_dir, view, label, errors):
    view_dir = cell_dir / view
    if not view_dir.is_dir() or not any(view_dir.iterdir()):
        errors.append("%s view is missing or empty: %s" % (label, view_dir))


def check(spec, cfg):
    """Return a list of blocking problems for one job spec (empty = OK)."""
    errors = []
    tech_id = (spec.get("technology") or "gf45").strip()
    tech = technology(cfg, tech_id)
    if not tech:
        return ["Unknown technology: %s" % tech_id]
    cell = (spec.get("cell") or "").strip()
    if not cell:
        return ["Cell name is required"]

    if spec.get("mode") == "lib":
        cdslib = (spec.get("cdslib") or "").strip()
        lib = (spec.get("lib") or "").strip()
        if not lib or not cdslib:
            return ["Library mode requires a library and a cds.lib path"]
        cds_path = Path(cdslib).expanduser()
        if not cds_path.is_file():
            return ["cds.lib not found: %s" % cds_path]
        try:
            lib_path = resolve_lib_path(cdslib, lib)
        except ToolError as exc:
            return [str(exc)]
        cell_dir = lib_path / cell
        if not cell_dir.is_dir():
            return ["Cell directory not found: %s" % cell_dir]
        _check_view(cell_dir, spec.get("view") or "layout", "Layout", errors)
        _check_view(cell_dir, spec.get("cdl_view") or "schematic", "Schematic/CDL", errors)

        actual = tech_lib_name(lib_path)
        expected = (tech.get("settings") or {}).get("tech_lib") or ""
        if not actual:
            errors.append("Cannot read techLibName from %s/data.dm; technology cannot be verified"
                          % lib_path)
        elif expected and not actual.lower().startswith(expected.lower()):
            errors.append(
                "Library %s is built on '%s', but Technology is %s (%s); choose the matching "
                "library or technology" % (lib, actual, tech["label"], expected))
    else:
        for key, label in (("gds", "GDS"), ("cdl", "CDL")):
            value = (spec.get(key) or "").strip()
            if not value:
                errors.append("%s path is required" % label)
                continue
            path = Path(value).expanduser()
            if not path.is_file() or not path.stat().st_size:
                errors.append("%s missing or empty: %s" % (label, path))
    return errors


def require(spec, cfg):
    """Raise ToolError when the preflight fails."""
    errors = check(spec, cfg)
    if errors:
        raise ToolError("; ".join(errors))
