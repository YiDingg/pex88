#!/usr/bin/env python3
"""Plots for the reduced-RC comparison (runs on pexhost, writes PNG files)."""

import csv
import json
from pathlib import Path

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
import numpy as np

ROOT = Path("/work/user1/PEX88_Compare_20261207")
SIM = ROOT / "sim"
OUT = SIM / "figures"
OUT.mkdir(parents=True, exist_ok=True)

ALGS = [("auto", "a"), ("star", "s"), ("tree", "t"), ("kstar", "k"),
        ("ticer_sparse", "x")]
GNDS = [("rc", "rc"), ("rc_sparse", "rs"), ("ideal", "id")]
KCC = [0, 1, 3, 5]

plt.rcParams.update({
    "font.family": "DejaVu Sans", "font.size": 9,
    "axes.titlesize": 10, "axes.labelsize": 9,
    "figure.dpi": 200,
})


def load_results():
    rows = {}
    with open(SIM / "sim_results.csv", encoding="utf-8") as fh:
        for row in csv.DictReader(fh):
            rows.setdefault(row["job"], {})[row["case"]] = row
    return rows


def load_fmax():
    values = {}
    path = SIM / "fmax" / "fmax_counter.csv"
    if not path.is_file():
        return values
    with open(path, encoding="utf-8") as fh:
        for row in csv.DictReader(fh):
            if row.get("fmax_GHz"):
                values[row["case"]] = float(row["fmax_GHz"])
    return values


def matrix(results, key, scale=1.0):
    grid = np.full((len(ALGS) * len(GNDS), len(KCC)), np.nan)
    for i, (alg, _) in enumerate(ALGS):
        for j, (gnd, _) in enumerate(GNDS):
            for k, kcc in enumerate(KCC):
                case = "%s_%s_k%d" % (alg, gnd, kcc)
                row = results.get(case)
                if row and row.get(key) not in (None, ""):
                    grid[i * len(GNDS) + j, k] = float(row[key]) * scale
    return grid


def heatmap(grid, title, label, path, fmt="%.1f"):
    fig, ax = plt.subplots(figsize=(4.6, 5.4))
    data = np.ma.masked_invalid(grid)
    im = ax.imshow(data, cmap="YlOrRd", aspect="auto")
    ax.set_xticks(range(len(KCC)))
    ax.set_xticklabels(["K=%d" % k for k in KCC])
    labels = []
    for alg, _ in ALGS:
        for gnd, gname in GNDS:
            labels.append("%s / %s" % (alg, gname))
    ax.set_yticks(range(len(labels)))
    ax.set_yticklabels(labels)
    for i in range(grid.shape[0]):
        for j in range(grid.shape[1]):
            if not np.isnan(grid[i, j]):
                ax.text(j, i, fmt % grid[i, j], ha="center", va="center",
                        fontsize=7, color="black")
    ax.set_xlabel("Coupling cap count K")
    ax.set_ylabel("Algorithm / ground mode")
    ax.set_title(title)
    cbar = fig.colorbar(im, ax=ax)
    cbar.set_label(label)
    fig.tight_layout()
    fig.savefig(path)
    plt.close(fig)


def baseline_bars(results):
    panels = [
        ("inv", "delay_max_ps", "INV_x2 delay (ps)", 1.0),
        ("inv", "energy_pJ", "INV_x2 energy per cycle (fJ)", 1000.0),
        ("counter", "delay_max_ps", "Counter tCQ (ps)", 1.0),
        ("counter", "energy_pJ", "Counter energy per cycle (pJ)", 1.0),
    ]
    fig, axes = plt.subplots(2, 2, figsize=(8.4, 6.2))
    for ax, (job, key, title, scale) in zip(axes.flat, panels):
        rows = results[job]
        pre = float(rows["pre"][key]) * scale
        post = float(rows["post"][key]) * scale
        views = [float(v[key]) * scale for k, v in rows.items()
                 if k not in ("pre", "post") and v.get(key)]
        best, worst = min(views), max(views)
        bars = [pre, post, best, worst]
        names = ["CDL pre", "full DSPF", "best RC view", "worst RC view"]
        ax.bar(names, bars, color=["#4C72B0", "#DD8452", "#55A868", "#C44E52"])
        for x, y in enumerate(bars):
            ax.text(x, y, "%.2f" % y, ha="center", va="bottom", fontsize=8)
        ax.set_title(title)
        ax.set_ylabel(title.split("(")[-1].rstrip(")"))
        ax.tick_params(axis="x", labelrotation=12)
        ax.grid(axis="y", alpha=0.25)
    fig.tight_layout()
    fig.savefig(OUT / "fig6_baselines.png")
    plt.close(fig)


