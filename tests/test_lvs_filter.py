"""LVS FILTER helpers (GF22 decap cells such as egncap)."""

import unittest

from pex88.config import clean_lvs_filter, lvs_settings


class CleanFilter(unittest.TestCase):
    def test_keeps_valid_entries(self):
        self.assertEqual(clean_lvs_filter(["egncap OPEN"]), ["egncap OPEN"])

    def test_splits_a_comma_string(self):
        self.assertEqual(clean_lvs_filter("egncap OPEN, foo_bar OPEN"),
                         ["egncap OPEN", "foo_bar OPEN"])

    def test_drops_bad_entries_and_duplicates(self):
        self.assertEqual(clean_lvs_filter(["egncap OPEN", "egncap OPEN",
                                           "egncap SHORT", "", 3]),
                         ["egncap OPEN"])

    def test_survives_missing_value(self):
        self.assertEqual(clean_lvs_filter(None), [])


class Settings(unittest.TestCase):
    def test_lvs_settings_returns_the_stored_filter(self):
        cfg = {"lvs_last": {"gf22": {"virtual_connect": "power_ground",
                                     "lvs_filter": ["egncap OPEN"]}}}
        self.assertEqual(lvs_settings(cfg, "gf22"),
                         {"virtual_connect": "power_ground",
                          "lvs_filter": ["egncap OPEN"]})

    def test_lvs_settings_drops_a_legacy_bad_filter(self):
        cfg = {"lvs_last": {"gf22": {"virtual_connect": "off",
                                     "lvs_filter": ["egncap"]}}}
        self.assertEqual(lvs_settings(cfg, "gf22"),
                         {"virtual_connect": "off", "lvs_filter": []})
