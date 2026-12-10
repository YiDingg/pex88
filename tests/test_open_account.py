#!/usr/bin/env python3
"""Guard the release-path construction contract in open-account.sh."""

import subprocess
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SCRIPT = ROOT / "tools" / "open-account.sh"


class OpenAccountRelease(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.text = SCRIPT.read_text(encoding="utf-8")

    def test_shell_syntax(self):
        result = subprocess.run(["bash", "-n", "tools/open-account.sh"], cwd=ROOT, capture_output=True, text=True)
        self.assertEqual(result.returncode, 0, result.stderr)

    def test_release_is_resolved_and_checked_before_policy_backup(self):
        resolve = self.text.index('RELEASE=$(realpath -e -- "$DEST/current")')
        check = self.text.index('[ "${RELEASE%/*}" != "$DEST" ]', resolve)
        backup = self.text.index('cp -a "$SITE"', check)
        release_msg = self.text.index('echo "  release: $RELEASE (VERSION $VER)"', check)
        self.assertLess(resolve, check)
        self.assertLess(check, release_msg)
        self.assertLess(release_msg, backup)
        self.assertLess(self.text.index('test -d "$DEST/pex88_kb"'), backup)

    def test_version_file_matches_versioned_directory(self):
        version = self.text.index('VER=$(<"$RELEASE/VERSION")')
        format_check = self.text.index('[[ "$VER" =~ ^[0-9]+\\.[0-9]+\\.[0-9]+$ ]]', version)
        path_check = self.text.index('[ "$RELEASE" != "$DEST/v$VER" ]', format_check)
        self.assertLess(version, format_check)
        self.assertLess(format_check, path_check)

    def test_acl_uses_resolved_release(self):
        self.assertIn('setfacl -R  -m "u:$ACC:rX" "$RELEASE"', self.text)
        self.assertIn('setfacl -R -d -m "u:$ACC:rX" "$RELEASE"', self.text)
        self.assertNotIn('"$DEST/$VER"', self.text)


if __name__ == "__main__":
    unittest.main()
