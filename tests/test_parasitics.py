"""Tests for the DSPF/SPF parasitic viewer."""

import os
import shutil
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from pex88.parasitics import dspf, metrics, reports, service
from pex88.util import ToolError

XRC = """*|DSPF 1.5
*|DESIGN demo
*|VENDOR "Siemens"
*|PROGRAM "Calibre xRC"
*|GROUND_NET VSS
* Nominal Temperature: 25C
* Circuit Temperature: 85C
.subckt demo VDD VSS A Y
*|NET A 0.5f
*|I (M0:g M0 g B 0.0 0 0)
*|S (A:1 0 1)
cg_1 A:1 VSS 0.2f
cc_1 A:1 Y:1 0.1f
r1 A A:1 2
r2 A:1 M0:g 3
*|NET Y 0.8f
*|I (M1:d M1 d B 0.0 1 1)
*|S (Y:1 1 1)
cg_2 Y:1 VSS 0.5f
cc_2 Y:1 A:1 0.1f
r3 Y Y:1 4
*|NET VSS 0.3f
cg_3 VSS VSS 0.3f
.ends
"""

STARRC = """*|DSPF 1.3
*|DESIGN demo
*|VENDOR "Synopsys"
*|PROGRAM "StarRC"
*|GROUND_NET VSS
.SUBCKT demo VDD VSS A Y
*|NET A 0.5PF
*|I (A:F1 X0 x B 0 0 0)
*|S (A:1 0 1)
Cg1 A:1 VSS 0.2PF
C2_1 A:1 Y:1 0.1PF
R1 A A:1 2
*|NET Y 0.8PF
*|I (Y:F1 X1 x B 0 1 1)
*|S (Y:1 1 1)
Cg2 Y:1 VSS 0.5PF
C2_2 Y:1 A:1 0.1PF
R2 Y Y:1 4
.ENDS
"""

XACT = """*|DSPF 1.5
*|DESIGN demo
*|PROGRAM "Calibre xACT"
*|GROUND_NET 0
*|NET 1 0.3f
*|I (M0:d M0 d B 0 0 0)
*|S (1:1 0 1)
Cc_1 1:1 163 0.1f
Cc_2 1:1 2:1 0.2f
R1 1 1:1 5
*|NET 2 0.4f
*|I (M1:g M1 g B 0 1 1)
*|S (2:1 1 1)
Cc_3 2:1 163 0.15f
Cc_4 2:1 1:1 0.2f
R2 2 2:1 7
*|NET 163 0.25f
Cc_5 163 1:1 0.1f
Cc_6 163 2:1 0.15f
"""

REPORT = """Netid      R(UpperBound)      Cvalue      %Coupled    RC(UpperBound)   Netname
---------+---------------+-------------+-------------+--------------+------------
1                     0.0    3.0e-16      100.0000            0.0  A
2                     0.0    4.0e-16      100.0000            0.0  Y
"""


class Base(unittest.TestCase):
    def setUp(self):
        self.root = Path(tempfile.mkdtemp(prefix="pex88-paras-", dir=Path(__file__).parent))
        self.task = self.root / "task"
        self.task.mkdir()
        self.home = self.root / "home"
        self.home.mkdir()
        self.env = mock.patch.dict(os.environ, {"PEX88_HOME": str(self.home)})
        self.env.start()

    def tearDown(self):
        self.env.stop()
        shutil.rmtree(self.root, ignore_errors=True)

    def write(self, name, text):
        path = self.task / name
        path.write_text(text, encoding="utf-8")
        return path

    def job(self, path):
        return {
            "id": "20261207-000000-abc123",
            "status": "done",
            "cell": "demo",
            "task_dir": str(self.task),
            "outputs": {"netlist": str(path)},
            "spec": {"technology": "t28", "format": "dspf", "level": "transistor",
                     "corner": "nominal", "temp": 27},
        }


