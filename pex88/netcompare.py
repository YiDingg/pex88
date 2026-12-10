"""Decide whether two DSPF/SPF netlists are the same circuit.

Parallel extraction renumbers nets and reorders elements between runs, so a
plain diff is useless for regression.  This module compares the *structure*:
every node gets a feature vector by iterative neighbourhood hashing
(Weisfeiler-Lehman), anchored on device pins and pins, and two netlists match
when their multisets of net fingerprints agree.

Tolerance is applied by quantising values before hashing: two resistors of
100.0 and 100.04 ohm land in the same bucket at 4 significant digits, which is
what a re-extraction usually reproduces.

Typical use::

    pex88 compare old.dspf new.dspf
"""

import hashlib
import math
import re
from collections import Counter, defaultdict

from .util import ToolError

_NET = re.compile(r"^\*\|NET\s+(\S+)\s+(\S+)")
_PIN = re.compile(r"^\*\|P\s+\((\S+)")
_DEV = re.compile(r"^\*\|I\s+\((\S+)\s+(\S+)\s+(\S+)")
_SUB = re.compile(r"^\*\|S\s+\((\S+)")
_RES = re.compile(r"^R(\S+)\s+(\S+)\s+(\S+)\s+(\S+)")
_CAP2 = re.compile(r"^C(\S+)\s+(\S+)\s+(\S+)\s+(\S+)")
_CAP1 = re.compile(r"^C(\S+)\s+(\S+)\s+(\S+)")

# Calibre writes lowercase suffixes, StarRC writes them uppercase (pF, fF);
# both spellings are accepted, plus the ohm forms StarRC emits for resistors.
_SCALE = {"": 1.0, "f": 1e-15, "pf": 1e-12, "nf": 1e-9, "uf": 1e-6,
          "mf": 1e-3, "af": 1e-18, "k": 1e3, "meg": 1e6, "g": 1e9,
          "ohm": 1.0, "ohms": 1.0, "kohm": 1e3, "megohm": 1e6}


def parse_value(text):
    """Return the SI value of a DSPF number such as ``0.0409378f``."""
    text = text.strip()
    match = re.match(r"^([-+]?[0-9.]+(?:[eE][-+]?[0-9]+)?)([a-zA-Z]*)$", text)
    if not match:
        raise ToolError("cannot parse DSPF value: %s" % text)
    number, suffix = match.groups()
    factor = _SCALE.get(suffix.lower())
    if factor is None:
        raise ToolError("unknown DSPF unit suffix %r in %s" % (suffix, text))
    return float(number) * factor


def quantise(value, digits=4):
    """Bucket a float by significant digits so tiny noise does not matter."""
    if value == 0:
        return "0"
    exponent = math.floor(math.log10(abs(value)))
    step = 10 ** (exponent - digits + 1)
    return "%.*g" % (digits, round(value / step) * step)


class Netlist:
    def __init__(self, path):
        self.path = str(path)
        self.nets = {}
        self.pins = defaultdict(list)
        self.devices = []
        self.subnodes = set()
        self.resistors = []
        self.caps = []

    def nodes(self):
        found = set(self.nets) | set(self.pins) | set(self.subnodes)
        for node, _inst, _pin in self.devices:
            found.add(node)
        for a, b, _value in self.resistors:
            found.update((a, b))
        for a, b, _value in self.caps:
            found.add(a)
            if b is not None:
                found.add(b)
        return found

    def summary(self):
        return {
            "path": self.path,
            "nets": len(self.nets),
            "pins": sum(len(v) for v in self.pins.values()),
            "devices": len(self.devices),
            "subnodes": len(self.subnodes),
            "resistors": len(self.resistors),
            "capacitors": len(self.caps),
        }


def parse(path):
    """Read a DSPF or SPF file into a :class:`Netlist`."""
    netlist = Netlist(path)
    current = None
    try:
        handle = open(path, "r", encoding="utf-8", errors="replace")
    except OSError as exc:
        raise ToolError("cannot read %s: %s" % (path, exc))
    with handle:
        for raw in handle:
            line = raw.strip()
            if not line or line.startswith("*"):
                match = _NET.match(line)
                if match:
                    current = match.group(1)
                    netlist.nets[current] = parse_value(match.group(2))
                    continue
                match = _PIN.match(line)
                if match and current is not None:
                    netlist.pins[current].append(match.group(1))
                    continue
                match = _DEV.match(line)
                if match:
                    netlist.devices.append((match.group(1), match.group(2),
                                            match.group(3)))
                    continue
                match = _SUB.match(line)
                if match:
                    netlist.subnodes.add(match.group(1))
                continue
            if line.startswith("+"):
                continue
            match = _RES.match(line)
            if match:
                netlist.resistors.append((match.group(2), match.group(3),
                                          parse_value(match.group(4))))
                continue
            match = _CAP2.match(line)
            if match:
                netlist.caps.append((match.group(2), match.group(3),
                                     parse_value(match.group(4))))
                continue
            match = _CAP1.match(line)
            if match:
                netlist.caps.append((match.group(2), None,
                                     parse_value(match.group(3))))
                continue
    if not netlist.nets and not netlist.resistors and not netlist.caps:
        raise ToolError("%s does not look like a DSPF/SPF netlist" % path)
    return netlist


