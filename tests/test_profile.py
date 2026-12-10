import json
import os
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from pex88 import config, profile, technologies
from pex88.util import ToolError


def _cfg(**extra):
    cfg = {"out_root": tempfile.mkdtemp(prefix="pex88-out-"),
           "technologies": {}, "host": "", "vars": {}}
    cfg.update(extra)
    return cfg


class Merge(unittest.TestCase):
    def test_maps_merge_lists_replace_and_none_deletes(self):
        base = {"a": {"x": 1, "y": [1, 2]}, "b": 1}
        overlay = {"a": {"y": [3], "z": 2}, "b": None}
        merged = profile.deep_merge(base, overlay)
        self.assertEqual(merged, {"a": {"x": 1, "y": [3], "z": 2}})


class Catalogue(unittest.TestCase):
    def test_four_technologies_are_loaded(self):
        items = {item["id"]: item for item in profile.builtin_technologies()}
        self.assertEqual(set(items), {"gf45", "t28", "t12", "gf22"})
        self.assertEqual([item["id"] for item in profile.builtin_technologies()],
                         ["gf45", "t28", "t12", "gf22"])

    def test_t28_resolves_site_paths(self):
        with mock.patch.dict(os.environ, {"PEX88_HOST": "pexhost"}):
            tech = technologies.technology(_cfg(), "t28")
        root = "/opt/pdk/TSMC/tsmc28n/1p9m6x1z1u_2v5"
        self.assertEqual(tech["settings"]["deck"],
                         root + "/Calibre/rcx/calibre.rcx")
        self.assertEqual(tech["settings"]["layer_map"],
                         root + "/tsmcN28/tsmcN28.layermap")
        self.assertTrue(tech["_digest"])

    def test_gf45_settings_match_the_old_flat_values(self):
        with mock.patch.dict(os.environ, {"PEX88_HOST": "pexhost"}):
            tech = technologies.technology(_cfg(), "gf45")
        settings = tech["settings"]
        self.assertEqual(settings["pdk_root"], "/opt/pdk/45SPCLO")
        self.assertEqual(settings["techfiles"],
                         "/opt/pdk/45SPCLO/StarRC/Techfiles/"
                         "9LM_5Mx_1Bx_2Ux_LB")
        self.assertTrue(settings["starrc_template"].endswith(
            "45spclo_StarRC_template.cmd"))

    def test_user_override_wins(self):
        cfg = _cfg(technologies={"t28": {"settings": {"deck": "/tmp/my.rcx"}}})
        tech = technologies.technology(cfg, "t28")
        self.assertEqual(tech["settings"]["deck"], "/tmp/my.rcx")

    def test_host_selection_by_env(self):
        cfg = _cfg()
        with mock.patch.dict(os.environ, {"PEX88_HOST": "buildhost"}):
            tech = technologies.technology(cfg, "t28")
        self.assertEqual(tech["_host"]["id"], "buildhost")
        self.assertEqual(tech["_host"]["tools"]["calibre"]["command"],
                         "/App/mentor/aoi_cal_2023.2_35.23/bin/calibre")

    def test_host_tech_overlay(self):
        cfg = _cfg(technologies={"t28": {}})
        with mock.patch.dict(os.environ, {"PEX88_HOST": "buildhost"}):
            tech = technologies.technology(cfg, "t28")
        self.assertEqual(tech["_host"]["enabled_technologies"], ["t28"])


class Interpolation(unittest.TestCase):
    def test_unknown_variable_is_an_error(self):
        with self.assertRaises(ToolError):
            profile.interpolate("${pdk.missing}/x", {"pdk": {}})

    def test_env_variable(self):
        with mock.patch.dict(os.environ, {"PEX88_TEST_ROOT": "/opt/pdk"}):
            self.assertEqual(
                profile.interpolate("${env:PEX88_TEST_ROOT}/x", {}),
                "/opt/pdk/x")


