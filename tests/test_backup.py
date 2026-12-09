"""Pre-write snapshots of the small state files."""

import os
import tempfile
import time
import unittest
from pathlib import Path
from unittest import mock

from pex88 import backup
from pex88.util import atomic_write_json


class Store(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        root = Path(self.tmp.name)
        self.home = root / "home"
        self.kb = root / "kb"
        self.site = root / "site"
        for path in (self.home, self.kb, self.site):
            path.mkdir(parents=True, exist_ok=True)
        self.env = mock.patch.dict(os.environ, {
            "PEX88_HOME": str(self.home),
            "PEX88_BACKUP_ROOT": str(root / "store"),
        })
        self.env.start()

    def tearDown(self):
        self.env.stop()
        self.tmp.cleanup()

    def test_key_for_covers_only_the_state_files(self):
        self.assertEqual(backup.key_for(self.home / "config.json"), "config.json")
        self.assertEqual(backup.key_for(self.home / "token"), "token")
        self.assertEqual(backup.key_for(self.home / "stats" / "stage_times.json"),
                         "stats/stage_times.json")
        self.assertIsNone(backup.key_for(self.home / "cache" / "x.bin"))
        self.assertIsNone(backup.key_for(self.home / "run" / "web.pid"))

    def test_site_and_kb_keys(self):
        kb = self.kb / "causes.json"
        kb.write_text("{}", encoding="utf-8")
        self.assertEqual(backup.key_for(kb, kb_dir=str(self.kb)), "kb/causes.json")
        policy = self.site / "access.yaml"
        policy.write_text("default_policy: deny\n", encoding="utf-8")
        self.assertEqual(backup.key_for(policy, site_dir=str(self.site)),
                         "site/access.yaml")


class Snapshot(Store):
    def test_snapshot_copies_the_current_content(self):
        cfg = self.home / "config.json"
        cfg.write_text('{"a": 1}', encoding="utf-8")
        dest = backup.snapshot(cfg)
        self.assertIsNotNone(dest)
        self.assertEqual(dest.read_text(encoding="utf-8"), '{"a": 1}')

    def test_identical_content_is_not_snapshotted_twice(self):
        cfg = self.home / "config.json"
        cfg.write_text('{"a": 1}', encoding="utf-8")
        self.assertIsNotNone(backup.snapshot(cfg))
        self.assertIsNone(backup.snapshot(cfg))
        cfg.write_text('{"a": 2}', encoding="utf-8")
        self.assertIsNotNone(backup.snapshot(cfg))

    def test_uncovered_paths_are_ignored(self):
        other = self.home / "cache" / "blob.bin"
        other.parent.mkdir(parents=True, exist_ok=True)
        other.write_bytes(b"x")
        self.assertIsNone(backup.snapshot(other))

    def test_atomic_write_json_snapshots_the_previous_version(self):
        cfg = self.home / "config.json"
        cfg.write_text('{"a": 1}', encoding="utf-8")
        atomic_write_json(cfg, {"a": 2})
        rows = backup.entries("config.json")["config.json"]
        self.assertEqual(len(rows), 1)
        self.assertEqual(Path(rows[0][3]).read_text(encoding="utf-8"), '{"a": 1}')

    def test_snapshot_all_covers_kb_and_site(self):
        (self.kb / "causes.json").write_text("{}", encoding="utf-8")
        (self.site / "access.yaml").write_text("x: 1\n", encoding="utf-8")
        written = backup.snapshot_all(kb_dir=str(self.kb), site_dir=str(self.site))
        names = sorted(key for key, _ in written)
        self.assertIn("kb/causes.json", names)
        self.assertIn("site/access.yaml", names)


class Restore(Store):
    def test_restore_writes_the_old_content_back(self):
        cfg = self.home / "config.json"
        cfg.write_text('{"a": 1}', encoding="utf-8")
        dest = backup.snapshot(cfg, "write")
        stamp = dest.name.split("__")[0]
        cfg.write_text('{"a": 2}', encoding="utf-8")
        target = backup.restore("config.json", stamp)
        self.assertEqual(target.read_text(encoding="utf-8"), '{"a": 1}')
        # The overwritten version is kept, so restore itself is reversible.
        self.assertGreaterEqual(len(backup.entries("config.json")["config.json"]), 2)

    def test_restore_unknown_stamp_raises(self):
        with self.assertRaises(FileNotFoundError):
            backup.restore("config.json", "19990101-000000")


class Prune(Store):
    def test_old_snapshots_are_removed(self):
        cfg = self.home / "config.json"
        cfg.write_text("{}", encoding="utf-8")
        dest = backup.snapshot(cfg)
        old = time.time() - 400 * 86400
        os.utime(dest, (old, old))
        removed = backup.prune(keep_days=360)
        self.assertEqual(removed, 1)
        self.assertEqual(backup.entries("config.json"), {})

    def test_recent_snapshots_survive(self):
        cfg = self.home / "config.json"
        cfg.write_text("{}", encoding="utf-8")
        backup.snapshot(cfg)
        self.assertEqual(backup.prune(keep_days=360), 0)


class Health(Store):
    def test_no_heartbeat_is_reported(self):
        check = backup.health()
        self.assertFalse(check["ok"])
        self.assertTrue(any("heartbeat" in r for r in check["reasons"]))

    def test_baseline_writes_a_heartbeat(self):
        (self.kb / "causes.json").write_text("{}", encoding="utf-8")
        backup.snapshot_all(reason="daily", kb_dir=str(self.kb),
                            site_dir=str(self.site))
        check = backup.health()
        self.assertTrue(check["ok"], check["reasons"])
        self.assertIsNotNone(check["age_hours"])
        self.assertLess(check["age_hours"], 1)

    def test_stale_heartbeat_is_reported(self):
        (self.kb / "causes.json").write_text("{}", encoding="utf-8")
        backup.snapshot_all(reason="daily", kb_dir=str(self.kb),
                            site_dir=str(self.site))
        old = time.time() - 72 * 3600
        os.utime(backup.heartbeat_path(), (old, old))
        # The file mtime is not the timestamp; rewrite the payload instead.
        import json
        data = json.loads(backup.heartbeat_path().read_text(encoding="utf-8"))
        data["epoch"] = int(old)
        backup.heartbeat_path().write_text(json.dumps(data), encoding="utf-8")
        check = backup.health(stale_hours=48)
        self.assertFalse(check["ok"])
        self.assertTrue(any("ago" in r for r in check["reasons"]))

    def test_failed_snapshot_is_recorded_not_raised(self):
        cfg = self.home / "config.json"
        cfg.write_text("{}", encoding="utf-8")
        with mock.patch.object(backup.shutil, "copy2", side_effect=OSError("disk full")):
            self.assertIsNone(backup.snapshot(cfg, "write"))
        log = (backup.store() / backup.ERROR_LOG).read_text(encoding="utf-8")
        self.assertIn("disk full", log)
        check = backup.health()
        self.assertTrue(any("error" in r for r in check["reasons"]))
        self.assertIn("disk full", check["error_last"])


class Status(Store):
    def test_status_counts_snapshots_and_bytes(self):
        cfg = self.home / "config.json"
        cfg.write_text("{}", encoding="utf-8")
        backup.snapshot(cfg)
        data = backup.status()
        self.assertEqual(data["keys"], 1)
        self.assertEqual(data["snapshots"], 1)
        self.assertGreater(data["bytes"], 0)


if __name__ == "__main__":
    unittest.main()
