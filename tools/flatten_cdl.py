#!/usr/bin/env python3
"""Flatten a hierarchical auCdl netlist into one SPICE netlist for Spectre.

The auCdl export writes ``.SUBCKT`` blocks whose instances use the CDL form
``Xname n1 n2 ... / subckt``.  Spectre's SPICE reader does not accept that
slash form, and the top cell only carries instances, so this tool expands the
hierarchy itself and emits transistor lines with unique node names.

Usage: flatten_cdl.py <in.cdl> <top_cell> <out.sp>
"""

import re
import sys
from pathlib import Path


def sanitize(name):
    return re.sub(r"[^0-9A-Za-z_]+", "_", name).strip("_")


def read_blocks(path):
    lines = Path(path).read_text(encoding="utf-8", errors="replace").splitlines()
    blocks = {}
    top = None
    current = None
    for raw in lines:
        line = raw.strip()
        if not line or line.startswith("*") or line.startswith("."):
            head = line.split()
            if head[:1] and head[0].upper() == ".SUBCKT":
                name = head[1]
                ports = head[2:]
                current = {"ports": ports, "devices": [], "insts": []}
                blocks[name] = current
                if top is None:
                    top = name
            elif head[:1] and head[0].upper() == ".ENDS":
                current = None
            continue
        if current is None:
            continue
        token = line.split()
        if token[0][0] in "Mm":
            current["devices"].append(line)
        elif token[0][0] in "Xx":
            current["insts"].append(line)
    return blocks, top


def instance(line):
    """Split an X line into (instance name, nodes, subckt)."""
    tokens = line.split()
    name = tokens[0]
    rest = tokens[1:]
    if "/" in rest:
        cut = rest.index("/")
        nodes, sub = rest[:cut], rest[cut + 1:]
        subckt = sub[0] if sub else ""
    else:
        nodes, subckt = rest[:-1], rest[-1]
    return name, nodes, subckt


def flatten(blocks, cell, mapping, prefix, out, depth=0):
    if cell not in blocks:
        raise SystemExit("missing subckt %s" % cell)
    block = blocks[cell]
    ports = block["ports"]
    if len(ports) != len(mapping):
        raise SystemExit("%s: %d ports but %d nodes" % (cell, len(ports), len(mapping)))
    local = {sanitize(p): n for p, n in zip(ports, mapping)}
    if depth > 40:
        raise SystemExit("hierarchy too deep at %s" % cell)

    def node(name):
        clean = sanitize(name)
        if clean in local:
            return local[clean]
        return prefix + clean

    for dev in block["devices"]:
        tokens = dev.split()
        # M name drained gate source bulk model ...
        new = [prefix + sanitize(tokens[0]), node(tokens[1]), node(tokens[2]),
               node(tokens[3]), node(tokens[4])] + tokens[5:]
        out.append(" ".join(new))
    for inst in block["insts"]:
        name, nodes, sub = instance(inst)
        if sub not in blocks:
            raise SystemExit("%s: unknown subckt %s" % (cell, sub))
        flatten(blocks, sub, [node(n) for n in nodes],
                prefix + sanitize(name) + "_", out, depth + 1)


def main(argv):
    if len(argv) != 3:
        raise SystemExit(__doc__)
    src, top, dst = argv
    blocks, first = read_blocks(src)
    top = top or first
    out = []
    ports = [sanitize(p) for p in blocks[top]["ports"]]
    flatten(blocks, top, ports, "n_", out)
    Path(dst).write_text("\n".join(out) + "\n", encoding="utf-8")
    print("%s: %d devices, %d lines" % (dst, len(out), len(out)))
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