class Migration(unittest.TestCase):
    def test_flat_keys_are_ignored_and_not_rewritten(self):
        home = Path(tempfile.mkdtemp(prefix="pex88-home-"))
        path = home / "config.json"
        path.write_text(json.dumps({
            "out_root": str(home / "work"),
            "pdk_home": "/old/pdk",
            "lvs_deck": "/old/lvs.cal",
            "web_port": 8901,
        }), encoding="utf-8")
        with mock.patch.object(config, "user_home", return_value=home):
            cfg = config.load_config()
        # The file is left exactly as the user wrote it: no rewrite, no backup.
        data = json.loads(path.read_text(encoding="utf-8"))
        self.assertEqual(data["pdk_home"], "/old/pdk")
        self.assertEqual(list(home.glob("config.json.bak.*")), [])
        # The profile is the only source: the old value never reaches callers.
        self.assertNotEqual(cfg.get("pdk_home"), "/old/pdk")
        self.assertEqual(cfg["web_port"], 8901)

    def test_legacy_flat_keys_lists_only_known_keys(self):
        self.assertEqual(
            profile.legacy_flat_keys({"pdk_home": "x", "web_port": 1}),
            ["pdk_home"])
        self.assertEqual(profile.legacy_flat_keys({}), [])

    def test_projection_exposes_flat_keys(self):
        cfg = _cfg()
        with mock.patch.dict(os.environ, {"PEX88_HOST": "pexhost"}):
            profile.apply_gf45_projection(cfg)
        self.assertEqual(cfg["pdk_home"], "/opt/pdk/45SPCLO")
        self.assertTrue(cfg["layer_map"].endswith("45spclo.layermap"))


if __name__ == "__main__":
    unittest.main()


class Environment(unittest.TestCase):
    def test_host_env_and_hook_are_merged(self):
        host = {"id": "unit", "inherit_env": ["HOME"],
                "env": {"PEX88_HOST_VAR": "value"},
                "shell_hook": "/opt/eda/env.sh",
                "tools": {"calibre": {"command": "calibre"}}}
        with mock.patch.object(profile, "select_host",
                               return_value=(host, ["unit.yaml"])), \
                mock.patch.object(profile, "_hook_env",
                                  return_value={"PEX88_HOOK_FLAG": "on"}):
            env = profile.environment(_cfg())
        self.assertEqual(env.get("PEX88_HOST_VAR"), "value")
        self.assertEqual(env.get("PEX88_HOOK_FLAG"), "on")
        self.assertIn("HOME", env)

    def test_tool_command_uses_the_host_path(self):
        host = {"id": "unit", "tools": {
            "calibre": {"command": "/App/calibre/bin/calibre"}}}
        with mock.patch.object(profile, "select_host",
                               return_value=(host, [])):
            command = profile.tool_command(_cfg(), "calibre")
        self.assertEqual(command, "/App/calibre/bin/calibre")


class ConfigCheck(unittest.TestCase):
    def test_host_report_lists_four_technologies(self):
        from pex88 import config_check
        report = config_check.check(_cfg(), host_name="pexhost")
        self.assertTrue(report["ok"], report["errors"])
        self.assertEqual([row["id"] for row in report["technologies"]],
                         ["gf45", "t28", "t12", "gf22"])

    def test_unknown_technology_fails(self):
        from pex88 import config_check
        report = config_check.check(_cfg(), host_name="pexhost",
                                    tech_ids=["nope"])
        self.assertFalse(report["ok"])
        self.assertTrue(any("unknown technology" in item
                            for item in report["errors"]))

    def test_deep_check_reports_missing_required_file(self):
        from pex88 import config_check
        cfg = _cfg(technologies={"t28": {"settings": {
            "deck": str(Path(tempfile.mkdtemp()) / "missing.rcx")}}})
        report = config_check.check(cfg, host_name="pexhost", deep=True,
                                    tech_ids=["t28"])
        self.assertFalse(report["ok"])
        self.assertTrue(any("required file missing" in item
                            for item in report["errors"]))


