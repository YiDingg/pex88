"""Checks for the source.added include and LVS report summarising."""

import shutil
import tempfile
import unittest
from pathlib import Path

from pex88.backends.calibre import _include_source_added, _lvs_source_detail


class SourceAdded(unittest.TestCase):
    def setUp(self):
        self.root = Path(tempfile.mkdtemp(prefix="pex88-lvs-", dir=Path(__file__).parent))
        self.cdl = self.root / "in" / "INV.cdl"
        self.cdl.parent.mkdir(parents=True)
        self.added = self.root / "source.added"
        self.added.write_text(".SUBCKT rupolym PLUS MINUS\n.ENDS\n", encoding="utf-8")

    def tearDown(self):
        shutil.rmtree(self.root, ignore_errors=True)

    def test_inserts_include_once(self):
        self.cdl.write_text(".SUBCKT INV A Y\n.ENDS\n", encoding="utf-8")
        _include_source_added(self.cdl, self.added)
        text = self.cdl.read_text(encoding="utf-8")
        self.assertTrue(text.startswith('.INCLUDE "%s"' % self.added.resolve()))
        self.assertIn(".SUBCKT INV A Y", text)
        _include_source_added(self.cdl, self.added)
        self.assertEqual(self.cdl.read_text(encoding="utf-8").count(".INCLUDE"), 1)

    def test_keeps_existing_include(self):
        original = ".INCLUDE /pdk/source.added\n.SUBCKT INV A Y\n.ENDS\n"
        self.cdl.write_text(original, encoding="utf-8")
        _include_source_added(self.cdl, self.added)
        self.assertEqual(self.cdl.read_text(encoding="utf-8"), original)

    def test_missing_files_are_ignored(self):
        _include_source_added(self.root / "absent.cdl", self.added)
        self.assertFalse((self.root / "absent.cdl").exists())

    def test_report_detail(self):
        report = self.root / "lvs.report"
        report.write_text(
            "LVS Netlist Compiler - Errors and Warnings\n"
            'Error: No matching ".SUBCKT" statement for "rupolym" at line 25\n'
            "Error: No matching \".SUBCKT\" statement for \"cfmom_2t\" at line 27\n"
            "OVERALL COMPARISON RESULTS\n",
            encoding="utf-8")
        detail = _lvs_source_detail(self.root)
        self.assertIn("rupolym", detail)
        self.assertIn("cfmom_2t", detail)

    def test_report_missing(self):
        self.assertEqual(_lvs_source_detail(self.root), "")


if __name__ == "__main__":
    unittest.main()
