#!/usr/bin/env python3
"""Simulate every comparison case: CDL pre-layout, full DSPF, 120 RC views.

Each case runs ``sim_case.py`` in its own directory; finished cases are
skipped, so an interrupted run resumes.  Results are collected into
``sim_results.csv`` when every case has a ``result.json``.
"""

import csv
import json
import subprocess
import sys
import time
from concurrent.futures import ThreadPoolExecutor, as_completed
from pathlib import Path

ROOT = Path("/work/user1/PEX88_Compare_20261207")
SIM = ROOT / "sim"
CASE = SIM / "tools" / "sim_case.py"
PY = sys.executable
LOG = SIM / "sim.log"
PROGRESS = SIM / "sim_progress.json"
CSV = SIM / "sim_results.csv"

LIB = ROOT / "MyLib_compare"
DY = Path("/work/user2/Cadence_Projects/MyLib_stdcells")

JOBS = {
    "inv": {
        "cell": "INV_x2",
        "pre": SIM / "inv_pre" / "flat.sp",
        "post": DY / "INV_x2" / "pex88_dspf_gate_nominal_p27C" / "design.dspf",
        "stop": "4n",
    },
    "counter": {
        "cell": "Counter_UPDN_8bit",
        "pre": SIM / "counter_pre" / "flat.sp",
        "post": DY / "Counter_UPDN_8bit" / "pex88_dspf_gate_nominal_p27C" / "design.dspf",
        "stop": "12n",
    },
}
ALGS = ["auto", "star", "tree", "kstar", "ticer_sparse"]
GNDS = ["rc", "rc_sparse", "ideal"]
KCC = [0, 1, 3, 5]
WORKERS = 8
MT = "8"


def cases():
    out = []
    for job, info in JOBS.items():
        out.append((job, "pre", info["pre"], "spice"))
        out.append((job, "post", info["post"], "dspf"))
        for alg in ALGS:
            for gnd in GNDS:
                for kcc in KCC:
                    name = "schrc_pex88_dspf_gate_nominal_p27C_%s_%s_k%d" % (
                        {"auto": "a", "star": "s", "tree": "t", "kstar": "k",
                         "ticer_sparse": "x"}[alg],
                        {"rc": "rc", "rc_sparse": "rs", "ideal": "id"}[gnd], kcc)
                    netlist = LIB / info["cell"] / name / "design.dspf"
                    out.append((job, "%s_%s_k%d" % (alg, gnd, kcc), netlist, "dspf"))
    return out


def run(case):
    job, tag, netlist, mode = case
    info = JOBS[job]
    outdir = SIM / ("%s_%s" % (job, tag))
    result = outdir / "result.json"
    if result.is_file():
        try:
            data = json.loads(result.read_text(encoding="utf-8"))
            if data.get("status") == "ok":
                return case, "skip", 0.0, ""
        except ValueError:
            pass
    t0 = time.time()
    cmd = [PY, str(CASE), "--netlist", str(netlist), "--cell", info["cell"],
           "--mode", mode, "--outdir", str(outdir), "--stop", info["stop"],
           "--mt", MT]
    proc = subprocess.run(cmd, stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
                          text=True)
    state = "ok" if proc.returncode == 0 else "fail"
    tail = (proc.stdout or "").strip().splitlines()[-1:]
    return case, state, time.time() - t0, (tail[0] if tail else "")


def write_csv():
    rows = []
    for job, tag, netlist, mode in cases():
        path = SIM / ("%s_%s" % (job, tag)) / "result.json"
        if not path.is_file():
            continue
        data = json.loads(path.read_text(encoding="utf-8"))
        m = data.get("measures") or {}
        rows.append({
            "job": job, "case": tag, "mode": mode,
            "cell": data.get("cell"),
            "status": data.get("status"),
            "tphl_ps": m.get("tphl", "") and m["tphl"] * 1e12,
            "tplh_ps": m.get("tplh", "") and m["tplh"] * 1e12,
            "tcq_r_ps": m.get("tcq_r", "") and m["tcq_r"] * 1e12,
            "tcq_f_ps": m.get("tcq_f", "") and m["tcq_f"] * 1e12,
            "delay_max_ps": data.get("delay_max", "") and data["delay_max"] * 1e12,
            "energy_pJ": data.get("energy_per_cycle", "") and data["energy_per_cycle"] * 1e12,
            "vmax": m.get("vmax"), "vmin": m.get("vmin"),
            "iavg_A": m.get("iavg"),
            "netlist": data.get("netlist"),
        })
    with open(CSV, "w", newline="", encoding="utf-8") as fh:
        writer = csv.DictWriter(fh, fieldnames=list(rows[0].keys()) if rows else [])
        if rows:
            writer.writeheader()
            writer.writerows(rows)
    return len(rows)


def main():
    all_cases = cases()
    total = len(all_cases)
    done = ok = failed = skipped = 0
    started = time.time()
    with open(LOG, "a", encoding="utf-8") as log:
        log.write("\n=== sim start %s, %d cases, %d workers ===\n"
                  % (time.strftime("%F %T"), total, WORKERS))
        with ThreadPoolExecutor(max_workers=WORKERS) as pool:
            futures = [pool.submit(run, case) for case in all_cases]
            for future in as_completed(futures):
                case, state, elapsed, tail = future.result()
                done += 1
                if state == "ok":
                    ok += 1
                elif state == "skip":
                    skipped += 1
                else:
                    failed += 1
                log.write("[%d/%d] %s %s %s %.1fs %s\n"
                          % (done, total, case[0], case[1], state, elapsed, tail[:160]))
                log.flush()
                PROGRESS.write_text(json.dumps({
                    "done": done, "total": total, "ok": ok, "failed": failed,
                    "skipped": skipped, "last": [case[0], case[1], state],
                    "elapsed_s": round(time.time() - started),
                    "eta_s": round((time.time() - started) / done * (total - done)),
                }, ensure_ascii=False), encoding="utf-8")
        count = write_csv()
        log.write("=== sim done %s: ok=%d failed=%d skipped=%d csv=%d ===\n"
                  % (time.strftime("%F %T"), ok, failed, skipped, count))
    return 0 if failed == 0 else 1


if __name__ == "__main__":
    sys.exit(main())
