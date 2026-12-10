"""Data model and numeric helpers for DSPF/SPF parasitic analysis.

The parser deliberately keeps the on-disk model small: one ``NetData`` per
net, with capacitor/resistor tuples.  Aggregated metrics live in
``metrics.py`` so the parser can stay a pure format reader.
"""

import math
from dataclasses import dataclass, field
from pathlib import Path
from typing import Dict, List, Optional, Tuple

# A capacitor is (node_a, node_b_or_None, farads, declared_kind).
# declared_kind is "ground", "couple" or "auto" (resolved from syntax).
Capacitor = Tuple[str, Optional[str], float, str]
Resistor = Tuple[str, str, float]


@dataclass
class DspfPin:
    """One ``*|I`` device-pin record from a DSPF net section.

    ``node`` is the RC node (for example ``M0:d``), while ``instance`` and
    ``pin`` identify the layout device terminal.  Keeping them separate is
    what makes schematic back-annotation possible.
    """

    node: str
    instance: str = ""
    pin: str = ""
    x: Optional[float] = None
    y: Optional[float] = None


@dataclass
class NetData:
    """One DSPF net section."""

    name: str
    total_c: float = 0.0
    capacitors: List[Capacitor] = field(default_factory=list)
    resistors: List[Resistor] = field(default_factory=list)
    terminals: List[str] = field(default_factory=list)
    subnodes: List[str] = field(default_factory=list)
    pins: List[DspfPin] = field(default_factory=list)
    coords: Dict[str, Tuple[float, float]] = field(default_factory=dict)
    total_c_declared: bool = False
    _terminal_seen: set = field(default_factory=set, repr=False)
    _subnode_seen: set = field(default_factory=set, repr=False)
    _pin_seen: set = field(default_factory=set, repr=False)

    def add_terminal(self, node):
        if node not in self._terminal_seen:
            self._terminal_seen.add(node)
            self.terminals.append(node)

    def add_subnode(self, node):
        if node not in self._subnode_seen:
            self._subnode_seen.add(node)
            self.subnodes.append(node)

    def add_pin(self, pin):
        key = (pin.node, pin.instance, pin.pin)
        if key not in self._pin_seen:
            self._pin_seen.add(key)
            self.pins.append(pin)

    def node_names(self):
        seen = set()
        for node_a, node_b, _ in self.resistors:
            if node_a not in seen:
                seen.add(node_a)
                yield node_a
            if node_b not in seen:
                seen.add(node_b)
                yield node_b
        for a, _, _, _ in self.capacitors:
            if a not in seen:
                seen.add(a)
                yield a
        for node in self.terminals:
            if node not in seen:
                seen.add(node)
                yield node
        for node in self.subnodes:
            if node not in seen:
                seen.add(node)
                yield node


@dataclass
class DspfMeta:
    design: str = ""
    vendor: str = ""
    program: str = ""
    version: str = ""
    date: str = ""
    ground_net: str = ""
    temp_nominal: Optional[float] = None
    temp_circuit: Optional[float] = None


@dataclass
class ParsedDspf:
    path: Path
    meta: DspfMeta
    nets: Dict[str, NetData]
    node_net: Dict[str, str]
    warnings: List[str]
    bytes: int
    mtime: float
    line_count: int = 0


# DSPF values use a trailing engineering suffix.  In DSPF the lower-case
# ``f`` means femto (a 0.15 fF net is written ``0.150693f``), not farad.
_SUFFIX = {
    "": 1.0,
    "f": 1e-15, "ff": 1e-15,
    "a": 1e-18, "af": 1e-18,
    "p": 1e-12, "pf": 1e-12,
    "n": 1e-9, "nf": 1e-9,
    "u": 1e-6, "uf": 1e-6,
    "m": 1e-3, "mf": 1e-3,
    "k": 1e3,
    "meg": 1e6,
    "g": 1e9,
    "ohm": 1.0, "ohms": 1.0, "kohm": 1e3, "megohm": 1e6,
}


def parse_value(text):
    """Parse ``1.23e-4``, ``0.15f``, ``7.6PF`` or ``1.2k``.

    Returns a float in base units (farad or ohm).  Raises ValueError for a
    token that is not a DSPF number so the caller can add a warning.
    """
    token = (text or "").strip().strip(",;")
    if not token:
        raise ValueError("empty value")
    # Split the numeric prefix from the suffix without accepting ``1e`` as a
    # suffix.  float() handles the exponent; the suffix starts at the first
    # character after the number.
    i = 0
    n = len(token)
    while i < n and token[i] in "+-":
        i += 1
    while i < n and token[i].isdigit():
        i += 1
    if i < n and token[i] == ".":
        i += 1
        while i < n and token[i].isdigit():
            i += 1
    if i < n and token[i] in "eE":
        j = i + 1
        if j < n and token[j] in "+-":
            j += 1
        if j < n and token[j].isdigit():
            i = j + 1
            while i < n and token[i].isdigit():
                i += 1
    number = token[:i]
    suffix = token[i:].strip().lower()
    if not number:
        raise ValueError("not a number: %s" % token)
    try:
        value = float(number)
    except ValueError:
        raise ValueError("not a number: %s" % token)
    if suffix not in _SUFFIX:
        raise ValueError("unknown suffix %r in %s" % (suffix, token))
    result = value * _SUFFIX[suffix]
    if not math.isfinite(result):
        raise ValueError("non-finite value: %s" % token)
    return result


def is_number(text):
    try:
        parse_value(text)
        return True
    except ValueError:
        return False


def coord_of(tokens):
    """Return (x, y) from the last two numeric tokens of a DSPF record."""
    nums = []
    for token in tokens:
        try:
            nums.append(float(token))
        except (TypeError, ValueError):
            continue
    if len(nums) >= 2:
        return nums[-2], nums[-1]
    return None


def cap_kind(name, node_b):
    """Classify a capacitor from its element name and field count.

    ``*|CAP`` sections and StarRC/Calibre use different prefixes:
    Cg / cg / plain C = ground, Cc / cc / C2 = coupling.  A missing second
    node is always a ground capacitor.
    """
    if node_b is None:
        return "ground"
    low = (name or "").lower()
    if low.startswith("cg"):
        return "ground"
    if low.startswith(("cc", "c2", "cx")):
        return "couple"
    return "auto"
