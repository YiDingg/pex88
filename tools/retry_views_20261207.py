"""Retry Create post-view for the two Counter_UPDN jobs (run as user2)."""
import sys
sys.path.insert(0, "/opt/pex88/current")

from pex88.config import load_config
from pex88.jobs import JobManager
from pex88 import views

IDS = ["20261207-043531-847e24", "20261207-043534-1b51b9"]
cfg = load_config()
mgr = JobManager(cfg, start_workers=False)
failed = 0
for job_id in IDS:
    job = mgr.get(job_id)
    if not job:
        print("%s: job not found" % job_id)
        failed += 1
        continue
    spec = job.get("spec") or {}
    body = {"lib": spec.get("lib") or "", "cdslib": spec.get("cdslib") or ""}
    info = views.inspect(job, cfg, body)
    print("%s: view=%s exists=%s" % (job_id, info.get("view_name"), info.get("exists")))
    if info.get("exists"):
        print("  already exists; skip")
        continue
    try:
        result = views.create(job, cfg, body)
    except Exception as exc:
        print("  FAILED: %s" % exc)
        failed += 1
        continue
    print("  created=%s view=%s type=%s path=%s" % (
        result.get("created"), result.get("view_name"),
        result.get("view_type"), result.get("view_path")))
    mgr.update(job_id,
               postsim_view=result.get("view_name"),
               postsim_view_path=result.get("view_path"),
               postsim_view_type=result.get("view_type"),
               postsim_view_created=result.get("created"))
print("failed=%d" % failed)
sys.exit(1 if failed else 0)
