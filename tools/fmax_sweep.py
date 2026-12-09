#!/usr/bin/env python3
"""Clock-period sweep for the counter cases: find the maximum clock frequency.

Every case runs the same deck at 2 ns down to 50 ps.  A period passes when the
clock-to-Q delay is measurable and Q<0> still reaches 85 % / 15 % of VDD.
64 single-threaded Spectre jobs run in parallel (the pexhost CPU pool).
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
OUT = SIM / "fmax"
LOG = SIM / "fmax.log"
PROGRESS = SIM / "fmax_progress.json"
LIB = ROOT / "MyLib_compare"
DY = Path("/work/user2/Cadence_Projects/MyLib_stdcells")
CELL = "Counter_UPDN_8bit"
POST = DY / CELL / "pex88_dspf_gate_nominal_p27C" / "design.dspf"
PRE = SIM / "counter_pre" / "flat.sp"

ALGS = ["auto", "star", "tree", "kstar", "ticer_sparse"]
GNDS = ["rc", "rc_sparse", "ideal"]
KCC = [0, 1, 3, 5]
PERIODS = ["2000p", "1000p", "500p", "250p", "150p", "100p", "75p", "62.5p", "50p"]
WORKERS = 64
VHI, VLO = 0.85, 0.15


def views():
    cases = [("pre", PRE, "spice"), ("post", POST, "dspf")]
    for alg in ALGS:
        for gnd in GNDS:
            for kcc in KCC:
                name = "schrc_pex88_dspf_gate_nominal_p27C_%s_%s_k%d" % (
                    {"auto": "a", "star": "s", "tree": "t", "kstar": "k",
                     "ticer_sparse": "x"}[alg],
                    {"rc": "rc", "rc_sparse": "rs", "ideal": "id"}[gnd], kcc)
                cases.append(("%s_%s_k%d" % (alg, gnd, kcc),
                              LIB / CELL / name / "design.dspf", "dspf"))
    return cases


def stop_for(period):
    # Q<0> needs three rising edges: six clock periods plus start-up margin.
    value = float(period.rstrip("p")) * 1e-12
    stop = max(8 * value, 500e-12)
    return "%.0fp" % (stop * 1e12)


def run(task):
    tag, netlist, mode, period = task
    outdir = OUT / ("counter_%s" % tag) / period
    result = outdir / "result.json"
    if result.is_file():
        try:
            data = json.loads(result.read_text(encoding="utf-8"))
            if data.get("status") == "ok":
                return task, "skip", 0.0
        except ValueError:
            pass
    t0 = time.time()
    cmd = [PY, str(CASE), "--netlist", str(netlist), "--cell", CELL,
           "--mode", mode, "--outdir", str(outdir), "--period", period,
           "--stop", stop_for(period), "--mt", "1"]
    proc = subprocess.run(cmd, stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
                          text=True)
    return task, ("ok" if proc.returncode == 0 else "fail"), time.time() - t0


def evaluate():
    rows = []
    for tag, netlist, mode in views():
        best = None
        for period in PERIODS:
            path = OUT / ("counter_%s" % tag) / period / "result.json"
            if not path.is_file():
                continue
            data = json.loads(path.read_text(encoding="utf-8"))
            m = data.get("measures") or {}
            delay = None
            for key in ("tcq_r", "tcq_f"):
                value = m.get(key)
                if isinstance(value, float) and value > 0:
                    delay = value if delay is None else max(delay, value)
            vmax, vmin = m.get("vmax"), m.get("vmin")
            qp = m.get("q0_period")
            expect = 2.0 * float(period.rstrip("p")) * 1e-12
            ok_period = (isinstance(qp, float) and qp > 0
                         and abs(qp - expect) <= 0.10 * expect)
            passed = (data.get("status") == "ok" and delay is not None
                      and ok_period
                      and isinstance(vmax, float) and isinstance(vmin, float)
                      and vmax >= VHI and vmin <= VLO)
            rows.append({
                "case": tag, "mode": mode, "period_ps": float(period.rstrip("p")),
                "tcq_ps": "" if delay is None else round(delay * 1e12, 3),
                "q0_period_ps": "" if not isinstance(qp, float) else round(qp * 1e12, 3),
                "vmax": vmax, "vmin": vmin, "pass": int(passed),
            })
            if passed:
                f = 1.0 / (float(period.rstrip("p")) * 1e-12)
                best = f if best is None else max(best, f)
        rows.append({"case": tag, "mode": mode, "period_ps": "",
                     "tcq_ps": "", "vmax": "", "vmin": "",
                     "pass": "fmax_GHz", "fmax_GHz": round(best / 1e9, 2) if best else ""})
    path = OUT / "fmax_counter.csv"
    keys = ["case", "mode", "period_ps", "tcq_ps", "q0_period_ps", "vmax",
            "vmin", "pass", "fmax_GHz"]
    with open(path, "w", newline="", encoding="utf-8") as fh:
        writer = csv.DictWriter(fh, fieldnames=keys)
        writer.writeheader()
        for row in rows:
            writer.writerow({k: row.get(k, "") for k in keys})
    return path, rows


def main():
    tasks = [(tag, netlist, mode, period)
             for tag, netlist, mode in views() for period in PERIODS]
    total = len(tasks)
    done = ok = failed = skipped = 0
    started = time.time()
    with open(LOG, "a", encoding="utf-8") as log:
        log.write("\n=== fmax sweep %s, %d runs, %d workers ===\n"
                  % (time.strftime("%F %T"), total, WORKERS))
        with ThreadPoolExecutor(max_workers=WORKERS) as pool:
            futures = [pool.submit(run, task) for task in tasks]
            for future in as_completed(futures):
                task, state, elapsed = future.result()
                done += 1
                ok += state == "ok"
                skipped += state == "skip"
                failed += state == "fail"
                if done % 20 == 0 or state == "fail":
                    log.write("[%d/%d] %s %s %s %.1fs\n"
                              % (done, total, task[0], task[3], state, elapsed))
                    log.flush()
                PROGRESS.write_text(json.dumps({
                    "done": done, "total": total, "ok": ok, "failed": failed,
                    "skipped": skipped, "elapsed_s": round(time.time() - started),
                    "eta_s": round((time.time() - started) / done * (total - done)),
                }, ensure_ascii=False), encoding="utf-8")
        path, rows = evaluate()
        log.write("=== fmax done %s: ok=%d failed=%d skipped=%d csv=%s ===\n"
                  % (time.strftime("%F %T"), ok, failed, skipped, path))
    return 0 if failed == 0 else 1


if __name__ == "__main__":
    sys.exit(main())
