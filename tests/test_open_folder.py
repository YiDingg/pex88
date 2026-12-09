"""Resolve the user's X display for the Open folder button."""

import stat as statmod
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from pex88 import web


class FakeStat:
    def __init__(self, mode, uid):
        self.st_mode = mode
        self.st_uid = uid


class UserDisplay(unittest.TestCase):
    def setUp(self):
        self.root = Path(tempfile.mkdtemp(prefix="pex88-x11-"))
        for name in ("X2", "X6", "X19", "X99", "Xabc"):
            (self.root / name).write_text("", encoding="utf-8")

    def tearDown(self):
        for p in self.root.iterdir():
            p.unlink()
        self.root.rmdir()

    def _stat(self, path):
        name = Path(path).name
        mode = statmod.S_IFSOCK if name in ("X2", "X6", "X19") else statmod.S_IFREG
        return FakeStat(mode, 1016)

    def _call(self):
        with mock.patch("pex88.web.os.getuid", return_value=1016, create=True), \
                mock.patch("pex88.web.os.stat", side_effect=self._stat):
            return web._user_display(str(self.root))

    def test_pick_highest_socket(self):
        self.assertEqual(self._call(), ":19")

    def test_ignore_regular_files_and_bad_names(self):
        with mock.patch("pex88.web.os.getuid", return_value=1016, create=True), \
                mock.patch("pex88.web.os.stat",
                           side_effect=lambda p: FakeStat(statmod.S_IFREG, 1016)):
            self.assertEqual(web._user_display(str(self.root)), "")

    def test_missing_dir(self):
        with mock.patch("pex88.web.os.getuid", return_value=1016, create=True):
            self.assertEqual(web._user_display(str(self.root / "none")), "")


if __name__ == "__main__":
    unittest.main()
