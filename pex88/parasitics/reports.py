"""Optional extractor reports used to cross-check DSPF-derived metrics.

Calibre xACT writes ``pex.report`` with one row per net:
``netid  R(UpperBound)  Cvalue  %Coupled  RC(UpperBound)  netname``.
StarRC writes ``<cell>.cc`` with its own worst-coupling list.  Both are
optional: the DSPF parser remains the source of truth when they are absent.
"""

import re
from pathlib import Path

_ROW = re.compile(
    r"^\s*(\d+)\s+"
    r"([-+0-9.eE]+)\s+"
    r"([-+0-9.eE]+)\s+"
    r"([-+0-9.eE]+)\s+"
    r"([-+0-9.eE]+)\s+"
    r"(\S+)\s*$")
_CC_ROW = re.compile(
    r"^\s*([-+0-9.eE]+)\s+([-+0-9.eE]+)\s+(\S+)\s+(\S+)\s*$")


def _first_existing(task, names):
    for name in names:
        path = Path(task) / name
        if path.is_file():
            return path
    return None


def calibre_net_report(task, cell):
    """Return ``{netname: {r_upper, c, pct_coupled, rc_upper}}``."""
    path = _first_existing(task, ["pex.report", "pex_Dp.report",
                                  "%s.pex.report" % cell])
    if path is None:
        return {}
    out = {}
    try:
        with open(path, "r", encoding="utf-8", errors="replace") as handle:
            for line in handle:
                match = _ROW.match(line)
                if not match:
                    continue
                net = match.group(6)
                try:
                    out[net] = {
                        "r_upper": float(match.group(2)),
                        "c": float(match.group(3)),
                        "pct_coupled": float(match.group(4)),
                        "rc_upper": float(match.group(5)),
                    }
                except ValueError:
                    continue
    except OSError:
        return {}
    return out


def starrc_couplings(task, cell, limit=200):
    """Return StarRC ``.cc`` rows as ``{victim, aggressor, coupling, percent}``."""
    path = Path(task) / ("%s.cc" % cell)
    if not path.is_file():
        return []
    rows = []
    try:
        with open(path, "r", encoding="utf-8", errors="replace") as handle:
            for line in handle:
                match = _CC_ROW.match(line)
                if not match:
                    continue
                try:
                    rows.append({
                        "percent": float(match.group(1)),
                        "coupling": float(match.group(2)),
                        "victim": match.group(3),
                        "aggressor": match.group(4),
                    })
                except ValueError:
                    continue
                if len(rows) >= limit:
                    break
    except OSError:
        return []
    return rows


def load(task, cell):
    """Return ``(calibre_by_net, starrc_rows)`` without failing on bad files."""
    return calibre_net_report(task, cell), starrc_couplings(task, cell)
