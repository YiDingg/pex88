"""Checks for the TSMC iCellmap to Calibre cellmap conversion."""

import tempfile
import unittest
from pathlib import Path

from pex88 import cellmap
from pex88.util import ToolError

SAMPLE = """
- model: nch_svt_mac
  cellview: { lib: tsmcN12, cell: nch_svt_mac, view: ivpcell }
  pin: { D: D, G: G, S: S, B: B }
  pmExclude: { fingers: "1", m: "1", nf_flag: "0" }
- model: cfmom_2t_p80
  cellview: { lib: tsmcN12, cell: cfmom_2t_p80, view: symbol }
  pin: { PLUS: PLUS, MINUS: MINUS }
  pmExclude: { m: "1" }
- model: r
  cellview: { lib: analogLib, cell: res, view: symbol }
  pin: { PLUS: PLUS, MINUS: MINUS }
"""


class Conversion(unittest.TestCase):
    def test_models_become_calibre_entries(self):
        text = cellmap.calibre_cellmap(cellmap.yaml.safe_load(SAMPLE))
        self.assertIn("(nch_svt_mac\n\t(tsmcN12 nch_svt_mac symbol)", text)
        self.assertIn("\t\t(d D)\n\t\t(g G)\n\t\t(s S)\n\t\t(b B)", text)
        self.assertIn("(nil fingers 1)", text)
        self.assertIn("(nil model nch_svt_mac)", text)
        self.assertIn("(cfmom_2t_p80\n\t(tsmcN12 cfmom_2t_p80 symbol)", text)
        self.assertIn("\t\t(plus PLUS)\n\t\t(minus MINUS)", text)
        # analogLib parasitics must use the ((p <cell> <device>) ...) header,
        # single-name pins, and no parameter block; a plain (r ...) header is
        # rejected by fdiBA with FDI3032.
        self.assertIn("((p res r)\n\t(analogLib res symbol)\n\t(\n\t\t(PLUS)\n"
                      "\t\t(MINUS)\n\t)\n)", text)

    def test_convert_writes_the_file(self):
        with tempfile.TemporaryDirectory() as tmp:
            src = Path(tmp) / "icellmap.yaml"
            src.write_text(SAMPLE, encoding="utf-8")
            dest = cellmap.convert(src, Path(tmp) / "cellmap.calibre")
            self.assertTrue(dest.is_file())
            self.assertIn("(nil model nch_svt_mac)", dest.read_text(encoding="utf-8"))

    def test_empty_mapping_is_rejected(self):
        with self.assertRaises(ToolError):
            cellmap.calibre_cellmap([])


if __name__ == "__main__":
    unittest.main()