class Access(unittest.TestCase):
    def setUp(self):
        self.policy = str(profile.CONFIG_DIR / "access.yaml")
        self.env = mock.patch.dict(os.environ, {"PEX88_ACCESS_FILE": self.policy})
        self.env.start()

    def tearDown(self):
        self.env.stop()

    def test_package_policy_per_account(self):
        cfg = _cfg()
        with mock.patch.dict(os.environ, {"PEX88_HOST": "pexhost"}):
            self.assertEqual(
                profile.allowed_technologies(cfg, "user1"),
                ["gf45", "t28", "t12", "gf22"])
            self.assertEqual(
                profile.allowed_technologies(cfg, "user2"), ["t28", "t12"])
            self.assertEqual(profile.allowed_technologies(cfg, "someone"), [])

    def test_host_enabled_list_intersects(self):
        cfg = _cfg()
        with mock.patch.dict(os.environ, {"PEX88_HOST": "buildhost"}):
            self.assertEqual(
                profile.allowed_technologies(cfg, "user2"), ["t28"])

    def test_require_allowed_raises(self):
        cfg = _cfg()
        with mock.patch.dict(os.environ, {"PEX88_HOST": "pexhost"}):
            with self.assertRaises(ToolError):
                profile.require_allowed(cfg, "gf45", "user2")
            profile.require_allowed(cfg, "t28", "user2")

    def test_public_technologies_are_filtered(self):
        cfg = _cfg()
        with mock.patch.dict(os.environ, {"PEX88_HOST": "pexhost"}):
            self.assertEqual(
                [item["id"] for item in technologies.public_technologies(
                    cfg, "user2")], ["t28", "t12"])
            self.assertEqual(technologies.public_technologies(cfg, "nobody"),
                             [])

    def test_missing_primary_policy_fails_closed_even_if_site_policy_exists(self):
        site = Path(tempfile.mkdtemp(prefix="pex88-site-policy-only-"))
        (site / "access.yaml").write_text(
            "default_policy: deny\naccounts: {reader: [t28]}\n", encoding="utf-8")
        empty_config = Path(tempfile.mkdtemp(prefix="pex88-empty-config-"))
        with mock.patch.dict(os.environ, {"PEX88_ACCESS_FILE": "", "PEX88_SITE": ""}):
            with mock.patch.object(profile, "CONFIG_DIR", empty_config):
                with mock.patch.object(profile, "SITE_DIR", site):
                    with self.assertRaisesRegex(ToolError, "access policy unavailable"):
                        profile.load_access()

    def test_non_deny_policy_rejected(self):
        policy = Path(tempfile.mkdtemp(prefix="pex88-policy-open-")) / "access.yaml"
        policy.write_text("default_policy: allow\nadmins: [intruder]\naccounts: {}\n",
                          encoding="utf-8")
        with mock.patch.dict(os.environ, {"PEX88_ACCESS_FILE": str(policy)}):
            with self.assertRaisesRegex(ToolError, "must be deny"):
                profile.load_access()

    def test_malformed_accounts_rejected(self):
        policy = Path(tempfile.mkdtemp(prefix="pex88-policy-malformed-")) / "access.yaml"
        policy.write_text("default_policy: deny\naccounts: [user1, user2]\n",
                          encoding="utf-8")
        with mock.patch.dict(os.environ, {"PEX88_ACCESS_FILE": str(policy)}):
            with self.assertRaisesRegex(ToolError, "accounts must be a mapping"):
                profile.load_access()

    def test_missing_access_override_fails_closed(self):
        missing = str(Path(tempfile.mkdtemp(prefix="pex88-missing-policy-")) / "missing.yaml")
        with mock.patch.dict(os.environ, {"PEX88_ACCESS_FILE": missing}):
            with self.assertRaisesRegex(ToolError, "access policy unavailable"):
                profile.load_access()

    def test_access_cache_refreshes_when_size_changes(self):
        policy = Path(tempfile.mkdtemp(prefix="pex88-policy-cache-")) / "access.json"
        policy.write_text('{"default_policy":"deny","admins":[],"accounts":{}}', encoding="utf-8")
        with mock.patch.dict(os.environ, {"PEX88_ACCESS_FILE": str(policy)}):
            self.assertEqual(profile.load_access()["accounts"], {})
            policy.write_text('{"default_policy":"deny","admins":[],"accounts":{"guest":["t28"]}}', encoding="utf-8")
            self.assertEqual(profile.load_access()["accounts"], {"guest": ["t28"]})

        site = Path(tempfile.mkdtemp(prefix="pex88-site-"))
        (site / "access.yaml").write_text(
            "default_policy: deny\naccounts:\n  user2: [gf22]\n",
            encoding="utf-8")
        with mock.patch.dict(os.environ, {"PEX88_ACCESS_FILE": "", "PEX88_SITE": ""}),                 mock.patch.object(profile, "SITE_DIR", site):
            policy = profile.load_access()
        self.assertEqual(policy["accounts"]["user2"], ["gf22"])
        self.assertEqual(policy["accounts"]["user1"],
                         ["gf45", "t28", "t12", "gf22"])

    def test_buildhost_check_only_t28(self):
        from pex88 import config_check
        report = config_check.check(_cfg(), host_name="buildhost")
        self.assertEqual([row["id"] for row in report["technologies"]], ["t28"])
