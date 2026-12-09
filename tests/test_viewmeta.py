"""pex88_info.json: written into every view and compared on overwrite."""

import json
import tempfile
import types
import unittest
from pathlib import Path
from unittest import mock

from pex88 import viewmeta
from pex88.parasitics.model import NetData
from pex88.reduction import core, graph, schematic, service

DSPF = """*|DSPF 1.5
*|DESIGN demo
*|GROUND_NET VSS
.subckt demo IN OUT VSS
*|NET OUT 1f
*|P (OUT B 0.0 1.0 2.0)
Cg_1 OUT VSS 1f
*|NET IN 1f
*|P (IN B 0.0 1.0 2.0)
Cg_2 IN VSS 1f
.ends
"""


def _job(root):
    lib = root / "lib"
    cell = "demo"
    (lib / cell).mkdir(parents=True)
    cdslib = root / "cds.lib"
    cdslib.write_text("DEFINE MyLib %s\n" % lib, encoding="utf-8")
    task = root / "task"
    (task / "in").mkdir(parents=True)
    (task / "in" / (cell + ".cdl")).write_text(
        ".SUBCKT demo IN OUT VSS\n.ENDS\n", encoding="utf-8")
    netlist = task / (cell + ".dspf")
    netlist.write_text(DSPF, encoding="utf-8")
    job = {"id": "job-1", "task_dir": str(task), "cell": cell,
           "spec": {"cell": cell, "technology": "t28", "level": "gate",
                    "corner": "nominal", "temp": 27, "format": "dspf",
                    "lib": "MyLib", "cdslib": str(cdslib)}}
    return lib, cell, task, job, netlist


def _plan(task, kcc=3, algorithm="auto", ground_mode="rc"):
    net = NetData(name="OUT", total_c=1e-15)
    net.terminals = ["IN", "OUT"]
    net.resistors = [("IN", "OUT", 10.0)]
    net.capacitors = [("OUT", None, 1e-15, "ground")]
    reduction = core.reduce_graph(graph.build(net))
    return service.ReductionPlan(
        job_id="job-1", source=str(task / "demo.dspf"), design="demo",
        ground_net="VSS", kcc=kcc, max_nodes=600, max_r_error=0.25,
        reductions={"OUT": reduction}, algorithm=algorithm,
        ground_mode=ground_mode)


class RoundTrip(unittest.TestCase):
    def test_write_read_and_diff(self):
        with tempfile.TemporaryDirectory() as tmp:
            view = Path(tmp) / "view"
            view.mkdir()
            (view / "design.dspf").write_text("x", encoding="utf-8")
            info = {"lib": "MyLib", "cell": "demo", "view_name": "v",
                    "view_path": str(view), "view_type": "DSPF",
                    "format": "dspf", "source": str(view / "design.dspf")}
            meta = viewmeta.build({"id": "job-1", "cell": "demo",
                                   "task_dir": tmp,
                                   "spec": {"technology": "t28"}},
                                  {}, info)
            path = viewmeta.write(view, meta)
            self.assertEqual(path.name, "pex88_info.json")
            stored = viewmeta.read(view)
            self.assertEqual(stored["identity"]["view"], "v")
            self.assertEqual(stored["source"]["job_id"], "job-1")
            names = [row["name"] for row in stored["files"]]
            self.assertNotIn("pex88_info.json", names)
            self.assertIn("design.dspf", names)
            self.assertEqual(json.loads(path.read_text())["schema"], viewmeta.SCHEMA)

            same = viewmeta.diff(stored, viewmeta.expected(
                {"id": "job-1", "cell": "demo", "task_dir": tmp,
                 "spec": {"technology": "t28"}}, {}, info))
            self.assertFalse(any(row["changed"] for row in same))

            other = viewmeta.diff(stored, viewmeta.expected(
                {"id": "job-1", "cell": "demo", "task_dir": tmp,
                 "spec": {"technology": "t28"}}, {}, info,
                reduction={"algorithm": "tree", "kcc": 5}))
            changed = {row["label"]: row for row in other if row["changed"]}
            self.assertEqual(changed["Algorithm"]["new"], "tree")
            self.assertEqual(changed["K CC"]["new"], 5)

    def test_missing_metadata_reads_none(self):
        with tempfile.TemporaryDirectory() as tmp:
            self.assertIsNone(viewmeta.read(Path(tmp)))


class RcViewMetadata(unittest.TestCase):
    def _create(self, root, kcc=3, work_root=None):
        lib, cell, task, job, _netlist = _job(root)
        plan = _plan(task, kcc=kcc)

        def fake_run(cmd, **kwargs):
            name = cmd[cmd.index("--view") + 1]
            target = lib / cell / name
            target.mkdir(parents=True, exist_ok=True)
            (target / "layout.oa").write_text("oa", encoding="utf-8")
            (target / "data.dm").write_text("dm", encoding="utf-8")
            return types.SimpleNamespace(returncode=0)

        with mock.patch("pex88.views.shutil.which", return_value="/bin/dspf2oa"), \
                mock.patch("pex88.views.subprocess.run", side_effect=fake_run):
            result = schematic.create_rc_view(job, plan, {}, work_root=work_root)
        return lib, cell, task, job, plan, Path(result["path"])

    def test_rc_view_writes_settings_and_stats(self):
        with tempfile.TemporaryDirectory() as tmp:
            _lib, _cell, _task, _job, _plan, view = self._create(Path(tmp))
            meta = viewmeta.read(view)
            self.assertEqual(meta["identity"]["kind"], "rc_view")
            self.assertEqual(meta["reduction"]["algorithm"], "auto")
            self.assertEqual(meta["reduction"]["ground_mode"], "rc")
            self.assertEqual(meta["reduction"]["kcc"], 3)
            self.assertEqual(meta["reduction"]["totals"]["nets_reduced"], 1)
            self.assertEqual(meta["source"]["job_id"], "job-1")

    def test_work_root_keeps_task_dir_untouched(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            work = root / "work"
            _lib, _cell, task, _job, _plan, _view = self._create(
                root, work_root=work)
            self.assertTrue((work / ".dspf2oa_rc").is_dir())
            self.assertFalse((task / ".dspf2oa_rc").exists())

    def test_inspect_reports_diff_for_changed_options(self):
        with tempfile.TemporaryDirectory() as tmp:
            _lib, _cell, _task, job, plan, view = self._create(Path(tmp))
            info = schematic.inspect_rc_view(job, cfg={}, view_name=view.name,
                                             lib="MyLib", cell="demo",
                                             cdslib=job["spec"]["cdslib"],
                                             algorithm="tree", ground_mode="rc",
                                             kcc=5)
            self.assertTrue(info["exists"])
            self.assertFalse(info["pex88_missing"])
            self.assertEqual(info["pex88_summary"]["algorithm"], "auto")
            changed = {row["label"]: row for row in info["pex88_diff"]
                       if row["changed"]}
            self.assertIn("Algorithm", changed)
            self.assertIn("K CC", changed)

    def test_inspect_flags_missing_metadata(self):
        with tempfile.TemporaryDirectory() as tmp:
            lib, cell, task, job, _netlist = _job(Path(tmp))
            view = lib / cell / "legacy_view"
            view.mkdir()
            (view / "layout.oa").write_text("oa", encoding="utf-8")
            info = schematic.inspect_rc_view(
                job, cfg={}, view_name="legacy_view", lib="MyLib",
                cell=cell, cdslib=job["spec"]["cdslib"])
            self.assertTrue(info["exists"])
            self.assertTrue(info["pex88_missing"])
            self.assertIsNone(info["pex88_info"])


if __name__ == "__main__":
    unittest.main()
