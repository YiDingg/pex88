"""Checks for the v2 task layout helpers."""

import shutil
import tempfile
import unittest
from pathlib import Path

from pex88 import paths


class Layout(unittest.TestCase):
    def setUp(self):
        self.root = Path(tempfile.mkdtemp(prefix="pex88-paths-", dir=Path(__file__).parent))

    def tearDown(self):
        shutil.rmtree(self.root, ignore_errors=True)

    def test_legacy_layout(self):
        (self.root / "in").mkdir()
        (self.root / "lvs.report").write_text("x", encoding="utf-8")
        self.assertFalse(paths.is_v2(self.root))
        self.assertEqual(paths.deck(self.root, "pex.deck"), self.root / "pex.deck")
        self.assertEqual(paths.lvs_report(self.root), self.root / "lvs.report")
        self.assertEqual(paths.svdb(self.root), self.root / "svdb")
        self.assertEqual(paths.netlist(self.root, "AND", "dspf"),
                         self.root / "AND.dspf")

    def test_v2_layout(self):
        (self.root / "decks").mkdir()
        (self.root / "out").mkdir()
        (self.root / "lvs").mkdir()
        (self.root / "lvs" / "lvs.report").write_text("x", encoding="utf-8")
        self.assertTrue(paths.is_v2(self.root))
        self.assertEqual(paths.deck(self.root, "pex.deck"),
                         self.root / "decks" / "pex.deck")
        self.assertEqual(paths.lvs_report(self.root), self.root / "lvs" / "lvs.report")
        self.assertEqual(paths.svdb(self.root), self.root / "lvs" / "svdb")
        self.assertEqual(paths.netlist(self.root, "AND", "dspf"),
                         self.root / "out" / "AND.dspf")

    def test_svdb_sees_the_running_directory(self):
        (self.root / "decks").mkdir()
        (self.root / "svdb").mkdir()
        self.assertEqual(paths.svdb(self.root), self.root / "svdb")
        (self.root / "lvs" / "svdb").mkdir(parents=True)
        self.assertEqual(paths.svdb(self.root), self.root / "lvs" / "svdb")


class UniformLayout(unittest.TestCase):
    def setUp(self):
        self.root = Path(tempfile.mkdtemp(prefix="pex88-newtask-", dir=Path(__file__).parent))

    def tearDown(self):
        shutil.rmtree(self.root, ignore_errors=True)

    def test_new_task_dir_is_v2_for_every_technology(self):
        from pex88.export import new_task_dir
        task = new_task_dir(self.root, "INV")
        for sub in ("in", "pdk", "decks", "lvs", "out", "reduction", "logs"):
            self.assertTrue((task / sub).is_dir(), sub)
        self.assertTrue(paths.is_v2(task))

    def test_default_level_is_gate_for_t28_and_t12(self):
        from pex88 import config as cfgmod, technologies
        cfg = cfgmod.load_config()
        expected = {"gf45": "transistor", "gf22": "transistor",
                    "t28": "gate", "t12": "gate"}
        for tid, want in expected.items():
            tech = technologies.technology(cfg, tid)
            self.assertEqual(tech["default_level"], want, tid)
            ids = [item["id"] for item in tech["levels"]]
            self.assertIn(want, ids, tid)

    def test_capabilities_are_data_not_technology_branches(self):
        from pex88 import technologies
        gf45 = technologies.builtin_capabilities("gf45")
        t28 = technologies.builtin_capabilities("t28")
        self.assertEqual(gf45["netlist_ext"], "spf")
        self.assertFalse(gf45["has_level"])
        self.assertFalse(gf45["clean_svdb"])
        self.assertTrue(gf45["starrc_outputs"])
        self.assertIsNone(t28["netlist_ext"])
        self.assertTrue(t28["has_level"])
        self.assertFalse(technologies.builtin_capabilities("gf22")["has_level"])
        self.assertTrue(t28["clean_svdb"])
        self.assertFalse(t28["starrc_outputs"])


if __name__ == "__main__":
    unittest.main()
