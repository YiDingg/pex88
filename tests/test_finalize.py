"""Checks for post-success task trimming."""

import gzip
import shutil
import tempfile
import unittest
from pathlib import Path

from pex88.jobs import _finalize_task
from pex88.util import read_text, tail_file


class Finalize(unittest.TestCase):
    def setUp(self):
        self.root = Path(tempfile.mkdtemp(prefix="pex88-final-", dir=Path(__file__).parent))
        for sub in ("decks", "lvs", "logs", "out", "sim", "reduction"):
            (self.root / sub).mkdir()
        (self.root / "lvs" / "svdb").mkdir()
        (self.root / "lvs" / "svdb" / "pex.db").mkdir()
        (self.root / "lvs" / "svdb" / "pex.db" / "data").write_bytes(b"x" * 10)
        (self.root / "logs" / "run.log").write_text("hello\nworld\n", encoding="utf-8")
        (self.root / ".dspf2oa_rc").mkdir()
        (self.root / ".dspf2oa_rc" / "x").write_text("x", encoding="utf-8")
        self.job = {"task_dir": str(self.root),
                    "spec": {"technology": "t28"}}

    def tearDown(self):
        shutil.rmtree(self.root, ignore_errors=True)

    def test_success_trims_svdb_temp_sim_and_log(self):
        result = _finalize_task(self.job)
        self.assertEqual(result, {"svdb_stats": {"files": 1, "bytes": 10}, "cleanup_warnings": []})
        self.assertFalse((self.root / "lvs" / "svdb").exists())
        self.assertFalse((self.root / ".dspf2oa_rc").exists())
        self.assertFalse((self.root / "sim").exists())
        self.assertFalse((self.root / "logs" / "run.log").exists())
        gz = self.root / "logs" / "run.log.gz"
        self.assertTrue(gz.is_file())
        with gzip.open(gz, "rt", encoding="utf-8") as fh:
            self.assertEqual(fh.read(), "hello\nworld\n")
        self.assertEqual(read_text(self.root / "logs" / "run.log"),
                         "hello\nworld\n")
        text, _offset = tail_file(self.root / "logs" / "run.log", None, 100)
        self.assertIn("world", text)

    def test_legacy_job_keeps_svdb(self):
        shutil.rmtree(self.root / "decks")
        self.job["spec"] = {"technology": "gf45"}
        _finalize_task(self.job)
        self.assertTrue((self.root / "lvs" / "svdb").is_dir())


if __name__ == "__main__":
    unittest.main()
