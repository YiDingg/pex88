"""CDL / DSPF parsing: top-level pins, power nets, photonic detection."""

import re
import shlex
from pathlib import Path

# Built-in name families. The GF45 LVS deck is the primary source of truth
# (see parse_deck_supplies); these cover names the deck does not spell out and
# keep detection useful when the deck is missing.
_POWER_NAME_RE = re.compile(r"^(?:A|D|IO|CORE|S)?V(?:DD|CC|EE|PP|NN)[A-Z0-9]*$")
_GROUND_NAME_RE = re.compile(r"^(?:A|D|IO|CORE|S)?(?:VSS|GND)[A-Z0-9]*$")
_SUBSTRATE_NAME_RE = re.compile(r"^(?:V|P|N)?SUB\d*$|^VBULK$|^BULK$")

# Suffixes that usually mark a control/status signal rather than a supply
# rail (VDD_OK, VDD_EN, GND_DET ...). Detected, but never auto-selected.
_CONTROL_SUFFIXES = {
    "OK", "EN", "ENA", "READY", "DET", "DETECT", "SENSE", "SENS",
    "RST", "RESET", "PGOOD", "PG", "FLAG", "ALERT", "TRIP", "FAULT",
}

_SUPPLY_TOKENS = {"VDD", "VSS", "VCC", "VEE", "VPP", "VNN", "GND", "PI"}
_SUBSTRATE_TOKENS = {"SUB", "VSUB", "PSUB", "NSUB", "BULK", "VBULK"}

PHOTONIC_RE = re.compile(
    r"wguide|mrm|detector|phasetherm|absorber|irsource|opticalport|optical|photonic",
    re.IGNORECASE,
)

_DECK_CACHE = {}


def _logical_lines(text):
    """Join continuation lines that start with + to the previous line."""
    out = []
    for raw in text.splitlines():
        if raw.startswith("+") and out:
            out[-1] = out[-1].rstrip() + " " + raw[1:].strip()
        else:
            out.append(raw)
    return out


def parse_subckt(path, cell=None):
    """Return {'name': str, 'pins': [str]}, or None if no .SUBCKT is found."""
    text = Path(path).read_text(encoding="utf-8", errors="replace")
    found = []
    for line in _logical_lines(text):
        m = re.match(r"^\s*\.SUBCKT\s+(\S+)\s*(.*)$", line, re.IGNORECASE)
        if not m:
            continue
        name = m.group(1)
        pins = [p for p in re.split(r"\s+", m.group(2).strip()) if p]
        pins = [p.strip("\\") for p in pins]
        found.append({"name": name, "pins": pins})
    if not found:
        return None
    if cell:
        for item in found:
            if item["name"].lower() == cell.lower():
                return item
    return found[0]


def parse_globals(path):
    """Return nets declared by .GLOBAL in a CDL file, keeping file order."""
    names = []
    try:
        text = Path(path).read_text(encoding="utf-8", errors="replace")
    except OSError:
        return names
    for line in _logical_lines(text):
        m = re.match(r"^\s*\.GLOBAL\s+(.*)$", line, re.IGNORECASE)
        if not m:
            continue
        for name in re.split(r"\s+", m.group(1).strip()):
            name = name.strip("\\")
            if name and name not in names:
                names.append(name)
    return names


def normalize_net_name(name):
    """Normalize a pin/net name for matching only (never for output)."""
    base = (name or "").strip().strip("\\").strip()
    base = base.split("/")[-1]
    base = base.strip("!")
    base = re.sub(r"<[^>]*>$|\[[^\]]*\]$|\([^)]*\)$", "", base)
    base = re.sub(r"[-.:]", "_", base)
    return base.strip("_").upper()


def _name_kind(base):
    if _SUBSTRATE_NAME_RE.match(base):
        return "substrate"
    if _GROUND_NAME_RE.match(base):
        return "ground"
    if _POWER_NAME_RE.match(base):
        return "power"
    return None


def _classify_normalized(base):
    """Return (kind, reason) for a normalized name, or (None, None)."""
    kind = _name_kind(base)
    if kind:
        return kind, "name"
    tokens = [t for t in base.split("_") if t]
    for token in tokens:
        if token in _SUBSTRATE_TOKENS:
            return "substrate", "token"
        if token in _SUPPLY_TOKENS:
            return ("ground" if token in ("VSS", "GND") else "power"), "token"
        kind = _name_kind(token)
        if kind:
            return kind, "token"
    return None, None


def _has_control_suffix(base):
    tokens = [t for t in base.split("_") if t]
    return bool(tokens) and tokens[-1] in _CONTROL_SUFFIXES


def _tokens(text):
    try:
        return shlex.split(text, posix=True)
    except ValueError:
        return [t.strip('"\'') for t in text.split() if t.strip('"\'')]


def _calibre_regex(pattern):
    """Translate a Calibre LVS name pattern (? = one char, * = any run)."""
    out = []
    for ch in pattern:
        if ch == "?":
            out.append(".")
        elif ch == "*":
            out.append(".*")
        else:
            out.append(re.escape(ch))
    return re.compile("^" + "".join(out) + "$", re.IGNORECASE)


