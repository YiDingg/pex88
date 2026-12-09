"""End-to-end check: create a DSPF view in a scratch library and inspect it."""
import os
import shutil
import subprocess
import sys

sys.path.insert(0, "/opt/pex88/current")
from pex88 import views  # noqa: E402

root = "/tmp/pex88_porttest_ai"
shutil.rmtree(root, ignore_errors=True)
lib = os.path.join(root, "lib", "PEX88TestLib")
cell = "tutorial_design_inv_small"
os.makedirs(os.path.join(lib, cell))
task = os.path.join(root, "task")
os.makedirs(os.path.join(task, "in"))
src = "/work/user2/PEX88/T12/20261206-002306-b0c0db_tutorial_design_inv_small"
shutil.copy(os.path.join(src, cell + ".dspf"), task)
shutil.copy(os.path.join(src, "in", cell + ".cdl"), os.path.join(task, "in"))
cdslib = os.path.join(root, "cds.lib")
with open(cdslib, "w") as fh:
    fh.write("INCLUDE /work/user1/Workspace_tsmcN12/cds.lib\n")
    fh.write("DEFINE PEX88TestLib %s\n" % lib)

job = {"task_dir": task, "cell": cell,
       "spec": {"technology": "t12", "format": "dspf"}}
res = views.create(job, {"default_technology": "t12"},
                   {"lib": "PEX88TestLib", "cdslib": cdslib,
                    "view_name": "pex88_dspf_gate_typical_p27C_test"})
print("port_order:", res.get("port_order"))
print("view:", res.get("view_path"))
print("subckt:", [l for l in open(os.path.join(res["view_path"], "design.dspf"))
                  .read().splitlines() if l.strip().lower().startswith(".subckt")])
print(subprocess.run(["strings", os.path.join(res["view_path"], "data.dm")],
                     capture_output=True, text=True).stdout)
