"""Write a reduced DSPF that keeps the original device instances and pins."""

import re
from pathlib import Path

_NET = re.compile(r"^\*\|NET\s+(\S+)(?:\s+(\S+))?\s*$", re.IGNORECASE)
_PIN = re.compile(r"^\*\|(I|P)\b", re.IGNORECASE)


def _fmt(value):
    if value == 0:
        return "0"
    return "%.8g" % value


def _tail_index(lines):
    for idx, line in enumerate(lines):
        if "instance section" in line.lower():
            return idx
    for idx, line in enumerate(lines):
        if line.strip().lower().startswith(".ends"):
            return idx
    return len(lines)


def _sections(lines, start, end):
    sections = []
    current = None
    for line in lines[start:end]:
        match = _NET.match(line.strip())
        if match:
            if current:
                sections.append(current)
            current = {"name": match.group(1), "header": line.rstrip("\n"),
                       "pins": [], "body": []}
            continue
        if current is None:
            continue
        if _PIN.match(line.strip()):
            current["pins"].append(line.rstrip("\n"))
        else:
            current["body"].append(line.rstrip("\n"))
    if current:
        sections.append(current)
    return sections


def render_reduced_dspf(source_path, reductions, ground_net="VSS"):
    """Return reduced DSPF text.

    ``reductions`` maps net name to :class:`NetReduction`.  Nets without a
    reduction are copied verbatim, so a partial plan is still a valid file.
    """
    source_path = Path(source_path)
    lines = source_path.read_text(encoding="utf-8", errors="replace").splitlines()
    first = next((i for i, line in enumerate(lines)
                  if _NET.match(line.strip())), None)
    if first is None:
        raise ValueError("No *|NET section in %s" % source_path)
    tail = _tail_index(lines)
    head = lines[:first]
    footer = lines[tail:]
    sections = _sections(lines, first, tail)
    star_of = {name: item.star for name, item in reductions.items()}
    out = list(head)

    for section in sections:
        name = section["name"]
        reduction = reductions.get(name)
        if reduction is None:
            out.append(section["header"])
            out.extend(section["pins"])
            out.extend(section["body"])
            continue
        out.append("*|NET %s %s" % (name, _fmt(reduction.total_c)))
        out.extend(section["pins"])
        if reduction.r_edges:
            for idx, (node_a, node_b, ohm) in enumerate(reduction.r_edges):
                if ohm < 0:
                    continue
                # A zero-ohm branch is a pin at the star centre.  Emit a
                # 1 mohm tie so the pin stays connected without asking
                # dspf2oa to build a zero-ohm element.
                out.append("R%s_%d %s %s %s" % (
                    re.sub(r"[^A-Za-z0-9_.$]", "_", name), idx,
                    node_a, node_b, _fmt(max(ohm, 0.001))))
        else:
            for idx, (terminal, branch) in enumerate(
                    zip(reduction.terminals, reduction.branch_r)):
                if branch < 0:
                    continue
                out.append("R%s_%d %s %s %s" % (
                    re.sub(r"[^A-Za-z0-9_.$]", "_", name), idx,
                    terminal, reduction.star, _fmt(max(branch, 0.001))))
        for idx, (alias, rep) in enumerate(reduction.aliases):
            # A 1 mohm tie keeps a shorted pin electrically on the group
            # node without inventing a zero-ohm element for dspf2oa.
            out.append("R%s_tie%d %s %s 0.001" % (
                re.sub(r"[^A-Za-z0-9_.$]", "_", name), idx, alias, rep))
        if reduction.c_nodes:
            for idx, (node, value) in enumerate(sorted(reduction.c_nodes.items())):
                if value <= 0:
                    continue
                out.append("Cg_%s_%d %s %s %s" % (
                    re.sub(r"[^A-Za-z0-9_.$]", "_", name), idx,
                    node, ground_net or "VSS", _fmt(value)))
        elif reduction.c_ground > 0:
            out.append("Cg_%s %s %s %s" % (
                re.sub(r"[^A-Za-z0-9_.$]", "_", name),
                reduction.star, ground_net or "VSS", _fmt(reduction.c_ground)))
        for other, value in reduction.couplings:
            if value <= 0 or name >= other:
                continue
            other_star = star_of.get(other)
            if not other_star:
                continue
            out.append("Cc_%s_%s %s %s %s" % (
                re.sub(r"[^A-Za-z0-9_.$]", "_", name),
                re.sub(r"[^A-Za-z0-9_.$]", "_", other),
                reduction.star, other_star, _fmt(value)))

    out.extend(footer)
    return "\n".join(out) + "\n"


def missing_nets(source_path, reductions):
    """Names of DSPF nets that were not reduced, for a diagnostic CSV."""
    lines = Path(source_path).read_text(encoding="utf-8", errors="replace").splitlines()
    names = []
    for line in lines:
        match = _NET.match(line.strip())
        if match:
            names.append(match.group(1))
    return [name for name in names if name not in reductions]
