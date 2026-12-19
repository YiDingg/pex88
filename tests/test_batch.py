"""Checks for the batch matrix expansion."""

import unittest

from pex88.batch import expand, split_list
from pex88.temperature import ParameterError, resolve_temperature, resolve_threads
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
                                     "format": "dspf", "level": "gate"})
        self.assertEqual(expand(tech("t28"), ["INV"])[0]["level"], "gate")
        self.assertEqual(expand(tech("gf22"), ["bgr"])[0]["level"], "transistor")
        self.assertEqual(expand(tech("gf45"), ["INV"])[0]["level"], "transistor")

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

    def test_limit_rejects_bool_and_fraction(self):
        for value in (True, 1.5, "1.5"):
            with self.subTest(value=value), self.assertRaises(ValueError):
                expand(tech("t12"), ["INV"], limit=value)


class NumericArguments(unittest.TestCase):
    def test_threads_and_temperature_reject_bool_and_fraction(self):
        for parser, values in ((resolve_threads, (True, 1.5, "1.5")),
                               (resolve_temperature, (False, 0.5, "0.5"))):
            for value in values:
                with self.subTest(parser=parser.__name__, value=value):
                    with self.assertRaises(ParameterError):
                        parser(value, 8 if parser is resolve_threads else 27)
        self.assertEqual(resolve_temperature(0, 27), 0)
        self.assertEqual(resolve_threads("16", 8), 16)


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
