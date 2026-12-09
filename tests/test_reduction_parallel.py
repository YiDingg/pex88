"""Worker-count rules and parallel/sequential plan equivalence."""

import multiprocessing
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from pex88.reduction import parallel, service

DSPF = """*|DSPF 1.5
*|DESIGN demo
*|GROUND_NET VSS
.subckt demo A B C VSS
*|NET A 2f
*|P (A B 0.0 1.0 2.0)
*|I (M0:d M0 d B 0.0 1.0 2.0)
Cg_a A VSS 1f
R_a A M0:d 10
R_ab M0:d B 20
*|NET B 2f
*|P (B B 0.0 2.0 2.0)
Cg_b B VSS 2f
R_b B C 30
*|NET C 1f
*|P (C B 0.0 3.0 2.0)
Cg_c C VSS 1f
R_c C VSS 40
.ends
"""


class AutoWorkers(unittest.TestCase):
    def call(self, requested, nets, cap=8, load=1.0):
        with mock.patch.object(parallel.os, "cpu_count", return_value=64), \
                mock.patch.object(parallel.os, "getloadavg",
                                   return_value=(load, 1.0, 1.0), create=True):
            return parallel.resolve_processes(requested, nets, cap)

    def test_auto_scales_with_nets(self):
        self.assertEqual(self.call(0, 306), 8)
        self.assertEqual(self.call(0, 40), 5)
        self.assertEqual(self.call(0, 16), 2)
        self.assertEqual(self.call(0, 8), 2)
        self.assertEqual(self.call(0, 1), 1)

    def test_auto_honours_the_cap(self):
        self.assertEqual(self.call(0, 306, cap=4), 4)
        self.assertEqual(self.call(0, 306, cap=16), 16)

    def test_explicit_value_is_clamped(self):
        self.assertEqual(self.call(4, 100), 4)
        self.assertEqual(self.call(99, 100), 64)  # capped by CPUs only
        self.assertEqual(self.call(3, 2), 2)     # never more than nets

    def test_load_average_does_not_change_the_pool(self):
        self.assertEqual(self.call(0, 306, load=100.0), 8)


class ParallelPlan(unittest.TestCase):
    def task(self, tmp):
        task = Path(tmp)
        (task / "demo.dspf").write_text(DSPF, encoding="utf-8")
        return {"id": "par-demo", "task_dir": str(task), "cell": "demo",
                "spec": {"cell": "demo"}}

    def test_serial_plan_has_all_nets(self):
        with tempfile.TemporaryDirectory() as tmp:
            plan = service.build_plan(self.task(tmp), processes=1)
        self.assertEqual(sorted(plan.reductions), ["A", "B", "C"])

    @unittest.skipUnless("fork" in multiprocessing.get_all_start_methods(),
                         "needs fork")
    def test_parallel_matches_serial(self):
        with tempfile.TemporaryDirectory() as tmp:
            job = self.task(tmp)
            serial = service.build_plan(job, processes=1)
            pooled = service.build_plan(job, processes=2)
        self.assertEqual(sorted(serial.reductions), sorted(pooled.reductions))
        for name in serial.reductions:
            one, two = serial.reductions[name], pooled.reductions[name]
            self.assertEqual(one.terminals, two.terminals)
            self.assertEqual(len(one.branch_r), len(two.branch_r))
            self.assertAlmostEqual(one.total_c, two.total_c, places=20)
            self.assertAlmostEqual(one.r_error, two.r_error, places=9)

    def test_worker_count_is_not_part_of_the_plan_cache_key(self):
        with tempfile.TemporaryDirectory() as tmp:
            job = self.task(tmp)
            service.clear_plan_cache()
            first = service.build_plan_cached(job, processes=1)
            second = service.build_plan_cached(job, processes=4)
        self.assertIs(first, second)