class ParserAndMetrics(Base):
    def test_calibre_xrc_ground_and_coupling(self):
        parsed = dspf.parse(self.write("demo.dspf", XRC))
        summary = metrics.build_summary(parsed)
        nets = {n["name"]: n for n in summary["nets"]}
        self.assertAlmostEqual(nets["A"]["c_total"], 0.5e-15)
        self.assertAlmostEqual(nets["A"]["c_ground"], 0.2e-15)
        self.assertAlmostEqual(nets["A"]["c_coupling"], 0.3e-15)
        self.assertAlmostEqual(nets["A"]["r_path"], 5.0)
        self.assertEqual(nets["A"]["fanout"], 1)
        pairs = {(p["a"], p["b"]): p["c"] for p in summary["coupling_pairs"]}
        self.assertAlmostEqual(pairs[("A", "Y")], 0.1e-15)

    def test_starrc_pf_units(self):
        parsed = dspf.parse(self.write("demo.spf", STARRC))
        summary = metrics.build_summary(parsed)
        nets = {n["name"]: n for n in summary["nets"]}
        self.assertAlmostEqual(nets["A"]["c_total"], 0.5e-12)
        self.assertAlmostEqual(nets["A"]["c_ground"], 0.2e-12)
        self.assertAlmostEqual(nets["A"]["c_coupling"], 0.3e-12)

    def test_xact_all_coupling_uses_total(self):
        parsed = dspf.parse(self.write("demo.dspf", XACT))
        summary = metrics.build_summary(parsed)
        nets = {n["name"]: n for n in summary["nets"]}
        self.assertAlmostEqual(nets["1"]["c_ground"], 0.0)
        self.assertAlmostEqual(nets["1"]["c_coupling"], 0.3e-15)
        self.assertAlmostEqual(nets["1"]["coupling_ratio"], 1.0)

    def test_calibre_report_overrides_split(self):
        path = self.write("demo.dspf", XRC)
        self.write("pex.report", REPORT)
        parsed = dspf.parse(path)
        rep = reports.calibre_net_report(self.task, "demo")
        self.assertIn("A", rep)
        summary = metrics.build_summary(parsed, reports=rep)
        nets = {n["name"]: n for n in summary["nets"]}
        self.assertAlmostEqual(nets["A"]["c_ground"], 0.0)
        self.assertAlmostEqual(nets["A"]["c_coupling"], 0.5e-15)

    def test_net_detail_path(self):
        parsed = dspf.parse(self.write("demo.dspf", XRC))
        detail = metrics.net_detail(parsed, "A", node_a="A", node_b="M0:g")
        self.assertEqual(detail["path"]["nodes"], ["A", "A:1", "M0:g"])
        self.assertAlmostEqual(detail["path"]["r"], 5.0)
        self.assertAlmostEqual(detail["r_eff"], 5.0)
        self.assertEqual(len(detail["coupling"]), 1)

    def test_parse_size_limit(self):
        path = self.write("demo.dspf", XRC)
        with self.assertRaises(ValueError):
            dspf.parse(path, max_bytes=10)


class Service(Base):
    def test_cache_and_refresh(self):
        path = self.write("demo.dspf", XRC)
        job = self.job(path)
        first = service.analyze_job(job)
        self.assertFalse(first["cache"]["hit"])
        second = service.analyze_job(job)
        self.assertTrue(second["cache"]["hit"])
        refreshed = service.analyze_job(job, refresh=True)
        self.assertFalse(refreshed["cache"]["hit"])

    def test_nets_sort_filter_and_coupling(self):
        path = self.write("demo.dspf", XRC)
        summary = service.analyze_job(self.job(path))
        page = service.list_nets(summary, limit=1, sort="c_total")
        self.assertEqual(page["total"], 3)
        self.assertEqual(page["items"][0]["name"], "Y")
        filtered = service.list_nets(summary, query="vss")
        self.assertEqual([n["name"] for n in filtered["items"]], ["VSS"])
        pairs = service.coupling_pairs(summary, limit=10)
        self.assertEqual(len(pairs["items"]), 1)

    def test_net_detail_and_csv(self):
        path = self.write("demo.dspf", XRC)
        job = self.job(path)
        detail = service.net_detail(job, "A", "A", "M0:g")
        self.assertAlmostEqual(detail["r_eff"], 5.0)
        summary = service.analyze_job(job)
        text = service.export_csv(summary, "nets")
        self.assertIn("c_total_fF", text)
        self.assertIn("A", text)
        elements = service.export_csv(summary, "elements", net="A", job=job)
        self.assertIn("R", elements)

    def test_missing_source_is_actionable(self):
        job = {"id": "20261207-000000-def456", "status": "done",
               "cell": "demo", "task_dir": str(self.task),
               "outputs": {"netlist": str(self.task / "demo.spectre")},
               "spec": {"format": "spectre"}}
        with self.assertRaises(ToolError) as ctx:
            service.analyze_job(job)
        self.assertIn("DSPF", str(ctx.exception))


