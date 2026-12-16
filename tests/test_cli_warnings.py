"""CLI warnings: job summary, stderr prefix and pre-submit checks."""

import contextlib
import io
import tempfile
import unittest
from pathlib import Path

from pex88 import cli


class JobSummaryWarnings(unittest.TestCase):
    def test_merges_job_and_output_warnings(self):
        job = {
            "id": "j1", "status": "done", "warnings": ["a"],
            "xcell_hits": {"cfmom_2t": 2},
            "outputs": {"warnings": ["b"], "extraction_mode": "GATE-LEVEL"},
        }
        summary = cli._job_summary(job)
        self.assertEqual(summary["warnings"], ["a", "b"])
        self.assertEqual(summary["xcell_hits"], {"cfmom_2t": 2})
        self.assertEqual(summary["extraction_mode"], "GATE-LEVEL")

    def test_no_warnings_is_an_empty_list(self):
        self.assertEqual(cli._job_summary({"id": "j2", "status": "done"})["warnings"], [])

    def test_emit_warnings_prefixes_stderr(self):
        err = io.StringIO()
        with contextlib.redirect_stderr(err):
            cli._emit_warnings(["one", "two"])
        self.assertEqual(err.getvalue(), "WARNING: one\nWARNING: two\n")

    def test_emit_error_uses_first_line(self):
        err = io.StringIO()
        with contextlib.redirect_stderr(err):
            cli._emit_error({"error": "first line\nsecond line"})
        self.assertEqual(err.getvalue(), "ERROR: first line\n")


class PreflightWarnings(unittest.TestCase):
    def _cdl(self, text):
        handle = tempfile.NamedTemporaryFile("w", suffix=".cdl", delete=False)
        handle.write(text)
        handle.close()
        self.addCleanup(Path(handle.name).unlink)
        return handle.name

    def test_empty_power_nets_warn(self):
        cdl = self._cdl(".SUBCKT CELL A Y\n.ENDS\n")
        spec = {"cdl": cdl, "cell": "CELL", "level": "gate", "power_nets": ""}
        warns = cli._preflight_warnings(spec, {}, {"id": "t28"})
        self.assertTrue(any("POWER_NETS is empty" in w for w in warns))

    def test_named_power_nets_do_not_warn(self):
        cdl = self._cdl(".SUBCKT CELL VDD VSS A Y\n.ENDS\n")
        spec = {"cdl": cdl, "cell": "CELL", "level": "gate", "power_nets": "VDD VSS"}
        self.assertEqual(cli._preflight_warnings(spec, {}, {"id": "t28"}), [])

    def test_gate_level_skips_the_xcell_check(self):
        cdl = self._cdl(".SUBCKT CELL VDD VSS A Y\n.ENDS\n")
        spec = {"cdl": cdl, "cell": "CELL", "level": "gate", "power_nets": "VDD VSS"}
        self.assertEqual(cli._preflight_warnings(spec, {}, {"id": "t28"}), [])


class ParserOptions(unittest.TestCase):
    def test_run_and_batch_expose_strict(self):
        parser = cli.build_parser()
        args = parser.parse_args(["run", "--cell", "X", "--strict", "--wait"])
        self.assertTrue(args.strict)
        args = parser.parse_args(["batch", "--lib", "L", "--cdslib", "cds.lib",
                                  "--strict", "--wait"])
        self.assertTrue(args.strict and args.wait)
        args = parser.parse_args(["reduce", "j1", "--strict"])
        self.assertTrue(args.strict)


if __name__ == "__main__":
    unittest.main()
