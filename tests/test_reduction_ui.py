"""Static checks for the reduced-RC dialog layout."""

import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
WEB = ROOT / "web"


class ReductionDialogUi(unittest.TestCase):
    def test_plans_dialog_and_netlist_size(self):
        html = (WEB / "index.html").read_text(encoding="utf-8")
        self.assertIn('id="red-plans"', html)
        self.assertIn('id="plans-modal"', html)
        js = (WEB / "reduction.js").read_text(encoding="utf-8")
        self.assertIn('kpi("Netlist size"', js)
        self.assertIn('"/plans"', js)
        self.assertIn('"/plans/delete"', js)
        self.assertIn('data-plan-act="apply"', js)
        self.assertIn('data-plan-act="delete"', js)

    def test_plan_details_dialog_and_columns(self):
        html = (WEB / "index.html").read_text(encoding="utf-8")
        self.assertIn('id="plan-details-modal"', html)
        js = (WEB / "reduction.js").read_text(encoding="utf-8")
        self.assertIn('data-plan-act="details"', js)
        self.assertIn("showPlanDetails", js)
        self.assertIn('"/plans/"', js)
        self.assertIn("<th>Version</th>", js)
        self.assertIn("<th>Plan</th>", js)
        self.assertIn(">Netlist</th>", js)
        self.assertIn("row.reduced_bytes", js)
        self.assertIn("<th>Corner / Temp</th>", js)
        css = (WEB / "reduction.css").read_text(encoding="utf-8")
        self.assertIn("#plan-details-modal", css)
        self.assertIn(".plans-details", css)
        self.assertIn("min(1440px, 96vw)", css)

    def test_kpi_order_and_names(self):
        js = (WEB / "reduction.js").read_text(encoding="utf-8")
        labels = ["Processed Nets", "Skipped nets", "Nodes (source → reduced)",
                  "C elements (source → reduced)", "R elements (source → reduced)",
                  "Algorithm / ground", "C+CC (source → reduced)",
                  "R branches", "CC pairs", "Max R error"]
        positions = [js.index('kpi("%s"' % label) for label in labels]
        self.assertEqual(positions, sorted(positions))
        self.assertNotIn('kpi("Max RC (source → reduced)"', js)
        self.assertNotIn('kpi("Nets reduced"', js)
        self.assertNotIn('kpi("Source C"', js)
        self.assertNotIn('kpi("Source C_total"', js)
        self.assertNotIn('kpi("Reduced C_total"', js)

    def test_header_title_is_white_on_navy(self):
        css = (WEB / "reduction.css").read_text(encoding="utf-8")
        self.assertIn(".red-head h2 { margin: 0; font-size: 22px; "
                      "font-weight: 700; color: #fff; }", css)

    def test_progress_fill_has_css_class(self):
        html = (WEB / "index.html").read_text(encoding="utf-8")
        self.assertIn('class="red-progress-fill" id="red-progress-fill"', html)
        css = (WEB / "reduction.css").read_text(encoding="utf-8")
        self.assertIn(".red-progress-fill", css)

    def test_numeric_headers_align_with_values(self):
        js = (WEB / "reduction.js").read_text(encoding="utf-8")
        for header in ("Terms", "Nodes (src→red)", "R (src→red)", "C (src→red)",
                       "Cg", "CC", "R path (src→red)", "RC (src→red)", "Max R err"):
            self.assertIn('<th class="num">%s</th>' % header, js)
        css = (WEB / "reduction.css").read_text(encoding="utf-8")
        self.assertIn(".red-table th.num { text-align: right;", css)

    def test_button_uses_schematic_wording(self):
        html = (WEB / "index.html").read_text(encoding="utf-8")
        self.assertIn("Generate schematic with RC", html)
        self.assertNotIn("Generate RC view (DSPF)", html)

    def test_algorithm_and_ground_options(self):
        html = (WEB / "index.html").read_text(encoding="utf-8")
        self.assertIn('id="red-algorithm"', html)
        self.assertIn('id="red-ground"', html)
        for value in ("auto", "star", "tree", "kstar", "ticer_sparse"):
            self.assertIn('value="%s"' % value, html)
        for value in ("rc", "rc_sparse", "ideal"):
            self.assertIn('value="%s"' % value, html)
        js = (WEB / "reduction.js").read_text(encoding="utf-8")
        self.assertIn('"algorithm="', js)
        self.assertIn('"ground_mode="', js)

    def test_existing_view_uses_overwrite_dialog(self):
        html = (WEB / "index.html").read_text(encoding="utf-8")
        self.assertIn('id="overwrite-modal"', html)
        self.assertIn('id="overwrite-meta"', html)
        self.assertNotIn('id="red-warn"', html)
        js = (WEB / "reduction.js").read_text(encoding="utf-8")
        self.assertIn("/check-view", js)
        self.assertIn("overwriteModal(info", js)
        self.assertIn("Overwrite schematic with RC", js)
        self.assertIn("Always inspect the target before generating", js)
        self.assertNotIn("!state.overwrite", js)

    def test_precision_preset_is_offered(self):
        html = (WEB / "index.html").read_text(encoding="utf-8")
        self.assertIn('id="red-precision"', html)
        self.assertIn('value="conservative"', html)
        self.assertIn('value="liberal"', html)
        js = (WEB / "reduction.js").read_text(encoding="utf-8")
        self.assertIn('precision: $("red-precision").value || "moderate"', js)

    def test_success_uses_ok_modal(self):
        js = (WEB / "reduction.js").read_text(encoding="utf-8")
        self.assertIn('showOkModal("Schematic with RC created"', js)

    def test_post_view_prefill_labels_every_level(self):
        js = (WEB / "app-jobs.js").read_text(encoding="utf-8")
        self.assertNotIn('tech !== "gf45"', js)
        self.assertIn('let level = spec.level || "transistor";', js)


if __name__ == "__main__":
    unittest.main()
