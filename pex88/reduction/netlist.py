"""Write a reduced DSPF that keeps the original device instances and pins."""

import math
import re
from collections import Counter
from pathlib import Path

from ..parasitics import dspf
from ..parasitics.model import cap_kind
from ..util import ToolError
from .graph import _owner, _reference, cap_close, cap_inventory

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
                       "pins": [], "raw": []}
            continue
        if current is None:
            continue
        current["raw"].append(line)
        if _PIN.match(line.strip()):
            current["pins"].append(line)
    if current:
        sections.append(current)
    return sections


def validate_cap_budget(reductions):
    """Check the exact C contributions the DSPF writer will emit."""
    edges = Counter()
    for name, item in reductions.items():
        grounded = list(item.c_nodes.values()) if item.c_nodes else [item.c_ground]
        retained = [value for _, value in item.couplings]
        for a, b, value, other in item.boundary_caps:
            if not a or not b or other == name or other in reductions or value <= 0:
                raise ToolError("Capacitance budget unresolved: invalid boundary CC on %s/%s" % (name, other))
            retained.append(value)
        values = grounded + retained + [item.total_c, item.c_ground]
        if any(not math.isfinite(value) or value < 0 for value in values):
            raise ToolError("Capacitance budget mismatch on %s: invalid reduced value" % name)
        if (not cap_close(math.fsum(grounded), item.c_ground)
                or not cap_close(math.fsum(grounded + retained), item.total_c)):
            raise ToolError("Capacitance budget mismatch on %s: reduced Cg + CC does not close" % name)
        for other, value in item.couplings:
            if other == name or other not in reductions or not reductions[other].star:
                raise ToolError("Capacitance budget unresolved: %s couples to %s" % (name, other))
            edges[name, other, value] += 1
    for (name, other, value), count in edges.items():
        if edges[other, name, value] != count:
            raise ToolError("Capacitance budget unresolved: asymmetric reduced CC on %s/%s" % (name, other))


def _cap_crosses_boundary(line, owners, reductions, ground):
    fields = line.strip().split()
    if not fields:
        return False
    if fields[0].upper() == "*|CAP":
        fields = line.strip()[5:].replace("(", " ").replace(")", " ").split()
    elif not fields[0].lower().startswith("c"):
        return False
    if len(fields) != 4:
        return False
    element, a, b, _ = fields
    kind = cap_kind(element, b)
    return (not _reference(a, ground, kind) and not _reference(b, ground, kind)
            and (_owner(a, owners) in reductions or _owner(b, owners) in reductions))


def _boundary_source(source_path, reductions, ground):
    parsed = dspf.parse(source_path)
    owners, _, external = cap_inventory(parsed, ground)
    for name, item in reductions.items():
        expected = Counter(edge for edge in external[name] if edge[3] not in reductions)
        if Counter(item.boundary_caps) != expected:
            raise ToolError("Capacitance budget unresolved: boundary CC changed on %s" % name)
    return owners


def render_reduced_dspf(source_path, reductions, ground_net="VSS"):
    """Return reduced DSPF text.

    ``reductions`` maps net name to :class:`NetReduction`.  Nets without a
    reduction are copied with only boundary capacitor records replaced.
    """
    validate_cap_budget(reductions)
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
    boundary_nets = {other for item in reductions.values()
                     for _, _, _, other in item.boundary_caps}
    owners = _boundary_source(source_path, reductions, ground_net) if boundary_nets else {}
    out = list(head)

    for index, section in enumerate(sections):
        name = section["name"]
        reduction = reductions.get(name)
        if reduction is None:
            out.append(section["header"])
            out.extend(line for line in section["raw"]
                       if name not in boundary_nets or not _cap_crosses_boundary(
                           line, owners, reductions, ground_net))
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
        emitted_nodes = ({reduction.star, *reduction.terminals, *reduction.c_nodes}
                         | {node for a, b, _ in reduction.r_edges for node in (a, b)})
        for idx, (local, remote, value, _) in enumerate(reduction.boundary_caps):
            out.append("Cc_boundary_%d_%d %s %s %.17g" % (
                index, idx, local if local in emitted_nodes else reduction.star,
                remote, value))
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
