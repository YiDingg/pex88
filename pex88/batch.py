"""Expand a cell x corner x format x level matrix for `pex88 batch`."""

from pathlib import Path
import re

from .temperature import ParameterError, resolve_temperature, resolve_threads


def split_list(value):
    """Accept 'a,b c' and return ['a', 'b', 'c']."""
    if not value:
        return []
    if isinstance(value, (list, tuple)):
        raw = [str(item) for item in value]
    else:
        raw = str(value).replace(",", " ").split()
    out = []
    for item in raw:
        item = item.strip()
        if item and item not in out:
            out.append(item)
    return out


def read_cells_file(path):
    """One cell per line; blank lines and # comments are ignored."""
    cells = []
    for line in Path(path).read_text(encoding="utf-8").splitlines():
        line = line.split("#", 1)[0].strip()
        if line:
            cells.append(line)
    return cells


def expand(tech, cells, corners=None, formats=None, levels=None, limit=64):
    """Return the job matrix as a list of dicts; raise ValueError on bad input.

    Every requested value must be offered by the technology, so a typo does
    not silently turn into a skipped job. The default is one job per cell
    with the technology defaults.
    """
    cells = [c for c in (cells or []) if c]
    if not cells:
        raise ValueError("No cells given")
    supported_corners = list(tech.get("corners") or [tech["default_corner"]])
    supported_formats = [item["id"] for item in tech.get("formats", [])]
    supported_levels = [item["id"] for item in tech.get("levels", [])]

    corners = split_list(corners) or [tech.get("default_corner") or supported_corners[0]]
    formats = split_list(formats) or [tech.get("default_format") or supported_formats[0]]
    levels = split_list(levels) or [tech.get("default_level") or supported_levels[0]]

    for name, values, allowed in (
            ("corner", corners, supported_corners),
            ("format", formats, supported_formats),
            ("level", levels, supported_levels)):
        bad = [v for v in values if v not in allowed]
        if bad:
            raise ValueError("%s does not support %s %s (allowed: %s)" % (
                tech["label"], name, ", ".join(bad), ", ".join(allowed)))

    matrix = []
    for cell in cells:
        for corner in corners:
            for fmt in formats:
                for level in levels:
                    matrix.append({"cell": cell, "corner": corner,
                                   "format": fmt, "level": level})
    if isinstance(limit, bool) or not (isinstance(limit, int) or
            isinstance(limit, str) and re.fullmatch(r"[+-]?\d+", limit.strip())):
        raise ValueError("limit must be an integer")
    limit = int(limit)
    if limit < 1:
        raise ValueError("limit must be positive")
    if len(matrix) > limit:
        raise ValueError("Matrix has %d jobs, above --limit %d; narrow the sweep "
                         "or raise the limit" % (len(matrix), limit))
    return matrix