class Api(Base):
    def setUp(self):
        super().setUp()
        self.path = self.write("demo.dspf", XRC)
        self.job = self.job(self.path)
        from http.server import ThreadingHTTPServer
        from pex88.config import DEFAULTS
        from pex88.web import Handler
        job = self.job

        class Manager:
            def get(self, job_id):
                return job if job_id == job["id"] else None
            def owns(self, item):
                return item is job
        manager = Manager()
        self.server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
        self.server.manager = manager
        self.server.cfg = DEFAULTS
        self.server.token = ""
        self.server.manager.owns = lambda item: item is self.job
        import threading
        self.thread = threading.Thread(target=self.server.serve_forever, daemon=True)
        self.thread.start()
        self.base = "http://127.0.0.1:%d" % self.server.server_address[1]

    def tearDown(self):
        self.server.shutdown()
        self.server.server_close()
        super().tearDown()

    def get(self, path):
        import urllib.request
        with urllib.request.urlopen(self.base + path, timeout=5) as res:
            return res.status, res.headers.get("Content-Type", ""), res.read()

    def test_summary_nets_net_and_csv(self):
        import json
        status, _, body = self.get("/api/parasitics/" + self.job["id"])
        self.assertEqual(status, 200)
        summary = json.loads(body)
        self.assertEqual(summary["net_count"], 3)
        status, _, body = self.get("/api/parasitics/" + self.job["id"] + "/nets?limit=1")
        page = json.loads(body)
        self.assertEqual(page["items"][0]["name"], "Y")
        status, _, body = self.get("/api/parasitics/" + self.job["id"] + "/net?name=A&a=A&b=M0%3Ag")
        detail = json.loads(body)
        self.assertAlmostEqual(detail["r_eff"], 5.0)
        status, ctype, body = self.get("/api/parasitics/" + self.job["id"] + "/export?type=nets")
        self.assertEqual(status, 200)
        self.assertIn("text/csv", ctype)
        self.assertIn(b"c_total_fF", body)

    def test_missing_job_and_net(self):
        import urllib.error
        with self.assertRaises(urllib.error.HTTPError) as ctx:
            self.get("/api/parasitics/not-a-job")
        self.assertEqual(ctx.exception.code, 404)
        with self.assertRaises(urllib.error.HTTPError) as ctx:
            self.get("/api/parasitics/" + self.job["id"] + "/net?name=missing")
        self.assertEqual(ctx.exception.code, 400)

    def test_window_asset_and_security_headers(self):
        import urllib.request
        with urllib.request.urlopen(self.base + "/window-state.js", timeout=5) as res:
            self.assertEqual(res.status, 200)
            self.assertEqual(res.headers.get("X-Content-Type-Options"), "nosniff")
            self.assertEqual(res.headers.get("Referrer-Policy"), "no-referrer")
            self.assertIn(b"PexWindowGeometry", res.read())

    def test_unknown_post_route_is_404(self):
        import urllib.error
        import urllib.request
        req = urllib.request.Request(self.base + "/api/unknown", data=b"{}",
                                     headers={"Content-Type": "application/json"},
                                     method="POST")
        with self.assertRaises(urllib.error.HTTPError) as ctx:
            urllib.request.urlopen(req, timeout=5)
        self.assertEqual(ctx.exception.code, 404)


