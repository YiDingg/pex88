#!/usr/bin/env python3
"""Simulation cost figure: wall time, memory, waveform and netlist size."""

import csv
import json
import os
from pathlib import Path

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt

ROOT = Path("/work/user1/PEX88_Compare_20261207")
SIM = ROOT / "sim"
OUT = SIM / "figures" / "fig8_sim_cost.png"
plt.rcParams.update({"font.family": "DejaVu Sans", "font.size": 9,
                     "figure.dpi": 200})

rows = list(csv.DictReader(open(SIM / "sim_cost.csv", encoding="utf-8")))
counter = {r["case"]: r for r in rows if r["job"] == "counter"}
views = {k: v for k, v in counter.items() if k not in ("pre", "post")}


def avg(keys):
    vals = [float(views[k]["elapsed_s"]) for k in keys]
    return sum(vals) / len(vals)


groups = [("CDL pre", float(counter["pre"]["elapsed_s"]), "#4C72B0"),
          ("full DSPF", float(counter["post"]["elapsed_s"]), "#DD8452"),
          ("ideal (avg)", avg([k for k in views if "_ideal_" in k]), "#55A868"),
          ("rc_sparse (avg)", avg([k for k in views if "_rc_sparse_" in k]),
           "#8172B3"),
          ("rc (avg)", avg([k for k in views if k.endswith(tuple("_k%d" % i for i in (0, 1, 3, 5))) and "_rc_" in k]),
           "#C44E52")]
post = float(counter["post"]["elapsed_s"])

fig, axes = plt.subplots(1, 2, figsize=(9.2, 3.6))
ax = axes[0]
names = [g[0] for g in groups][::-1]
vals = [g[1] for g in groups][::-1]
colors = [g[2] for g in groups][::-1]
bars = ax.barh(names, vals, color=colors, height=0.55)
for bar, val, name in zip(bars, vals, names):
    speed = post / val
    ax.text(val + 1, bar.get_y() + bar.get_height() / 2,
            "%.1f s (%.2fx)" % (val, speed), va="center", fontsize=8)
ax.set_xlim(0, 75)
ax.set_xlabel("Spectre wall time per run (s)")
ax.set_title("Counter: simulation time, 2 ns clock")

ax = axes[1]
cmap = {"rc": "#C44E52", "rc_sparse": "#8172B3", "ideal": "#55A868"}
for key, row in views.items():
    ground = "rc_sparse" if "_rc_sparse_" in key else ("ideal" if "_ideal_" in key else "rc")
    netlist = json.load(open(SIM / ("counter_" + key) / "result.json"))["netlist"]
    size = os.path.getsize(netlist) / 1e6 if os.path.isfile(netlist) else 0
    ax.scatter(size, float(row["elapsed_s"]), s=14, color=cmap[ground],
               alpha=0.75)
ax.axhline(post, color="#DD8452", ls="--", lw=1)
ax.text(2.55, post + 1, "full DSPF", color="#DD8452", fontsize=8)
ax.set_xlabel("Reduced netlist size (MB)")
ax.set_ylabel("Wall time (s)")
ax.set_title("Counter: time versus netlist size")
for ground, color in cmap.items():
    ax.scatter([], [], s=14, color=color, label=ground)
ax.legend(fontsize=7, loc="lower right")
ax.grid(alpha=0.25)
fig.tight_layout()
fig.savefig(OUT)
print("wrote", OUT)
