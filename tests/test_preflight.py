"""Checks for submit-time library/technology preflight."""

import shutil
import tempfile
import unittest
from pathlib import Path

from pex88 import preflight
from pex88.config import DEFAULTS


class Preflight(unittest.TestCase):
    def setUp(self):
        self.root = Path(tempfile.mkdtemp(prefix="pex88-preflight-", dir=Path(__file__).parent))
        self.lib = self.root / "worklib"
        self.cell = self.lib / "AND"
        for view in ("layout", "schematic"):
            (self.cell / view).mkdir(parents=True)
            (self.cell / view / "dummy").write_text("x", encoding="utf-8")
        self.cdslib = self.root / "cds.lib"
        self.cdslib.write_text("DEFINE worklib %s\n" % self.lib, encoding="utf-8")

    def tearDown(self):
        shutil.rmtree(self.root, ignore_errors=True)

    def write_tech(self, name):
        (self.lib / "data.dm").write_bytes(
            b"\x00techLibName\x00" + name.encode() + b"\x00other\x00")

    def spec(self, tech):
        return {"technology": tech, "mode": "lib", "cell": "AND", "lib": "worklib",
                "view": "layout", "cdl_view": "schematic", "cdslib": str(self.cdslib)}

    def test_reads_tech_lib_name(self):
        self.write_tech("tsmcN28")
        self.assertEqual(preflight.tech_lib_name(self.lib), "tsmcN28")

    def test_matching_technology_passes(self):
        self.write_tech("tsmcN28")
        self.assertEqual(preflight.check(self.spec("t28"), DEFAULTS), [])

    def test_wrong_technology_is_blocked(self):
        self.write_tech("tsmcN28")
        errors = preflight.check(self.spec("gf45"), DEFAULTS)
        self.assertTrue(errors)
        self.assertIn("tsmcN28", errors[0])
        self.assertIn("45spclo", errors[0])

    def test_missing_view_is_blocked(self):
        self.write_tech("tsmcN28")
        shutil.rmtree(self.cell / "schematic")
        (self.cell / "schematic").mkdir()
        errors = preflight.check(self.spec("t28"), DEFAULTS)
        self.assertTrue(any("Schematic/CDL" in e for e in errors))

    def test_missing_library_is_blocked(self):
        self.write_tech("tsmcN28")
        spec = self.spec("t28")
        spec["lib"] = "nosuchlib"
        errors = preflight.check(spec, DEFAULTS)
        self.assertTrue(errors)
        self.assertIn("not defined", errors[0])

    def test_missing_tech_tag_is_blocked(self):
        errors = preflight.check(self.spec("t28"), DEFAULTS)
        self.assertTrue(any("techLibName" in e for e in errors))


if __name__ == "__main__":
    unittest.main()