def main():
    results = load_results()
    fmax = load_fmax()

    heatmap(matrix(results["counter"], "delay_max_ps"), "Counter tCQ (full clock tree)",
            "tCQ (ps)", OUT / "fig1_counter_tcq.png")
    heatmap(matrix(results["counter"], "energy_pJ"), "Counter energy per clock cycle",
            "Energy (pJ)", OUT / "fig2_counter_energy.png", "%.2f")
    heatmap(matrix(results["inv"], "delay_max_ps"), "INV_x2 propagation delay",
            "Delay (ps)", OUT / "fig3_inv_delay.png")
    heatmap(matrix(results["inv"], "energy_pJ", 1000.0), "INV_x2 energy per cycle",
            "Energy (fJ)", OUT / "fig4_inv_energy.png", "%.2f")
    fmax_bar(fmax)
    topology_scatter(results)
    baseline_bars(results)
    print("figures written to", OUT)


def fmax_bar(values):
    labels = ["CDL pre", "full DSPF", "RC views"]
    pre = values.get("pre", 0)
    post = values.get("post", 0)
    views = [v for k, v in values.items() if k not in ("pre", "post")]
    vals = [pre, post, min(views) if views else 0]
    fig, ax = plt.subplots(figsize=(4.4, 3.4))
    ax.bar(labels, vals, color=["#4C72B0", "#DD8452", "#55A868"], width=0.55)
    for x, y in enumerate(vals):
        text = "≥%.0f" % y if x == 0 and y >= 20 else "%.0f" % y
        ax.text(x, y, text, ha="center", va="bottom", fontsize=9)
    ax.set_ylim(0, 23)
    ax.set_ylabel("Fmax (GHz)")
    ax.set_title("Counter maximum clock frequency (sweep ceiling 20 GHz)")
    ax.grid(axis="y", alpha=0.25)
    fig.tight_layout()
    fig.savefig(OUT / "fig5_counter_fmax.png")
    plt.close(fig)


def topology_scatter(results):
    stats = {}
    with open(ROOT / "view_stats.csv", encoding="utf-8") as fh:
        for row in csv.DictReader(fh):
            if row["job"] == "counter":
                tag = "%s_%s_k%s" % (row["algorithm"], row["ground"],
                                     row["kcc"])
                stats[tag] = row
    colors = {"auto": "#4C72B0", "star": "#DD8452", "tree": "#55A868",
              "kstar": "#8172B3", "ticer_sparse": "#937860"}
    fig, ax = plt.subplots(figsize=(5.4, 3.8))
    for case, row in results["counter"].items():
        if case in ("pre", "post") or case not in stats:
            continue
        alg = stats[case]["algorithm"]
        ax.scatter(float(stats[case]["r"]), float(row["delay_max_ps"]),
                   s=18, color=colors.get(alg, "gray"), alpha=0.8,
                   label=alg)
    handles, labels = ax.get_legend_handles_labels()
    seen = dict(zip(labels, handles))
    ax.legend(seen.values(), seen.keys(), fontsize=7, loc="upper left")
    ax.set_xlabel("Reduced R elements in the view")
    ax.set_ylabel("tCQ (ps)")
    ax.set_title("Counter tCQ versus reduced resistor count")
    ax.grid(alpha=0.25)
    fig.tight_layout()
    fig.savefig(OUT / "fig7_topology_scatter.png")
    plt.close(fig)


def fmax_grid(values):
    grid = np.full((len(ALGS) * len(GNDS), len(KCC)), np.nan)
    for i, (alg, _) in enumerate(ALGS):
        for j, (gnd, _) in enumerate(GNDS):
            for k, kcc in enumerate(KCC):
                case = "%s_%s_k%d" % (alg, gnd, kcc)
                if case in values:
                    grid[i * len(GNDS) + j, k] = values[case]
    return grid


if __name__ == "__main__":
    main()