def parse_deck_supplies(deck_path):
    """Read POWER_NAMES/GROUND_NAMES from the LVS deck.

    Returns {'power': [pattern], 'ground': [pattern]}. Quoted lists and
    VARIABLE indirection are both supported; the last definition wins.
    """
    result = {"power": [], "ground": []}
    if not deck_path:
        return result
    path = Path(deck_path)
    try:
        st = path.stat()
    except OSError:
        return result
    key = (str(path), st.st_mtime_ns, st.st_size)
    if key in _DECK_CACHE:
        return _DECK_CACHE[key]

    try:
        text = path.read_text(encoding="utf-8", errors="replace")
    except OSError:
        return result

    variables = {}
    directives = []
    for line in _logical_lines(text):
        m = re.match(r"^\s*VARIABLE\s+(\S+)\s+(.*)$", line, re.IGNORECASE)
        if m:
            variables[m.group(1)] = _tokens(m.group(2))
            continue
        m = re.match(r"^\s*LVS\s+(POWER|GROUND)\s+NAME\s+(.*)$", line, re.IGNORECASE)
        if m:
            directives.append((m.group(1).lower(), m.group(2).strip()))

    for kind, rest in directives:
        names = _tokens(rest)
        if len(names) == 1 and names[0] in variables:
            names = variables[names[0]]
        for name in names:
            if not name:
                continue
            result[kind].append(name)
            # CDL exporters sometimes drop the trailing "!" of global nets.
            if name.endswith("!") and len(name) > 2:
                result[kind].append(name.rstrip("!"))
    _DECK_CACHE[key] = result
    return result


def _deck_match(candidates, patterns):
    if not patterns:
        return None
    regs = [_calibre_regex(p) for p in patterns]
    for raw, norm in candidates:
        for reg in regs:
            if reg.match(raw) or reg.match(norm):
                return True
    return False


def _config_regexes(values):
    out = []
    for value in values or []:
        value = str(value).strip()
        if not value:
            continue
        try:
            out.append(re.compile(r"^(?:%s)$" % value, re.IGNORECASE))
        except re.error:
            out.append(re.compile(r"^%s$" % re.escape(value), re.IGNORECASE))
    return out


def detect_power_info(pins, cfg=None):
    """Classify top-level pins as power / ground / substrate candidates.

    Returns {'nets': [...], 'candidates': [...]} where candidates carry the
    net name, kind, source (deck / name / config), confidence and any suspect
    reason. Nets with a suspect reason are listed separately below the form
    and are never selected automatically.
    """
    cfg = cfg or {}
    deck = parse_deck_supplies(cfg.get("lvs_deck"))
    aliases = _config_regexes(cfg.get("power_aliases"))
    excludes = _config_regexes(cfg.get("power_excludes"))

    candidates = []
    for pin in pins:
        if not pin:
            continue
        norm = normalize_net_name(pin)
        raw_variants = [(pin, norm)]
        stripped = pin.strip("!").split("/")[-1]
        if stripped and stripped != pin:
            raw_variants.append((stripped, norm))

        kind = None
        source = ""
        confidence = "high"
        suspect = ""
        reason = ""

        if any(reg.match(pin) or reg.match(norm) for reg in excludes):
            continue

        explicit = any(reg.match(pin) or reg.match(norm) for reg in aliases)
        if explicit:
            kind, _ = _classify_normalized(norm)
            kind = kind or "power"
            source, confidence = "config", "high"
        else:
            is_power = _deck_match(raw_variants, deck["power"])
            is_ground = _deck_match(raw_variants, deck["ground"])
            if is_power or is_ground:
                kind = "ground" if is_ground and not is_power else "power"
                source, confidence = "deck", "high"
            else:
                kind, reason = _classify_normalized(norm)
                if kind:
                    source, confidence = "name", "medium"

        if not kind:
            leading = re.match(r"^(\d+)(.+)$", norm)
            if leading:
                kind2, reason2 = _classify_normalized(leading.group(2))
                if kind2:
                    kind, source, reason = kind2, "name", reason2 or "token"
                    confidence = "low"
                    suspect = "leading digit (Calibre may read it as 0)"
            if suspect:
                pass
            else:
                continue

        if not explicit and _has_control_suffix(norm):
            suspect = "looks like a control/status signal, not a supply"

        candidates.append({
            "name": pin,
            "kind": kind,
            "source": source,
            "confidence": confidence,
            "reason": reason,
            "suspect": suspect,
        })

    seen = set()
    unique = []
    for item in candidates:
        if item["name"] in seen:
            continue
        seen.add(item["name"])
        unique.append(item)

    nets = [c["name"] for c in unique if not c["suspect"]]
    return {"nets": nets, "candidates": unique}


def detect_power_nets(pins, cfg=None):
    """Return power/ground/substrate nets by deck names, then common names.

    Never invents a net: when nothing matches, the list is empty and the UI
    asks the user to fill POWER_NETS manually.
    """
    return detect_power_info(pins, cfg)["nets"]


def parse_spf_subckt(path):
    """Parse the .SUBCKT line of a DSPF file; DSPF may also use continuations."""
    return parse_subckt(path)


def is_photonic(spf_path):
    text = Path(spf_path).read_text(encoding="utf-8", errors="replace")
    return bool(PHOTONIC_RE.search(text))
