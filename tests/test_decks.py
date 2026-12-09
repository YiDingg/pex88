"""Deck template rendering and profile-driven backend selection."""

import tempfile
import unittest
from pathlib import Path
from unittest import mock

from pex88 import core, decks, profile
from pex88.backends import calibre
from pex88.util import ToolError


def builtin(tech_id):
    return next(item for item in profile.builtin_technologies()
                if item["id"] == tech_id)


class Render(unittest.TestCase):
    def test_placeholders_are_replaced(self):
        self.assertEqual(decks.render("a ${x} b ${y}", {"x": 1, "y": "T"}),
                         "a 1 b T")

    def test_missing_placeholder_is_an_error(self):
        with self.assertRaises(ToolError) as ctx:
            decks.render("a ${missing}", {})
        self.assertIn("missing", str(ctx.exception))


class Profiles(unittest.TestCase):
    def test_flavor_and_family_are_declared(self):
        self.assertEqual(calibre.backend_flavor(builtin("gf22")), "gf22")
        self.assertEqual(calibre.backend_flavor(builtin("t28")), "tsmc")
        self.assertEqual(calibre.deck_family(builtin("t28")), "t28")
        self.assertEqual(calibre.deck_family(builtin("t12")), "t12")
        self.assertEqual(calibre.deck_family(builtin("gf22")), "gf22")

    def test_gf45_deck_templates_exist(self):
        tech = builtin("gf45")
        self.assertTrue(profile.deck_path(tech, "lvs").is_file())
        self.assertTrue(profile.deck_path(tech, "star").is_file())

    def test_lvs_template_renders(self):
        tech = builtin("gf45")
        cfg = {"subcircuit_cdl": "sub.cdl", "lvs_deck": "lvs.cal"}
        text = core._lvs_deck(cfg, "CELL", "in/CELL.gds", "in/CELL.cdl",
                              "VIRTUAL CONNECT NAME VDD", Path("/tmp/lvs"), tech)
        self.assertIn('LAYOUT PATH "in/CELL.gds"', text)
        self.assertIn('SOURCE PATH "sub.cdl" "in/CELL.cdl"', text)
        self.assertIn("VIRTUAL CONNECT NAME VDD", text)
        self.assertIn('source "lvs.cal"', text)
        self.assertNotIn("${", text)

    def test_star_template_renders(self):
        tech = builtin("gf45")
        with tempfile.TemporaryDirectory() as tmp:
            cfg = {"starrc_template": str(Path(tmp) / "missing.cmd"),
                   "techfiles": tmp}
            text = core._star_cmd(cfg, "CELL", ["VDD", "VSS"], 27, "nominal",
                                  Path("/tmp/query.cmd"), tech)
        self.assertIn("BLOCK: CELL", text)
        self.assertIn("POWER_NETS: VDD VSS", text)
        self.assertIn("CALIBRE_QUERY_FILE: " + str(Path("/tmp/query.cmd")), text)
        self.assertNotIn("${", text)


class TsmcFamilyCommands(unittest.TestCase):
    def _run_family(self, family):
        with tempfile.TemporaryDirectory() as tmp:
            task = Path(tmp)
            (task / "decks").mkdir()
            (task / "decks" / "lvs.deck").write_text("deck\n", encoding="utf-8")
            (task / "decks" / "pex.deck").write_text("deck\n", encoding="utf-8")
            (task / "svdb").mkdir()
            (task / "logs").mkdir()
            (task / "logs" / "run.log").write_text(
                "LVS completed. CORRECT\n", encoding="utf-8")
            calls = []
            with mock.patch.object(calibre.profile, "tool_command",
                                   return_value="calibre"), \
                 mock.patch.object(calibre, "_run",
                                   side_effect=lambda cmd, *a, **k: calls.append(cmd)):
                calibre._run_tsmc(task, {}, lambda **kw: None, family, 4,
                                  "dspf", "transistor")
            return calls

    def test_t28_uses_xrc(self):
        calls = self._run_family("t28")
        self.assertTrue(any("-xrc" in cmd for cmd in calls))
        self.assertFalse(any("-xact" in cmd for cmd in calls))
        self.assertTrue(any("-pdb" in cmd for cmd in calls))

    def test_t12_uses_xact(self):
        calls = self._run_family("t12")
        self.assertTrue(any("-xact" in cmd for cmd in calls))
        self.assertFalse(any("-xrc" in cmd for cmd in calls))
        self.assertFalse(any("-pdb" in cmd for cmd in calls))


if __name__ == "__main__":
    unittest.main()
