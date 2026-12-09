"""Checks for the LVS virtual-connect options."""

import os
import shutil
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from pex88 import config, lvsopts

DECK = """#!tvf
tvf::VERBATIM {
LVS REPORT "lvs.report"
}
source "/pdk/calibre.lvs"
"""

COLON_DECK = """#!tvf
tvf::VERBATIM {
VIRTUAL CONNECT COLON YES
LVS POWER NAME POWER_NAME
}
"""

REPORT_DECK = """#!tvf
tvf::VERBATIM {
VIRTUAL CONNECT REPORT YES
LVS POWER NAME POWER_NAME
}
"""


class Deck(unittest.TestCase):
    def test_power_ground_insert(self):
        text = lvsopts.apply_virtual_connect(COLON_DECK, "power_ground", ["VDD", "VSS"])
        self.assertIn("VIRTUAL CONNECT REPORT YES", text)
        self.assertIn('VIRTUAL CONNECT NAME "VDD" "VSS"', text)
        self.assertLess(text.index("VIRTUAL CONNECT REPORT"),
                        text.index('VIRTUAL CONNECT NAME'))

    def test_report_anchor(self):
        text = lvsopts.apply_virtual_connect(REPORT_DECK, "all_nets", ["VDD"])
        self.assertIn('VIRTUAL CONNECT NAME "?"', text)
        self.assertEqual(text.count("VIRTUAL CONNECT REPORT"), 1)

    def test_lvs_report_fallback(self):
        text = lvsopts.apply_virtual_connect(DECK, "power_ground", ["VDD"])
        self.assertIn("VIRTUAL CONNECT REPORT YES", text)
        self.assertIn('VIRTUAL CONNECT NAME "VDD"', text)

    def test_off_removes_name(self):
        text = lvsopts.apply_virtual_connect(REPORT_DECK, "off", ["VDD"])
        self.assertNotIn("VIRTUAL CONNECT NAME", text)

    def test_idempotent(self):
        once = lvsopts.apply_virtual_connect(COLON_DECK, "power_ground", ["VDD", "VSS"])
        twice = lvsopts.apply_virtual_connect(once, "power_ground", ["VDD", "VSS"])
        self.assertEqual(once, twice)

    def test_gf22_env(self):
        self.assertEqual(lvsopts.gf22_env("power_ground", ["VDD", "VSS"]),
                         '"VDD" "VSS"')
        self.assertEqual(lvsopts.gf22_env("all_nets", ["VDD"]), '"?"')
        self.assertIsNone(lvsopts.gf22_env("off", ["VDD"]))


class Resolve(unittest.TestCase):
    def test_default_is_power_ground(self):
        lvs = lvsopts.resolve({"power_nets": "VDD VSS"}, {})
        self.assertEqual(lvs, {"virtual_connect": "power_ground",
                               "names": ["VDD", "VSS"]})

    def test_spec_overrides(self):
        lvs = lvsopts.resolve({"power_nets": "AVDD AVSS",
                               "lvs": {"virtual_connect": "all_nets"}}, {})
        self.assertEqual(lvs["virtual_connect"], "all_nets")
        self.assertEqual(lvs["names"], ["AVDD", "AVSS"])

    def test_fallback_names(self):
        lvs = lvsopts.resolve({}, {"lvs_defaults": {"power_nets": ["VDD", "VSS"]}})
        self.assertEqual(lvs["names"], ["VDD", "VSS"])


class Persist(unittest.TestCase):
    def setUp(self):
        self.home = Path(tempfile.mkdtemp(prefix="pex88-lvs-", dir=Path(__file__).parent))
        self.env = mock.patch.dict(os.environ, {"PEX88_HOME": str(self.home)})
        self.env.start()

    def tearDown(self):
        self.env.stop()
        shutil.rmtree(self.home, ignore_errors=True)

    def test_save_and_read(self):
        self.assertEqual(config.lvs_settings({}, "t28")["virtual_connect"], "power_ground")
        self.assertTrue(config.save_lvs_settings("t28", {"virtual_connect": "off"}))
        cfg = {"lvs_last": {"t28": {"virtual_connect": "off"}}}
        self.assertEqual(config.lvs_settings(cfg, "t28")["virtual_connect"], "off")
        self.assertEqual(config.lvs_settings(cfg, "t12")["virtual_connect"], "power_ground")

    def test_reject_bad_mode(self):
        self.assertFalse(config.save_lvs_settings("t28", {"virtual_connect": "sometimes"}))


if __name__ == "__main__":
    unittest.main()
