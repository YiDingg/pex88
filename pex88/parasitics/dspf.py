"""Streaming reader for DSPF 1.3/1.5 and StarRC SPF files.

Supported dialects (all observed in the lab's PEX88 jobs):

* StarRC SPF: ``Cg`` ground caps, ``C2`` coupling caps, ``PF`` suffixes.
* Calibre xRC: ``cg_`` / ``cc_`` caps, ``f`` suffixes.
* Calibre xACT: ``Cc_`` caps, often coupling to a shared substrate net.
* Standard DSPF: ``*|CAP`` / ``*|RES`` records with numeric ids.

The parser is intentionally tolerant: a malformed line becomes a warning,
not a failed job.  A file that cannot be opened or exceeds the size limit is
still an error; the caller turns that into a readable Web response.
"""

import re
from pathlib import Path

from .model import (DspfMeta, DspfPin, NetData, ParsedDspf,
                    cap_kind, coord_of, parse_value)

MAX_BYTES = 512 * 1024 * 1024
MAX_WARNINGS = 50

_HEADER = re.compile(r"^\*\|([A-Za-z_]+)\s*(.*)$")
_NET = re.compile(r"^\*\|NET\s+(\S+)(?:\s+(\S+))?\s*$", re.IGNORECASE)
_PIN = re.compile(r"^\*\|(I|S|P)\s*\(?\s*(\S+)\s*(.*?)\)?\s*$", re.IGNORECASE)
_TEMP = re.compile(r"^\*\s*(Nominal|Circuit)\s+Temperature:\s*([-+0-9.eE]+)",
                   re.IGNORECASE)


def _clean(text):
    return (text or "").strip().strip('"').strip()


def _warn(warnings, message):
    if len(warnings) < MAX_WARNINGS and message not in warnings:
        warnings.append(message)


def _tokens(text):
    return (text or "").replace("(", " ").replace(")", " ").split()


def _add_cap(net, name, fields, warnings):
    """Add a capacitor from fields after the element name."""
    if len(fields) == 2:
        a, value = fields
        b = None
        kind = "ground"
    elif len(fields) == 3:
        a, b, value = fields
        kind = cap_kind(name, b)
    else:
        _warn(warnings, "Ignored capacitor with %d fields: %s" % (len(fields), name))
        return
    try:
        farads = parse_value(value)
    except ValueError as exc:
        _warn(warnings, "Bad capacitor value on %s: %s" % (name, exc))
        return
    net.capacitors.append((a, b, farads, kind))


def _add_res(net, name, fields, warnings):
    if len(fields) < 3:
        _warn(warnings, "Ignored resistor with %d fields: %s" % (len(fields), name))
        return
    a, b, value = fields[0], fields[1], fields[2]
    try:
        ohms = parse_value(value)
    except ValueError as exc:
        _warn(warnings, "Bad resistor value on %s: %s" % (name, exc))
        return
    net.resistors.append((a, b, ohms))


