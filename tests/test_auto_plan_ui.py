"""Static checks for the auto schrc plan switch and its job-card line."""

import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
WEB = ROOT / "web"


class AutoPlanUi(unittest.TestCase):
    def test_form_has_checkbox_and_no_virtual_connect_input(self):
        html = (WEB / "index.html").read_text(encoding="utf-8")
        self.assertIn('id="auto_plan"', html)
        self.assertIn("Generate schrc plan with default setup", html)
        self.assertIn('id="lvs-btn"', html)
        self.assertNotIn('id="lvs-summary"', html)

    def test_checkbox_is_dspf_only_and_saved(self):
        core = (WEB / "app-core.js").read_text(encoding="utf-8")
        self.assertIn("function updateAutoPlanField()", core)
        self.assertIn('$("format").value !== "dspf"', core)
        self.assertIn("auto_plan: $(\"auto_plan\").checked", core)
        self.assertIn("auto_schrc_plan: $(\"auto_plan\").checked", core)
        app = (WEB / "app.js").read_text(encoding="utf-8")
        self.assertIn('$("auto_plan").addEventListener("change"', app)

    def test_job_card_shows_plan_state(self):
        js = (WEB / "app-jobs.js").read_text(encoding="utf-8")
        self.assertIn('"schrc plan: "', js)
        self.assertIn("auto_plan_done", js)
        css = (WEB / "style.css").read_text(encoding="utf-8")
        self.assertIn(".job-autoplan", css)

    def test_cli_exposes_the_flag(self):
        cli = (ROOT / "pex88" / "cli.py").read_text(encoding="utf-8")
        self.assertIn('"--auto-schrc-plan"', cli)
        self.assertIn('"auto_schrc_plan": bool(args.auto_schrc_plan)', cli)


if __name__ == "__main__":
    unittest.main()