def _hash(text):
    return hashlib.sha1(text.encode("utf-8")).hexdigest()[:16]


def fingerprints(netlist, rounds=5, digits=4):
    """Return {node: feature hash} after ``rounds`` neighbourhood rounds."""
    adj = defaultdict(list)
    for a, b, value in netlist.resistors:
        adj[a].append(("r", quantise(value, digits), b))
        adj[b].append(("r", quantise(value, digits), a))
    for a, b, value in netlist.caps:
        if b is not None:
            adj[a].append(("c", quantise(value, digits), b))
            adj[b].append(("c", quantise(value, digits), a))

    ground = defaultdict(list)
    for a, b, value in netlist.caps:
        if b is None:
            ground[a].append(quantise(value, digits))

    # Rounded geometry-free anchor: device pins, ports and ground capacitance.
    anchor = {}
    device_pins = defaultdict(list)
    for node, _inst, pin in netlist.devices:
        device_pins[node].append(pin)
    for node in netlist.nodes():
        parts = ["I:%s" % pin for pin in sorted(device_pins.get(node, []))]
        for pin in netlist.pins.get(node, []):
            parts.append("P:%s" % pin)
        for value in sorted(ground.get(node, [])):
            parts.append("Cg:%s" % value)
        if node in netlist.nets:
            parts.append("N")
        anchor[node] = _hash("|".join(sorted(parts)))

    feature = dict(anchor)
    for _ in range(rounds):
        updated = {}
        for node, base in feature.items():
            parts = [base]
            for kind, value, other in adj.get(node, []):
                parts.append("%s%s:%s" % (kind, value, feature.get(other, "")))
            updated[node] = _hash("|".join(sorted(parts)))
        feature = updated
    return feature


def _value_histogram(values, digits=4):
    return Counter(quantise(value, digits) for value in values)


def compare(path_a, path_b, rounds=5, digits=4):
    """Return a report dict; ``ok`` is True when the two netlists match."""
    a = parse(path_a)
    b = parse(path_b)
    fa = fingerprints(a, rounds=rounds, digits=digits)
    fb = fingerprints(b, rounds=rounds, digits=digits)

    def net_counter(netlist, features):
        counter = Counter()
        owners = defaultdict(list)
        for net, cap in netlist.nets.items():
            key = (features.get(net, ""), quantise(cap, digits))
            counter[key] += 1
            owners[key].append(net)
        return counter, owners

    ca, owners_a = net_counter(a, fa)
    cb, owners_b = net_counter(b, fb)

    missing = ca - cb
    extra = cb - ca
    total = sum(ca.values())

    ra = _value_histogram([v for _x, _y, v in a.resistors], digits)
    rb = _value_histogram([v for _x, _y, v in b.resistors], digits)
    cga = _value_histogram([v for _x, y, v in a.caps if y is None], digits)
    cgb = _value_histogram([v for _x, y, v in b.caps if y is None], digits)

    def names(counter, owners):
        out = []
        for key, count in counter.items():
            out.extend(owners[key][:count])
        return sorted(out)

    report = {
        "ok": not missing and not extra and ra == rb and cga == cgb,
        "a": a.summary(),
        "b": b.summary(),
        "nets_total": total,
        "nets_matched": total - sum(missing.values()),
        "nets_unmatched_a": sum(missing.values()),
        "nets_unmatched_b": sum(extra.values()),
        "resistors_match": ra == rb,
        "ground_caps_match": cga == cgb,
        "examples_a": [owners_a[key][0] for key in list(missing)[:5]],
        "examples_b": [owners_b[key][0] for key in list(extra)[:5]],
        "only_a": names(missing, owners_a),
        "only_b": names(extra, owners_b),
    }
    return report


def mapping(path_a, path_b, rounds=5, digits=4):
    """Suggest a node rename map when the two netlists are equivalent."""
    report = compare(path_a, path_b, rounds=rounds, digits=digits)
    if not report["ok"]:
        return report, {}
    a = parse(path_a)
    b = parse(path_b)
    fa = fingerprints(a, rounds=rounds, digits=digits)
    fb = fingerprints(b, rounds=rounds, digits=digits)
    buckets_a, buckets_b = defaultdict(list), defaultdict(list)
    for node, feature in fa.items():
        buckets_a[feature].append(node)
    for node, feature in fb.items():
        buckets_b[feature].append(node)
    rename = {}
    ambiguous = 0
    for feature, names in buckets_a.items():
        others = buckets_b.get(feature) or []
        if len(names) == 1 and len(others) == 1:
            rename[names[0]] = others[0]
        else:
            ambiguous += 1
    report["mapped"] = len(rename)
    report["ambiguous_groups"] = ambiguous
    return report, rename
