#!/usr/bin/env python3
"""Generate one reduced-RC view into user1's comparison library.

Runs as user1 against jobs that belong to another account (read-only there);
plans and views are written under /work/user1/PEX88_Compare_20261207.

Usage:
  compare_gen.py <job_id> <algorithm> <ground_mode> <kcc> [--overwrite]
  compare_gen.py --list
"""

import json
import os
import sys
from pathlib import Path

ROOT = Path("/work/user1/PEX88_Compare_20261207")
LIB = "MyLib_compare"
CDSLIB = ROOT / "cds.lib"
LIBPATH = ROOT / LIB
JOBS_ROOT = Path("/work/user2/PEX88/.pex88/jobs")
APP = os.environ.get("PEX88_APP",
                     "/work/user1/PEX88_app/pex88_v0.6.15_20261207-0920")

sys.path.insert(0, APP)

from pex88.config import load_config  # noqa: E402
from pex88.reduction import service, schematic  # noqa: E402
from pex88.views import default_rc_view_name  # noqa: E402

JOBS = {
    "inv": "20261207-045752-f77a40",
    "counter": "20261207-043534-1b51b9",
}


def load_job(job_id):
    path = JOBS_ROOT / job_id / "job.json"
    job = json.loads(path.read_text(encoding="utf-8"))
    job.setdefault("id", job_id)
    if not job.get("task_dir"):
        raise SystemExit("job %s has no task_dir" % job_id)
    return job


def main(argv):
    if len(argv) >= 1 and argv[0] == "--list":
        for key, value in JOBS.items():
            print(key, value)
        return 0
    if len(argv) < 4:
        raise SystemExit(__doc__)
    job_id = JOBS.get(argv[0], argv[0])
    algorithm, ground_mode, kcc = argv[1], argv[2], int(argv[3])
    overwrite = "--overwrite" in argv[4:]

    job = load_job(job_id)
    cfg = load_config()
    cell = job["cell"]
    spec = job.get("spec") or {}
    name = default_rc_view_name(spec.get("technology") or "", spec.get("level"),
                                spec.get("corner"), spec.get("temp", 27),
                                algorithm=algorithm, ground_mode=ground_mode,
                                kcc=kcc)
    (LIBPATH / cell).mkdir(parents=True, exist_ok=True)
    view_dir = LIBPATH / cell / name
    if view_dir.is_dir() and (view_dir / "pex88_info.json").is_file() and not overwrite:
        print(json.dumps({"job": job_id, "view": name, "skipped": True}))
        return 0
    work = ROOT / "reduction" / job_id / ("%s_%s_k%d" % (algorithm, ground_mode, kcc))
    holder = ROOT / "work" / job_id / ("%s_%s_k%d" % (algorithm, ground_mode, kcc))
    holder.mkdir(parents=True, exist_ok=True)
    plan = service.build_plan(job, kcc=kcc, max_nodes=600, max_r_error=0.25,
                              algorithm=algorithm, ground_mode=ground_mode)
    service.write_artifacts(plan, work)
    result = schematic.create_rc_view(
        job, plan, cfg, view_name=name, lib=LIB, cell=cell, cdslib=str(CDSLIB),
        source=work / "reduced.dspf", overwrite=overwrite,
        work_root=holder)
    totals = plan.as_dict()["totals"]
    print(json.dumps({
        "job": job_id, "cell": cell, "view": result["view"],
        "path": result["path"], "algorithm": algorithm,
        "ground_mode": ground_mode, "kcc": kcc,
        "nets": totals["nets_reduced"],
        "r": totals["reduced_r_elements"], "c": totals["reduced_c_elements"],
        "cc": totals["cc_pairs"],
        "info": result.get("pex88_info"), "info_error": result.get("pex88_info_error"),
    }, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
