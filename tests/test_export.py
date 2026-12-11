"""Offline tests for the cds.lib rewriting used by GDS/CDL export."""

import tempfile
import unittest
from pathlib import Path
from unittest import mock

from pex88 import export


class ResolvedCdslib(unittest.TestCase):
    def test_relative_define_is_anchored_at_the_source_file(self):
        with tempfile.TemporaryDirectory() as tmp:
            cfg = Path(tmp) / "cfg"
            lib = cfg / "libs" / "MyLib"
            lib.mkdir(parents=True)
            (lib / "cds.lib.marker").write_text("", encoding="utf-8")
            source = cfg / "cds.lib"
            original = "DEFINE MyLib ./libs/MyLib\n# keep this comment\n"
            source.write_text(original, encoding="utf-8")
            run = Path(tmp) / "a" / "b" / "run"
            target = export.resolved_cdslib(source, run)
            lines = target.read_text(encoding="utf-8").splitlines()
            self.assertEqual(lines[0], "DEFINE MyLib %s" % lib.resolve())
            self.assertIn("# keep this comment", lines)
            # The user's file is never modified.
            self.assertEqual(source.read_text(encoding="utf-8"), original)

    def test_include_is_flattened_with_its_own_base(self):
        with tempfile.TemporaryDirectory() as tmp:
            cfg = Path(tmp) / "cfg"
            (cfg / "sub").mkdir(parents=True)
            other = cfg / "otherlib"
            other.mkdir()
            (cfg / "sub" / "extra.lib").write_text(
                "DEFINE Other ../otherlib\n", encoding="utf-8")
            source = cfg / "cds.lib"
            source.write_text("INCLUDE sub/extra.lib\n", encoding="utf-8")
            target = export.resolved_cdslib(source, Path(tmp) / "run")
            text = target.read_text(encoding="utf-8")
            self.assertIn("DEFINE Other %s" % other.resolve(), text)
            self.assertNotIn("INCLUDE sub/extra.lib", text)

    def test_absolute_define_is_kept(self):
        with tempfile.TemporaryDirectory() as tmp:
            cfg = Path(tmp) / "cfg"
            cfg.mkdir()
            source = cfg / "cds.lib"
            source.write_text("DEFINE Abs /opt/libs/Abs\n", encoding="utf-8")
            target = export.resolved_cdslib(source, Path(tmp) / "run")
            self.assertIn("DEFINE Abs %s" % Path("/opt/libs/Abs").resolve(),
                          target.read_text(encoding="utf-8"))


class ExportUsesResolvedCdslib(unittest.TestCase):
    def test_gds_runs_with_the_rewritten_copy(self):
        with tempfile.TemporaryDirectory() as tmp:
            cfg = Path(tmp) / "cfg"
            (cfg / "libs" / "MyLib").mkdir(parents=True)
            source = cfg / "cds.lib"
            source.write_text("DEFINE MyLib ./libs/MyLib\n", encoding="utf-8")
            out_gds = Path(tmp) / "out" / "demo.gds"
            log = Path(tmp) / "logs" / "strmout.log"
            seen = {}

            def fake_run(cmd, cwd=None, log_path=None):
                seen["cwd"] = cwd
                seen["cdslib"] = Path(cwd, "cds.lib").read_text(encoding="utf-8")
                Path(cmd[cmd.index("-strmFile") + 1]).write_bytes(b"gds")
                Path(log_path).write_text("Cells: 1\n", encoding="utf-8")

            with mock.patch.object(export, "which", return_value="/bin/true"), \
                    mock.patch.object(export, "run_cmd", side_effect=fake_run):
                export.export_gds("demo", "MyLib", "layout", source, out_gds,
                                  log, Path(tmp) / "layer.map")
            self.assertEqual(seen["cwd"], str((Path(tmp) / "logs" / "strmout_run").resolve()))
            self.assertIn("DEFINE MyLib %s" % (cfg / "libs" / "MyLib").resolve(),
                          seen["cdslib"])

    def test_cdl_passes_the_rewritten_copy_to_si(self):
        with tempfile.TemporaryDirectory() as tmp:
            cfg = Path(tmp) / "cfg"
            (cfg / "libs" / "MyLib").mkdir(parents=True)
            source = cfg / "cds.lib"
            source.write_text("DEFINE MyLib ./libs/MyLib\n", encoding="utf-8")
            out_cdl = Path(tmp) / "out" / "demo.cdl"
            log = Path(tmp) / "logs" / "si.log"
            log.parent.mkdir(parents=True)
            run = Path(tmp) / "run"
            seen = {}

            def fake_run(cmd, cwd=None, log_path=None):
                seen["cmd"] = cmd
                out_cdl.write_text(".SUBCKT demo\n", encoding="utf-8")
                Path(log_path).write_text("ok\n", encoding="utf-8")

            with mock.patch.object(export, "which", return_value="/bin/true"), \
                    mock.patch.object(export, "run_cmd", side_effect=fake_run):
                export.export_cdl("demo", "MyLib", "schematic", source, out_cdl,
                                  log, run)
            cds_arg = seen["cmd"][seen["cmd"].index("-cdslib") + 1]
            self.assertEqual(Path(cds_arg), (run / "cds.lib").resolve())
            self.assertIn("DEFINE MyLib %s" % (cfg / "libs" / "MyLib").resolve(),
                          Path(cds_arg).read_text(encoding="utf-8"))


if __name__ == "__main__":
    unittest.main()
