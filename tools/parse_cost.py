#!/usr/bin/env python3
"""Collect simulation cost (time, memory, netlist and waveform size) per case."""

import csv
import json
import re
import subprocess
from pathlib import Path

ROOT = Path("/work/user1/PEX88_Compare_20261207")
SIM = ROOT / "sim"
OUT = SIM / "sim_cost.csv"

TIME = re.compile(r"Time used: CPU = ([0-9.]+) s, elapsed = ([0-9.]+) s")
MEM = re.compile(r"Peak memory used = ([0-9.]+) Mbytes")


def dir_size(path):
    total = 0
    for item in path.rglob("*"):
        if item.is_file():
            total += item.stat().st_size
    return total


def case_info(name):
    job = name.split("_", 1)[0]
    tag = name[len(job) + 1:]
    return job, tag


def main():
    rows = []
    for path in sorted(SIM.iterdir()):
        if not path.is_dir():
            continue
        log = path / "spectre.out"
        if not log.is_file():
            continue
        name = path.name
        job, tag = case_info(name)
        if job not in ("inv", "counter"):
            continue
        text = log.read_text(encoding="utf-8", errors="replace")
        times = TIME.findall(text)
        mem = MEM.findall(text)
        if not times:
            continue
        cpu, elapsed = float(times[-1][0]), float(times[-1][1])
        netlist = path / ("flat.sp" if tag == "pre" else "design.dspf")
        raw = path / "raw"
        rows.append({
            "job": job, "case": tag,
            "cpu_s": cpu, "elapsed_s": elapsed,
            "mem_MB": float(mem[-1]) if mem else "",
            "netlist_bytes": netlist.stat().st_size if netlist.is_file() else "",
            "raw_MB": round(dir_size(raw) / 1e6, 1) if raw.is_dir() else "",
        })
    with open(OUT, "w", newline="", encoding="utf-8") as fh:
        writer = csv.DictWriter(fh, fieldnames=list(rows[0].keys()))
        writer.writeheader()
        writer.writerows(rows)
    print("wrote %s (%d rows)" % (OUT, len(rows)))
    for job in ("inv", "counter"):
        sub = [r for r in rows if r["job"] == job]
        post = next(r for r in sub if r["case"] == "post")
        print("%s: post %.1f s / %.0f MB; views min %.1f max %.1f; pre %.1f"
              % (job, post["elapsed_s"], post["mem_MB"],
                 min(r["elapsed_s"] for r in sub if r["case"] not in ("pre", "post")),
                 max(r["elapsed_s"] for r in sub if r["case"] not in ("pre", "post")),
                 next(r["elapsed_s"] for r in sub if r["case"] == "pre")))


if __name__ == "__main__":
    main()