def parse(path, max_bytes=MAX_BYTES):
    """Parse a DSPF/SPF file and return a :class:`ParsedDspf`.

    Raises ``OSError`` for unreadable files and ``ValueError`` when the file
    is larger than ``max_bytes``.  Syntax problems are collected as warnings.
    """
    path = Path(path)
    stat = path.stat()
    if stat.st_size > max_bytes:
        raise ValueError("DSPF is %.1f MB; analysis limit is %.1f MB" %
                         (stat.st_size / 1048576.0, max_bytes / 1048576.0))

    meta = DspfMeta()
    nets = {}
    node_net = {}
    warnings = []
    current = None
    line_count = 0

    with open(path, "r", encoding="utf-8", errors="replace") as handle:
        for line_count, raw in enumerate(handle, 1):
            line = raw.strip()
            if not line:
                continue

            header = _HEADER.match(line)
            if header:
                tag = header.group(1).upper()
                rest = header.group(2).strip()
                if tag == "NET":
                    match = _NET.match(line)
                    if not match:
                        _warn(warnings, "Malformed *|NET at line %d" % line_count)
                        continue
                    name, value = match.group(1), match.group(2)
                    current = nets.get(name)
                    if current is None:
                        current = NetData(name=name)
                        nets[name] = current
                    if value:
                        try:
                            current.total_c = parse_value(value)
                            current.total_c_declared = True
                        except ValueError as exc:
                            _warn(warnings, "Bad net capacitance on %s: %s" % (name, exc))
                    continue
                if tag in ("I", "S", "P"):
                    match = _PIN.match(line)
                    if not match or current is None:
                        _warn(warnings, "Orphan pin/subnode at line %d" % line_count)
                        continue
                    node = match.group(2)
                    fields = _tokens(match.group(3))
                    coord = coord_of(fields)
                    if coord:
                        current.coords[node] = coord
                    node_net.setdefault(node, current.name)
                    if tag == "I":
                        instance = fields[0] if fields else ""
                        pin = fields[1] if len(fields) > 1 else ""
                        current.add_pin(DspfPin(
                            node=node, instance=instance, pin=pin,
                            x=coord[0] if coord else None,
                            y=coord[1] if coord else None))
                        current.add_terminal(node)
                    elif tag == "P":
                        current.add_terminal(node)
                    else:
                        current.add_subnode(node)
                    continue
                if tag == "GROUND_NET":
                    meta.ground_net = _clean(rest.split()[0]) if rest else ""
                    continue
                if tag == "CAP":
                    if current is not None:
                        fields = _tokens(rest)
                        if fields:
                            _add_cap(current, fields[0], fields[1:], warnings)
                        else:
                            _warn(warnings, "Ignored capacitor record at line %d" % line_count)
                    continue
                if tag == "RES":
                    if current is not None:
                        fields = _tokens(rest)
                        if len(fields) >= 4:
                            name = fields[0]
                            _add_res(current, name, fields[1:], warnings)
                    continue
                key = {"DESIGN": "design", "VENDOR": "vendor",
                       "PROGRAM": "program", "VERSION": "version",
                       "DATE": "date"}.get(tag)
                if key:
                    setattr(meta, key, _clean(rest))
                continue

            if line.startswith("*"):
                if "instance section" in line.lower():
                    # Everything after this marker is a device instance list,
                    # not a parasitic element list.  Stop collecting elements
                    # until the next *|NET section (if any).
                    current = None
                    continue
                temp = _TEMP.match(line)
                if temp:
                    try:
                        value = float(temp.group(2))
                    except ValueError:
                        value = None
                    if temp.group(1).lower() == "nominal":
                        meta.temp_nominal = value
                    else:
                        meta.temp_circuit = value
                continue

            if current is None:
                continue

            tokens = line.split()
            if not tokens:
                continue
            name = tokens[0]
            low = name.lower()
            if low.startswith("r"):
                _add_res(current, name, tokens[1:], warnings)
            elif low.startswith("c"):
                _add_cap(current, name, tokens[1:], warnings)
            else:
                # Instance lines (xM0, + continuation) and subckt headers are
                # not parasitic elements; ignore them without noise.
                continue

    negative_r = sum(1 for net in nets.values() for _, _, r in net.resistors if r < 0)
    negative_c = sum(1 for net in nets.values() for _, _, c, _ in net.capacitors if c < 0)
    if negative_r:
        _warn(warnings, "%d negative resistor(s); some extractors emit these as a "
                        "reduction artifact, not necessarily a data error" % negative_r)
    if negative_c:
        _warn(warnings, "%d negative capacitor(s); check the extractor report" % negative_c)

    return ParsedDspf(path=path, meta=meta, nets=nets, node_net=node_net,
                      warnings=warnings, bytes=stat.st_size,
                      mtime=stat.st_mtime, line_count=line_count)
