"""GDS layout background rendering for the RC topology viewer."""

import struct
import tempfile
import unittest
from pathlib import Path

from pex88.parasitics import layout


def _rec(kind, dtype, payload=b""):
    length = 4 + len(payload)
    return struct.pack(">HBB", length, kind, dtype) + payload


def _gds(cell="demo"):
    out = bytearray()
    out += _rec(0x00, 0x02, struct.pack(">h", 600))
    out += _rec(0x01, 0x02, b"\x00" * 24)
    out += _rec(0x02, 0x06, b"LIB\x00")
    # UNITS omitted: the reader defaults to 0.001 um per DB unit.
    out += _rec(0x05, 0x02, b"\x00" * 24)
    out += _rec(0x06, 0x06, cell.encode() + b"\x00")
    out += _rec(0x08, 0x00)                       # BOUNDARY
    out += _rec(0x0D, 0x02, struct.pack(">h", 31))
    out += _rec(0x0E, 0x02, struct.pack(">h", 0))
    pts = [(0, 0), (1000, 0), (1000, 1000), (0, 1000), (0, 0)]
    xy = b"".join(struct.pack(">ii", x, y) for x, y in pts)
    out += _rec(0x10, 0x03, xy)
    out += _rec(0x11, 0x00)                       # ENDEL
    out += _rec(0x07, 0x00)                       # ENDSTR
    out += _rec(0x04, 0x00)                       # ENDLIB
    return bytes(out)


class GdsLayout(unittest.TestCase):
    def test_reads_boundary_and_units(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "demo.gds"
            path.write_bytes(_gds())
            units, structures = layout.read_gds(path)
        self.assertAlmostEqual(units, 0.001)
        self.assertIn("demo", structures)
        self.assertEqual(structures["demo"]["elements"][0]["layer"], 31)
        self.assertEqual(len(structures["demo"]["elements"][0]["points"]), 5)

    def test_render_svg_uses_transparent_layer_paths(self):
        with tempfile.TemporaryDirectory() as tmp:
            task = Path(tmp)
            (task / "in").mkdir()
            (task / "in" / "demo.gds").write_bytes(_gds())
            job = {"task_dir": str(task), "cell": "demo",
                   "spec": {"technology": "t28", "cell": "demo"}}
            svg = layout.render_svg(job, (0.0, 0.0, 1.0, 1.0))
        self.assertIsNotNone(svg)
        self.assertIn("<svg", svg)
        self.assertIn("fill-opacity=\"0.15\"", svg)
        self.assertIn("<path", svg)

    def test_render_svg_is_cached(self):
        from unittest import mock
        with tempfile.TemporaryDirectory() as tmp:
            task = Path(tmp)
            (task / "in").mkdir()
            (task / "in" / "demo.gds").write_bytes(_gds())
            job = {"task_dir": str(task), "cell": "demo",
                   "spec": {"technology": "t28", "cell": "demo"}}
            layout._SVG_CACHE.clear()
            with mock.patch.object(layout, "_flatten",
                                   wraps=layout._flatten) as flatten:
                first = layout.render_svg(job, (0.0, 0.0, 1.0, 1.0))
                second = layout.render_svg(job, (0.0, 0.0, 1.0, 1.0))
                self.assertEqual(flatten.call_count, 1)
        self.assertEqual(first, second)


if __name__ == "__main__":
    unittest.main()
