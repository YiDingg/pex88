"""site/site.yaml supplies the lab paths; the code keeps relative defaults."""

import os
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from pex88 import backup, config, profile


class SitePaths(unittest.TestCase):
    def setUp(self):
        self.root = Path(tempfile.mkdtemp(prefix="pex88-site-"))
        self.site = self.root / "site"
        self.site.mkdir()
        self.patch = mock.patch.object(profile, "SITE_DIR", self.site)
        self.patch.start()
        profile._SITE_PATHS_CACHE.clear()

    def tearDown(self):
        self.patch.stop()
        profile._SITE_PATHS_CACHE.clear()

    def write(self, text):
        (self.site / "site.yaml").write_text(text, encoding="utf-8")
        profile._SITE_PATHS_CACHE.clear()

    def test_defaults_are_account_relative(self):
        paths = profile.site_paths()
        self.assertEqual(paths["work_root"], "~/PEX88/%s")
        out = Path(config.default_out_root("alice"))
        self.assertEqual(out.parts[-2:], ("PEX88", "alice"))
        self.assertNotIn("/opt/", str(out))
        self.assertEqual(paths["kb_dir"], "")
        self.assertEqual(paths["backup_root"], "")

    def test_site_file_wins(self):
        self.write("work_root: /lab/Work_%s/PEX88\nkb_dir: /lab/kb\n"
                   "backup_root: /lab/bak\n")
        self.assertEqual(profile.site_paths()["kb_dir"], "/lab/kb")
        self.assertEqual(backup.default_root(), "/lab/bak")
        out = config.default_out_root("bob")
        self.assertIn("Work_bob", out)
        self.assertTrue(out.endswith("PEX88"))

    def test_env_overrides_backup_root(self):
        self.write("backup_root: /lab/bak\n")
        with mock.patch.dict(os.environ, {"PEX88_BACKUP_ROOT": "/tmp/x"}):
            self.assertEqual(backup.default_root(), "/tmp/x")

    def test_bad_site_file_is_ignored(self):
        self.write("work_root: [not, a, mapping\n")
        self.assertEqual(profile.site_paths()["work_root"], "~/PEX88/%s")


if __name__ == "__main__":
    unittest.main()
