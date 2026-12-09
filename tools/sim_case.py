#!/usr/bin/env python3
"""Run one Spectre testbench for a standard cell (pre-layout or DSPF view).

The deck ties VSS to 0, drives a 5 ps-edge input, and measures delay, output
swing and average VDD current.  Results land in ``result.json`` next to the
deck; the raw PSF stays for waveform checks.

Usage:
  sim_case.py --netlist <flat.sp|design.dspf> --cell <cell> --mode spice|dspf \
              --outdir <dir> [--period 2n] [--stop 12n] [--vdd 1.0] [--cl 4f] \
              [--temp 27] [--mt 8]
"""

import argparse
import json
import re
import subprocess
import sys
from pathlib import Path

MODEL = ("/opt/pdk/TSMC/tsmc28n/1p9m6x1z1u_2v5/models/spectre/"
         "crn28ull_1d8_elk_v1d8_2p2_shrink0d9_embedded_usage.scs")

INV_PORTS = ["A", "VDD", "VSS", "Y"]
COUNTER_PORTS = (["CK", "DN", "EN", "ENB"] +
                 ["Q<%d>" % i for i in range(8)] +
                 ["QB<%d>" % i for i in range(8)] +
                 ["RST", "UP", "VDD", "VSS"])

UNITS = {"f": 1e-15, "p": 1e-12, "n": 1e-9, "u": 1e-6, "m": 1e-3, "": 1.0}


def seconds(text):
    text = str(text).strip()
    match = re.match(r"^([0-9.eE+-]+)([fpnum]?)$", text)
    if not match:
        raise SystemExit("bad time value %r" % text)
    return float(match.group(1)) * UNITS[match.group(2)]


def san(name):
    return re.sub(r"[^0-9A-Za-z_]+", "_", name).strip("_")


def subckt_ports(path):
    out = []
    capture = False
    seen_name = False
    for raw in Path(path).read_text(encoding="utf-8", errors="replace").splitlines():
        line = raw.rstrip()
        low = line.lower().lstrip()
        if low.startswith(".subckt"):
            capture = True
            line = line.lstrip()[8:]
        elif capture and line.lstrip().startswith("+"):
            line = line.lstrip()[1:]
        elif capture:
            break
        if capture:
            tokens = line.split()
            if not seen_name:
                tokens = tokens[1:]  # drop the subckt name
                seen_name = True
            out.extend(tokens)
    return out


def stimulus(cell, args):
    """Sources, load and delay measures for the cell."""
    period = float(seconds(args.period))
    half = "%.6gn" % (period / 2.0 * 1e9)
    delay = "%.6gn" % (period / 4.0 * 1e9)
    v = args.vdd
    half_v = "%.6g" % (float(v) / 2.0)
    if "INV" in cell:
        src = [
            "VA A 0 PULSE(0 %s %s 5p 5p %s %s)" % (v, delay, half, args.period),
            "CL Y 0 %s" % args.cl,
        ]
        measures = {
            "tphl": "TRIG v(A) VAL=%s RISE=1 TARG v(Y) VAL=%s FALL=1" % (half_v, half_v),
            "tplh": "TRIG v(A) VAL=%s FALL=1 TARG v(Y) VAL=%s RISE=1" % (half_v, half_v),
        }
        monitor = "Y"
    else:
        src = [
            "VCK CK 0 PULSE(0 %s %s 5p 5p %s %s)" % (v, delay, half, args.period),
            "VUP UP 0 %s" % v,
            "VDN DN 0 0",
            "VEN EN 0 %s" % v,
            "VENB ENB 0 0",
            "VRST RST 0 0",
        ]
        measures = {
            "tcq_r": "TRIG v(CK) VAL=%s RISE=1 TARG v(Q_0) VAL=%s RISE=1" % (half_v, half_v),
            "tcq_f": "TRIG v(CK) VAL=%s RISE=2 TARG v(Q_0) VAL=%s FALL=1" % (half_v, half_v),
            "q0_period": "TRIG v(Q_0) VAL=%s RISE=2 TARG v(Q_0) VAL=%s RISE=3"
                         % (half_v, half_v),
        }
        monitor = "Q_0"
    return src, measures, monitor


