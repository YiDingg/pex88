"""Write a reduced RC network as a Spectre subcircuit for spiceIn."""

import re
from pathlib import Path

from ..util import ToolError
from ..views import _cdl_ports
from .netlist import validate_cap_budget


def _spice_id(name, used):
    clean = re.sub(r"[^A-Za-z0-9_$]", "_", str(name or "n"))
    if not clean or clean[0].isdigit():
        clean = "n_" + clean
    base = clean
    serial = 1
    while clean in used and used[clean] != name:
        serial += 1
        clean = "%s_%d" % (base, serial)
    used[clean] = name
    return clean


def _ports(job, cell):
    ports = _cdl_ports(job, cell)
    return ports or []


def write_spectre(plan, job, cell, path, ground=None):
    validate_cap_budget(plan.reductions)
    if any(item.boundary_caps for item in plan.reductions.values()):
        raise ToolError("Partial RC network has boundary couplings; use reduced DSPF to preserve unreduced nets")
    path = Path(path)
    ports = _ports(job, cell)
    used = {}
    # Keep the top-level port names exactly as the CDL symbol expects.
    port_names = [_spice_id(p, used) for p in ports]
    ground = ground or plan.ground_net or "VSS"
    if str(ground) == "0":
        # DSPF sometimes names the reference node "0" while the CDL cell has a
        # VSS pin.  Return Cg to that pin so the generated subcircuit keeps its
        # ground connection when it is instantiated.
        aliases = ("VSS", "GND", "VSSA", "AVSS", "DGND")
        match = next((p for p in ports if p.upper() in aliases), None)
        ground = match or "0"
    lines = ["simulator lang=spectre", "global 0", ""]
    lines.append("subckt %s %s" % (cell, " ".join(port_names)))
    lines.append("")

    def node(name):
        # DSPF ground net "0" is Spectre's global ground, not a pin.
        if name == ground and str(name) == "0":
            return "0"
        return _spice_id(name, used)

    count = 0
    for net in sorted(plan.reductions.values(), key=lambda n: n.name):
        for node_a, node_b, ohm in net.r_edges:
            if ohm <= 0:
                continue
            count += 1
            lines.append("R%d (%s %s) resistor r=%g" % (
                count, node(node_a), node(node_b), ohm))
        for node_name, value in sorted(net.c_nodes.items()):
            if value <= 0:
                continue
            count += 1
            lines.append("Cg%d (%s %s) capacitor c=%g" % (
                count, node(node_name), ground, value))
        for other, value in net.couplings:
            if value <= 0 or net.name >= other:
                continue
            other_net = plan.reductions.get(other)
            if not other_net:
                continue
            count += 1
            lines.append("Cc%d (%s %s) capacitor c=%g" % (
                count, node(net.star), node(other_net.star), value))
    lines.append("ends %s" % cell)
    path.write_text("\n".join(lines) + "\n", encoding="utf-8")
    return path
