"""Convert a TSMC iCellmap YAML to the cellmap format Calibre's fdiBA reads.

TSMC PDKs ship ``iDeck/RCX/icellmap.yaml`` (the universal device mapping used
by Cadence RC extraction).  CalibreView's ``fdiBA -cellMap`` expects the older
s-expression format, e.g. ``(nch_svt_mac (tsmcN12 nch_svt_mac symbol) ...)``.
The two describe the same mapping; this module rewrites the YAML form so a
technology can point at the PDK file directly without a hand-maintained copy.
"""

import re
from pathlib import Path

import yaml

from .util import ToolError

_NUMBER = re.compile(r"-?\d+(?:\.\d+)?(?:[eE][-+]?\d+)?$")
_IDENT = re.compile(r"[A-Za-z_][A-Za-z0-9_]*$")

# Extracted parasitic device names declared by mgc_rve_parasitic_template.
# fdiBA only recognises their mapping when the header is the three-token
# ((p <cell> <device>) ...) form; a plain (<device> ...) header is parsed as a
# PDK device and the parasitics are dropped with FDI3032.
_PARASITIC = {"c", "r", "l"}


def _atom(value):
    """Render one pmExclude value the way Calibre cellmaps spell it."""
    if isinstance(value, bool):
        return "1" if value else "0"
    if isinstance(value, (int, float)):
        return str(value)
    text = str(value)
    if text == "":
        return '""'
    if _NUMBER.fullmatch(text):
        return text
    if _IDENT.fullmatch(text):
        return text
    return '"%s"' % text.replace("\\", "\\\\").replace('"', '\\"')


def calibre_cellmap(entries):
    """Return the Calibre cellmap text for a parsed iCellmap list."""
    if not isinstance(entries, list) or not entries:
        raise ToolError("iCellmap is empty or not a list")
    blocks = []
    for entry in entries:
        if not isinstance(entry, dict) or not entry.get("model"):
            continue
        model = str(entry["model"]).strip()
        cellview = entry.get("cellview") or {}
        lib = str(cellview.get("lib") or "").strip()
        cell = str(cellview.get("cell") or "").strip()
        if not lib or not cell:
            raise ToolError("iCellmap entry %s has no cellview" % model)
        pins = entry.get("pin") or {}
        params = entry.get("pmExclude") or {}
        parasitic = lib == "analogLib" and model in _PARASITIC
        if parasitic:
            # ((p cap c) (analogLib cap symbol) ((PLUS) (MINUS)))
            head, pinm = "((p %s %s)" % (cell, model), "(%s)"
        else:
            head, pinm = "(%s" % model, "(%s %s)"
        lines = [head, "\t(%s %s symbol)" % (lib, cell), "\t("]
        for role, pin in pins.items():
            if parasitic:
                lines.append("\t\t" + pinm % pin)
            else:
                lines.append("\t\t" + pinm % (str(role).lower(), pin))
        lines.append("\t)")
        # Primitive analogLib devices (c/r/l) carry no parameter block in the
        # Calibre cellmap; adding one makes fdiBA report them as unmapped.
        if params or lib != "analogLib":
            lines.append("\t(")
            for key, value in params.items():
                if str(key) == "model":
                    continue
                lines.append("\t\t(nil %s %s)" % (key, _atom(value)))
            lines.append("\t\t(nil model %s)" % model)
            lines.append("\t)")
        lines.append(")")
        blocks.append("\n".join(lines))
    if not blocks:
        raise ToolError("iCellmap has no usable device entries")
    return "\n\n".join(blocks) + "\n"


def convert(source, dest):
    """Read an iCellmap YAML file and write a Calibre cellmap; return dest."""
    source = Path(source).expanduser()
    try:
        entries = yaml.safe_load(source.read_text(encoding="utf-8"))
    except (OSError, yaml.YAMLError) as exc:
        raise ToolError("cannot read iCellmap %s: %s" % (source, exc))
    text = calibre_cellmap(entries)
    dest = Path(dest)
    dest.parent.mkdir(parents=True, exist_ok=True)
    dest.write_text(text, encoding="utf-8")
    return dest