def build_deck(args, cell, ports):
    lines = [
        "simulator lang=spectre",
        "global 0",
        'include "%s" section=TTMacro_MOS_MOSCAP' % MODEL,
        'include "%s" section=TT_RES_BIP_DIO_DISRES' % MODEL,
    ]
    if args.mode == "dspf":
        lines.append('dspf_include "%s"' % args.netlist)
    lines.extend([
        "simulator lang=spice",
        '.include "%s"' % args.netlist if args.mode == "spice" else "",
        ".temp %s" % args.temp,
        "VDD VDD 0 %s" % args.vdd,
        "VSS VSS 0 0",
    ])
    lines = [line for line in lines if line]
    src, measures, monitor = stimulus(cell, args)
    lines.extend(src)
    if args.mode == "dspf":
        lines.append("XDUT %s %s" % (" ".join(san(p) for p in ports), cell))
    lines.append(".tran 1p %s" % args.stop)
    lines.extend(".measure tran %s %s" % (k, v) for k, v in measures.items())
    start = "%.6gn" % (float(seconds(args.stop)) / 2 * 1e9)
    lines.append(".measure tran iavg AVG i(VDD) FROM=%s TO=%s" % (start, args.stop))
    lines.append(".measure tran vmax MAX v(%s) FROM=%s TO=%s" % (monitor, start, args.stop))
    lines.append(".measure tran vmin MIN v(%s) FROM=%s TO=%s" % (monitor, start, args.stop))
    lines.append(".end")
    return "\n".join(lines) + "\n"


def parse_measure(path):
    out = {}
    if not Path(path).is_file():
        return out
    for line in Path(path).read_text(encoding="utf-8", errors="replace").splitlines():
        if "=" not in line:
            continue
        name, _, value = line.partition("=")
        name = name.strip()
        try:
            out[name] = float(value.strip())
        except ValueError:
            out[name] = value.strip()
    return out


def main(argv):
    ap = argparse.ArgumentParser()
    ap.add_argument("--netlist", required=True)
    ap.add_argument("--cell", required=True)
    ap.add_argument("--mode", choices=["spice", "dspf"], required=True)
    ap.add_argument("--outdir", required=True)
    ap.add_argument("--period", default="2n")
    ap.add_argument("--stop", default="12n")
    ap.add_argument("--vdd", default="1.0")
    ap.add_argument("--cl", default="4f")
    ap.add_argument("--temp", default="27")
    ap.add_argument("--mt", default="8")
    args = ap.parse_args(argv)

    outdir = Path(args.outdir)
    outdir.mkdir(parents=True, exist_ok=True)
    ports = subckt_ports(args.netlist) if args.mode == "dspf" else (
        INV_PORTS if "INV" in args.cell else COUNTER_PORTS)
    deck = build_deck(args, args.cell, ports)
    (outdir / "tb.scs").write_text(deck, encoding="utf-8")

    raw = outdir / "raw"
    if raw.exists():
        subprocess.run(["rm", "-rf", str(raw)], check=False)
    cmd = ["spectre", "tb.scs", "-raw", str(raw), "-format", "psfascii",
           "+mt=%s" % args.mt, "-64"]
    proc = subprocess.run(cmd, cwd=str(outdir), stdout=subprocess.PIPE,
                          stderr=subprocess.STDOUT, text=True)
    (outdir / "spectre.out").write_text(proc.stdout, encoding="utf-8", errors="replace")
    measures = parse_measure(outdir / "tb.measure")

    result = {
        "netlist": str(Path(args.netlist).resolve()),
        "cell": args.cell, "mode": args.mode,
        "period": args.period, "stop": args.stop,
        "vdd": float(args.vdd), "temp": float(args.temp),
        "status": "ok" if proc.returncode == 0 else "failed",
        "returncode": proc.returncode,
        "measures": measures,
    }
    delays = [measures.get(k) for k in ("tphl", "tplh", "tcq_r", "tcq_f")]
    delays = [d for d in delays if isinstance(d, float) and d > 0]
    if delays:
        result["delay_max"] = max(delays)
    if isinstance(measures.get("iavg"), float):
        result["energy_per_cycle"] = abs(measures["iavg"]) * float(args.vdd) * seconds(args.period)
    (outdir / "result.json").write_text(json.dumps(result, indent=2), encoding="utf-8")
    print(json.dumps(result["measures"], ensure_ascii=False))
    print("status=%s rc=%s" % (result["status"], proc.returncode))
    return 0 if proc.returncode == 0 else 1


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