class CouplingMatrix(unittest.TestCase):
    def test_matrix_is_complete_and_symmetric(self):
        summary = {"coupling_pairs": [
            {"a": "A", "b": "B", "c": 3.0},
            {"a": "B", "b": "C", "c": 2.0},
            {"a": "A", "b": "C", "c": 1.0},
        ]}
        data = service.coupling_matrix(summary)
        idx = {name: i for i, name in enumerate(data["nets"])}
        self.assertEqual(set(data["nets"]), {"A", "B", "C"})
        self.assertEqual(data["values"][idx["A"]][idx["B"]], 3.0)
        self.assertEqual(data["values"][idx["B"]][idx["A"]], 3.0)
        self.assertEqual(data["values"][idx["A"]][idx["C"]], 1.0)
        self.assertEqual(data["values"][idx["C"]][idx["A"]], 1.0)
        self.assertEqual(data["values"][idx["B"]][idx["B"]], 0.0)

    def test_matrix_shrinks_below_limit(self):
        summary = {"coupling_pairs": [{"a": "A", "b": "B", "c": 1.0}]}
        data = service.coupling_matrix(summary, limit=12)
        self.assertEqual(len(data["nets"]), 2)
        self.assertEqual(len(data["values"]), 2)


class PostRouting(unittest.TestCase):
    def resolve(self, path):
        from pex88.web import Handler
        dummy = object.__new__(Handler)
        handler, _ = Handler._post_handler(dummy, path)
        return handler.__name__ if handler else None

    def test_exact_routes(self):
        self.assertEqual(self.resolve("/api/prefs"), "_post_prefs")
        self.assertEqual(self.resolve("/api/run"), "_post_run")
        self.assertEqual(self.resolve("/api/reduction/batch/generate"),
                         "_post_reduction_batch")

    def test_job_scoped_routes(self):
        self.assertEqual(self.resolve("/api/reduction/j1/plan"), "_post_reduction_plan")
        self.assertEqual(self.resolve("/api/reduction/j1/check-view"),
                         "_post_reduction_check_view")
        self.assertEqual(self.resolve("/api/jobs/j1/create-view"), "_post_job_create_view")
        self.assertEqual(self.resolve("/api/jobs/j1/open-folder"), "_post_job_open_folder")

    def test_unknown_routes(self):
        self.assertIsNone(self.resolve("/api/nope"))
        self.assertIsNone(self.resolve("/api/jobs/a/b/c/cancel"))


class Discover(unittest.TestCase):
    def test_v2_out_dir_and_recorded_netlist(self):
        with tempfile.TemporaryDirectory() as tmp:
            task = Path(tmp)
            (task / "decks").mkdir()
            (task / "out").mkdir()
            spf = task / "out" / "INV.spf"
            spf.write_text(".subckt INV A Y\n.ends\n", encoding="utf-8")
            job = {"task_dir": str(task), "cell": "INV", "spec": {},
                   "outputs": {}}
            self.assertEqual(service.discover(job), spf.resolve())
            job["outputs"] = {"netlist": str(spf)}
            self.assertEqual(service.discover(job), spf.resolve())

    def test_missing_netlist_raises(self):
        with tempfile.TemporaryDirectory() as tmp:
            job = {"task_dir": tmp, "cell": "INV", "spec": {}, "outputs": {}}
            with self.assertRaises(ToolError):
                service.discover(job)


class TopRankings(unittest.TestCase):
    def test_ground_ranking_is_available(self):
        from pex88.parasitics.model import NetData
        nets = []
        for name, ground in (("A", 1e-15), ("B", 5e-15), ("C", 2e-15)):
            net = NetData(name=name, total_c=6e-15)
            net.terminals = ["P"]
            net.resistors = [("P", "n", 1.0)]
            net.capacitors = [("n", None, ground, "ground")]
            nets.append(net)
        summary = {"nets": [
            {"name": n.name, "c_total": 6e-15, "c_ground": n.capacitors[0][2],
             "c_coupling": 6e-15 - n.capacitors[0][2], "r_path": 1.0,
             "rc": 6e-15, "coupling_ratio": 0.0, "nodes": 2, "fanout": 1,
             "r_edges": 1, "c_edges": 1}
            for n in nets], "top": {}}
        public = service.public_summary(summary)
        self.assertEqual([n["name"] for n in public["top"]["ground"]],
                         ["B", "C", "A"])
        self.assertNotIn("nets", public)
