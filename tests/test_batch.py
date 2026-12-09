"""Checks for the batch matrix expansion."""

import unittest

from pex88.batch import expand, split_list
from pex88.technologies import TECHNOLOGIES


def tech(tech_id):
    return next(t for t in TECHNOLOGIES if t["id"] == tech_id)


class Matrix(unittest.TestCase):
    def test_split_list(self):
        self.assertEqual(split_list("a,b c"), ["a", "b", "c"])
        self.assertEqual(split_list("a,a"), ["a"])
        self.assertEqual(split_list(""), [])

    def test_default_matrix_is_one_job_per_cell(self):
        matrix = expand(tech("t12"), ["INV", "NAND2"])
        self.assertEqual(len(matrix), 2)
        self.assertEqual(matrix[0], {"cell": "INV", "corner": "typical",
                                     "format": "dspf", "level": "transistor"})

    def test_full_sweep(self):
        matrix = expand(tech("t12"), ["INV"], "typical,cworst",
                        "dspf,spectre", "transistor,gate")
        self.assertEqual(len(matrix), 8)
        self.assertEqual({m["corner"] for m in matrix}, {"typical", "cworst"})

    def test_gf22_corners(self):
        matrix = expand(tech("gf22"), ["bgr"], "nominal,FuncRCmax", "dspf", "transistor")
        self.assertEqual([m["corner"] for m in matrix], ["nominal", "FuncRCmax"])

    def test_rejects_unknown_corner(self):
        with self.assertRaises(ValueError):
            expand(tech("t28"), ["INV"], "cworst")

    def test_rejects_gf22_gate(self):
        with self.assertRaises(ValueError):
            expand(tech("gf22"), ["bgr"], "nominal", "dspf", "gate")

    def test_limit(self):
        with self.assertRaises(ValueError):
            expand(tech("t12"), ["INV", "NAND2"], "typical,cbest,cworst,rcbest,rcworst",
                   "dspf,spectre", "transistor,gate", limit=10)


class Corners(unittest.TestCase):
    def test_t12_corners(self):
        self.assertEqual(tech("t12")["corners"],
                         ["typical", "cbest", "cworst", "rcbest", "rcworst"])

    def test_gf22_corners(self):
        self.assertEqual(tech("gf22")["corners"],
                         ["nominal", "FuncCmax", "FuncCmin", "FuncRCmax", "FuncRCmin"])

    def test_t28_stays_nominal(self):
        self.assertEqual(tech("t28")["corners"], ["nominal"])


if __name__ == "__main__":
    unittest.main()
