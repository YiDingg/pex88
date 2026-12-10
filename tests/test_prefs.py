"""Checks for the remembered form preferences."""

import json
import os
import shutil
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from pex88 import config


class Prefs(unittest.TestCase):
    def setUp(self):
        self.home = Path(tempfile.mkdtemp(prefix="pex88-prefs-", dir=Path(__file__).parent))
        self.env = mock.patch.dict(os.environ, {"PEX88_HOME": str(self.home)})
        self.env.start()

    def tearDown(self):
        self.env.stop()
        shutil.rmtree(self.home, ignore_errors=True)

    def read(self):
        return json.loads((self.home / "config.json").read_text(encoding="utf-8"))

    def test_defaults(self):
        self.assertEqual(config.form_settings({}, "t28"), {})
        self.assertEqual(config.form_settings({}, "t28").get("format"), None)

    def test_auto_plan_is_remembered_per_technology(self):
        config.save_form_prefs("t28", {"auto_plan": False})
        config.save_form_prefs("t12", {"auto_plan": True})
        data = self.read()
        self.assertIs(data["form_last"]["t28"]["auto_plan"], False)
        self.assertIs(data["form_last"]["t12"]["auto_plan"], True)
        cfg = {"form_last": data["form_last"]}
        self.assertIs(config.form_settings(cfg, "t28")["auto_plan"], False)
        self.assertIs(config.form_settings(cfg, "t12")["auto_plan"], True)

    def test_save_and_read(self):
        config.save_form_prefs("t28", {"format": "calibreview", "level": "gate",
                                       "threads": "24", "temp": "85",
                                       "cell": "Logic_std_x1",
                                       "lib": "MyLib_stdcells",
                                       "cdslib": "/work/user1/cds.lib"}, True)
        data = self.read()
        self.assertEqual(data["last_technology"], "t28")
        self.assertEqual(data["form_last"]["t28"],
                         {"format": "calibreview", "level": "gate", "threads": 24,
                          "temp": 85,
                          "cell": "Logic_std_x1", "lib": "MyLib_stdcells",
                          "cdslib": "/work/user1/cds.lib"})
        cfg = {"form_last": data["form_last"]}
        self.assertEqual(config.form_settings(cfg, "t28")["threads"], 24)
        self.assertEqual(config.form_settings(cfg, "t28")["temp"], 85)
        self.assertEqual(config.form_settings(cfg, "t28")["cell"], "Logic_std_x1")
        self.assertEqual(config.form_settings(cfg, "t28")["lib"], "MyLib_stdcells")
        self.assertEqual(config.form_settings(cfg, "t28")["cdslib"],
                         "/work/user1/cds.lib")

    def test_keeps_other_keys(self):
        (self.home / "config.json").write_text(
            json.dumps({"web_port": 8901, "lvs_last": {"t28": {"virtual_connect": "off"}}}),
            encoding="utf-8")
        config.save_form_prefs("t12", {"format": "dspf"}, False)
        data = self.read()
        self.assertEqual(data["web_port"], 8901)
        self.assertEqual(data["lvs_last"]["t28"]["virtual_connect"], "off")
        self.assertNotIn("last_technology", data)

    def test_bad_threads_ignored(self):
        config.save_form_prefs("t28", {"threads": "many"})
        self.assertNotIn("threads", self.read()["form_last"]["t28"])
        config.save_form_prefs("t28", {"threads": True})
        self.assertNotIn("threads", self.read()["form_last"]["t28"])
        config.save_form_prefs("t28", {"threads": 1.5})
        self.assertNotIn("threads", self.read()["form_last"]["t28"])

    def test_bad_temp_ignored(self):
        config.save_form_prefs("t28", {"temp": "hot"})
        self.assertNotIn("temp", self.read()["form_last"]["t28"])
        config.save_form_prefs("t28", {"temp": 300})
        self.assertNotIn("temp", self.read()["form_last"]["t28"])

    def test_all_technologies_expose_temperature(self):
        from pex88.technologies import TECHNOLOGIES
        self.assertTrue(all(item["show_temperature"] for item in TECHNOLOGIES))


class CliIsolation(unittest.TestCase):
    """CLI submissions must never write the web form memory."""

    def setUp(self):
        self.home = Path(tempfile.mkdtemp(prefix="pex88-cli-prefs-", dir=Path(__file__).parent))
        self.env = mock.patch.dict(os.environ, {"PEX88_HOME": str(self.home)})
        self.env.start()
        # These tests cover CLI argument and preference behavior, not site ACLs.
        # Keep the production fail-closed policy intact and isolate authorization.
        self.access = mock.patch("pex88.profile.require_allowed")
        self.access.start()

    def tearDown(self):
        self.access.stop()
        self.env.stop()
        shutil.rmtree(self.home, ignore_errors=True)

    def args(self, **overrides):
        from types import SimpleNamespace
        base = dict(technology="t28", format="dspf", level="transistor",
                    corner=None, lib="MyLib", view="layout", cdl_view="schematic",
                    cdslib="/tmp/x/cds.lib", out_root=None, task_dir=None,
                    power_nets="VDD VSS", lvs_filter=[], lvs_virtual_connect=None,
                    temp=None, threads=None, wait=False, json=False, gds=None,
                    cdl=None, cell="inv")
        base.update(overrides)
        return SimpleNamespace(**base)

    def run_cli(self, **overrides):
        from pex88 import cli
        cfg = config.load_config()
        job = {"id": "j1", "status": "queued", "cell": "inv", "spec": {}}
        with mock.patch.object(cli, "preflight") as pf, \
                mock.patch.object(cli, "_submit_to_service", return_value=job), \
                mock.patch.object(cli, "_print"):
            pf.check.return_value = []
            self.assertEqual(cli.cmd_run(self.args(**overrides), cfg), 0)

    def test_run_rejects_non_integer_cli_values_before_submission(self):
        from pex88 import cli
        cfg = config.load_config()
        for key, value in (("threads", True), ("threads", 1.5),
                           ("temp", False), ("temp", 0.5)):
            with self.subTest(key=key, value=value):
                with mock.patch.object(cli, "_submit_to_service") as submit:
                    with self.assertRaises(SystemExit):
                        cli.cmd_run(self.args(**{key: value}), cfg)
                    submit.assert_not_called()

    def test_run_leaves_form_memory_untouched(self):
        self.run_cli()
        self.assertFalse((self.home / "config.json").exists())

    def test_lvs_option_writes_only_lvs_memory(self):
        self.run_cli(lvs_virtual_connect="off")
        data = json.loads((self.home / "config.json").read_text(encoding="utf-8"))
        self.assertNotIn("form_last", data)
        self.assertNotIn("last_technology", data)
        self.assertEqual(data["lvs_last"]["t28"]["virtual_connect"], "off")


if __name__ == "__main__":
    unittest.main()
