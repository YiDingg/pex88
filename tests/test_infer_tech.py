"""Technology inference for Virtuoso menu prefill."""

import shutil
import tempfile
import unittest
from pathlib import Path

from pex88.preflight import infer_technology


class InferTech(unittest.TestCase):
    def setUp(self):
        self.root = Path(tempfile.mkdtemp(prefix="pex88-infer-", dir=Path(__file__).parent))
        self.lib = self.root / "MyLib"
        self.lib.mkdir()
        (self.root / "cds.lib").write_text(
            "DEFINE MyLib %s\n" % self.lib, encoding="utf-8")

    def tearDown(self):
        shutil.rmtree(self.root, ignore_errors=True)

    def test_data_dm_wins(self):
        (self.lib / "data.dm").write_bytes(b"techLibName tsmcN12\n")
        tech, source = infer_technology("MyLib", str(self.root / "cds.lib"))
        self.assertEqual((tech, source), ("t12", "data.dm"))

    def test_library_name_fallback(self):
        tech, source = infer_technology("MyLib_tsmcN28", str(self.root / "cds.lib"))
        self.assertEqual((tech, source), ("t28", "path"))

    def test_cdslib_path_fallback(self):
        tech, source = infer_technology("unknown", "/x/cmos22fdsoi/cds.lib")
        self.assertEqual((tech, source), ("gf22", "path"))

    def test_gf45(self):
        tech, source = infer_technology("worklib", "/x/45SPCLO/cds.lib")
        self.assertEqual((tech, source), ("gf45", "path"))

    def test_unknown(self):
        tech, source = infer_technology("plain", str(self.root / "cds.lib"))
        self.assertEqual((tech, source), ("", "none"))


if __name__ == "__main__":
    unittest.main()
