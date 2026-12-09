#!/usr/bin/env python3
"""Generate the full reduced-RC view matrix for both comparison jobs.

5 algorithms x 3 ground modes x 4 K_CC = 60 views per job, 120 in total.
Existing views that already carry ``pex88_info.json`` are skipped, so the
same command resumes an interrupted run.  Six cases run in parallel; each
case owns its own work directory.
"""

import json
import subprocess
import sys
import time
from concurrent.futures import ThreadPoolExecutor, as_completed
from pathlib import Path

ROOT = Path("/work/user1/PEX88_Compare_20261207")
GEN = ROOT / "tools" / "compare_gen.py"
PY = sys.executable
LOG = ROOT / "gen.log"
PROGRESS = ROOT / "gen_progress.json"
JOBS = [("inv", "INV_x2"), ("counter", "Counter")]
ALGS = ["auto", "star", "tree", "kstar", "ticer_sparse"]
GNDS = ["rc", "rc_sparse", "ideal"]
KCC = [0, 1, 3, 5]
WORKERS = 6


def run_case(case):
    job, alg, gnd, kcc = case
    t0 = time.time()
    proc = subprocess.run([PY, str(GEN), job, alg, gnd, str(kcc)],
                          stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
                          text=True)
    last = (proc.stdout or "").strip().splitlines()[-1:]
    last = last[0] if last else ""
    if proc.returncode != 0:
        state = "fail"
    elif '"skipped": true' in last:
        state = "skip"
    else:
        state = "ok"
    return case, state, time.time() - t0, last


def main():
    cases = [(job, alg, gnd, kcc) for job, _ in JOBS
             for alg in ALGS for gnd in GNDS for kcc in KCC]
    total = len(cases)
    done = ok = failed = skipped = 0
    started = time.time()
    with open(LOG, "a", encoding="utf-8") as log:
        log.write("\n=== matrix start %s, %d cases, %d workers ===\n"
                  % (time.strftime("%F %T"), total, WORKERS))
        with ThreadPoolExecutor(max_workers=WORKERS) as pool:
            futures = [pool.submit(run_case, case) for case in cases]
            for future in as_completed(futures):
                case, state, elapsed, last = future.result()
                done += 1
                if state == "ok":
                    ok += 1
                elif state == "skip":
                    skipped += 1
                else:
                    failed += 1
                log.write("[%d/%d] %s %s %s k%d %s %.1fs %s\n"
                          % (done, total, case[0], case[1], case[2], case[3],
                             state, elapsed, last[:200]))
                log.flush()
                PROGRESS.write_text(json.dumps({
                    "done": done, "total": total, "ok": ok, "failed": failed,
                    "skipped": skipped, "last": [case[0], case[1], case[2],
                                                 case[3], state, round(elapsed, 1)],
                    "elapsed_s": round(time.time() - started),
                    "eta_s": round((time.time() - started) / done * (total - done)),
                }, ensure_ascii=False), encoding="utf-8")
        log.write("=== matrix done %s: ok=%d failed=%d skipped=%d ===\n"
                  % (time.strftime("%F %T"), ok, failed, skipped))
    return 0 if failed == 0 else 1


if __name__ == "__main__":
    sys.exit(main())
