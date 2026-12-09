"""LVS options shared by every backend: virtual connect and its net names.

Virtual connect lets Calibre merge nets that carry the same label even when
the layout has no physical path between them (power rails stitched by labels).
The buildhost Calibre Interactive runsets enable it for VDD/VSS, so PEX88 defaults
to the same behaviour on every technology.
"""

import re

VC_MODES = ("off", "power_ground", "all_nets")
VC_LABELS = {
    "off": "OFF",
    "power_ground": "POWER_GROUND_NETS",
    "all_nets": "ALL_NETS",
}
DEFAULT_POWER_NETS = ["VDD", "VSS"]

_NAME_RE = re.compile(r"^[ \t]*VIRTUAL CONNECT NAME\b", re.I)
_REPORT_RE = re.compile(r"^[ \t]*VIRTUAL CONNECT REPORT\b", re.I)
_COLON_RE = re.compile(r"^[ \t]*VIRTUAL CONNECT COLON\b", re.I)
_LVS_REPORT_RE = re.compile(r"^[ \t]*LVS REPORT\b", re.I)


def split_nets(value):
    if not value:
        return []
    if isinstance(value, (list, tuple)):
        raw = [str(item) for item in value]
    else:
        raw = re.split(r"[\s,]+", str(value).strip())
    return [item for item in (x.strip() for x in raw) if item]


def resolve(spec, tech):
    """Return {'virtual_connect': mode, 'names': [...]} for one job spec."""
    spec = spec or {}
    tech = tech or {}
    settings = spec.get("lvs") or {}
    defaults = tech.get("lvs_defaults") or {}
    mode = settings.get("virtual_connect") or defaults.get("virtual_connect") or "power_ground"
    if mode not in VC_MODES:
        mode = "power_ground"
    names = split_nets(spec.get("power_nets"))
    if not names:
        names = split_nets(defaults.get("power_nets")) or list(DEFAULT_POWER_NETS)
    return {"virtual_connect": mode, "names": names}


def name_line(mode, names):
    if mode == "all_nets":
        return 'VIRTUAL CONNECT NAME "?"'
    return "VIRTUAL CONNECT NAME " + " ".join('"%s"' % n for n in names)


def apply_virtual_connect(text, mode, names):
    """Insert/replace the VIRTUAL CONNECT block in an LVS/PEX deck.

    Existing NAME lines are dropped; REPORT YES and the new NAME line go right
    after the last VIRTUAL CONNECT REPORT line, else after COLON, else after
    LVS REPORT. mode='off' leaves only the deck's own REPORT line.
    """
    lines = [line for line in text.splitlines() if not _NAME_RE.match(line)]
    anchor = None
    for index, line in enumerate(lines):
        if _REPORT_RE.match(line):
            anchor = index
    if anchor is None:
        for index, line in enumerate(lines):
            if _COLON_RE.match(line):
                anchor = index
                break
    if anchor is None:
        for index, line in enumerate(lines):
            if _LVS_REPORT_RE.match(line):
                anchor = index
                break

    extra = []
    if anchor is None:
        # No known anchor: put the block at the end of the tvf block.
        if mode != "off":
            lines += ["VIRTUAL CONNECT REPORT YES", name_line(mode, names)]
        return "\n".join(lines) + "\n"

    has_report = _REPORT_RE.match(lines[anchor]) is not None
    if not has_report:
        extra.append("VIRTUAL CONNECT REPORT YES")
    if mode != "off":
        extra.append(name_line(mode, names))
    if extra:
        lines[anchor + 1:anchor + 1] = extra
    return "\n".join(lines) + "\n"


def gf22_env(mode, names):
    """Value for the GF22 deck's VIRTUAL_CONNECT environment variable."""
    if mode == "off":
        return None
    if mode == "all_nets":
        return '"?"'
    return " ".join('"%s"' % n for n in names)
