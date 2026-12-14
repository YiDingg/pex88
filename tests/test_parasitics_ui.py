"""Static checks for the RC topology toolbar and zoom behaviour."""

import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
WEB = ROOT / "web"


class TopologyUi(unittest.TestCase):
    def test_header_title_is_white_on_navy(self):
        css = (WEB / "parasitics.css").read_text(encoding="utf-8")
        self.assertIn(".paras-head h2 { margin: 0; font-size: 22px; "
                      "font-weight: 700; color: #fff; }", css)

    def test_toolbar_has_layout_and_fit(self):
        js = (WEB / "parasitics.js").read_text(encoding="utf-8")
        self.assertIn('data-topo="layout"', js)
        self.assertIn('data-topo="fit"', js)
        self.assertNotIn('data-topo="window"', js)

    def test_open_window_is_in_drawer_header(self):
        js = (WEB / "parasitics.js").read_text(encoding="utf-8")
        self.assertIn('id="paras-drawer-window"', js)
        self.assertIn("Open window", js)
        self.assertIn("/paras-window.html?job=", js)
        self.assertTrue((WEB / "paras-window.html").is_file())

    def test_net_counts_are_shown(self):
        js = (WEB / "parasitics.js").read_text(encoding="utf-8")
        self.assertIn("R / C elements", js)
        self.assertIn('["c_edges", "C count"]', js)

    def test_wheel_zoom_keeps_cursor_anchor(self):
        js = (WEB / "parasitics.js").read_text(encoding="utf-8")
        self.assertIn("p.x - (p.x - tx) * k", js)
        self.assertIn("p.y - (p.y - ty) * k", js)
        self.assertIn("svgPoint", js)

    def test_layout_background_endpoint(self):
        js = (WEB / "parasitics.js").read_text(encoding="utf-8")
        self.assertIn("/layout?", js)
        self.assertIn("paras-layout-bg", js)
        css = (WEB / "parasitics.css").read_text(encoding="utf-8")
        self.assertIn(".paras-topo-tools", css)
        self.assertIn(".paras-layout-bg", css)

    def test_window_geometry_is_remembered(self):
        js = (WEB / "parasitics.js").read_text(encoding="utf-8")
        self.assertIn("PexWindowGeometry.features()", js)
        state = (WEB / "window-state.js").read_text(encoding="utf-8")
        self.assertIn("pex88.parasWindow.v1", state)
        self.assertIn("localStorage", state)
        self.assertIn("screen.availWidth", state)
        popup = (WEB / "paras-window.html").read_text(encoding="utf-8")
        self.assertIn("PexWindowGeometry.track()", popup)

    def test_shared_formatters_are_loaded(self):
        fmt = (WEB / "fmt.js").read_text(encoding="utf-8")
        self.assertIn("PexFmt", fmt)
        for name in ("parasitics.js", "reduction.js"):
            js = (WEB / name).read_text(encoding="utf-8")
            self.assertIn("window.PexFmt.C", js)
        index = (WEB / "index.html").read_text(encoding="utf-8")
        self.assertIn('src="/fmt.js"', index)
        self.assertIn('src="/app-core.js"', index)
        self.assertIn('src="/app-jobs.js"', index)


if __name__ == "__main__":
    unittest.main()


class GroundMetricUi(unittest.TestCase):
    def test_ground_button_and_decimal_bars(self):
        js = (Path(__file__).resolve().parent.parent / "web" / "parasitics.js").read_text(
            encoding="utf-8")
        self.assertIn('ground: { field: "c_ground", label: "Ground C"', js)
        self.assertIn('["c", "coupling", "ground", "r", "rc"]', js)
        self.assertIn("Math.round(1000 * value / max) / 10", js)
        css = (Path(__file__).resolve().parent.parent / "web" / "parasitics.css").read_text(
            encoding="utf-8")
        self.assertIn("clamp(18px, 1.3vw, 24px)", css)
        self.assertIn('fmtPct(t.coupling_ratio)', js)
        self.assertIn('" · ground " + fmtC(t.c_ground)', js)


class TopologyLayoutDefault(unittest.TestCase):
    def test_layout_is_on_by_default(self):
        js = (Path(__file__).resolve().parent.parent / "web" / "parasitics.js").read_text(
            encoding="utf-8")
        self.assertIn("layoutOn: true,", js)


class TopologyPortNames(unittest.TestCase):
    WEB = Path(__file__).resolve().parent.parent / "web"

    def _js(self):
        return (self.WEB / "parasitics.js").read_text(encoding="utf-8")

    def _css(self):
        return (self.WEB / "parasitics.css").read_text(encoding="utf-8")

    def test_toggle_button_and_default_on(self):
        js = self._js()
        self.assertIn('data-topo="names"', js)
        self.assertIn("Port names", js)
        self.assertIn("portNamesOn: true,", js)
        self.assertIn(".paras-topo-labels.off", self._css())

    def test_labels_keep_the_port_suffix(self):
        js = self._js()
        self.assertIn("function portLabel(", js)
        self.assertIn('text.match(/(:[^:/]+)$/)', js)
        self.assertIn("portLabel(n.name, 22)", js)

    def test_path_layer_is_drawn_above_nodes(self):
        js = self._js()
        self.assertGreater(js.index("paras-topo-paths"), js.index("paras-topo-nodes"))
        self.assertIn(".paras-topo-path { stroke: var(--red); stroke-width: 2.5;",
                      self._css())

    def test_hover_highlights_adjacent_resistors(self):
        js = self._js()
        self.assertIn("bindTopoHover", js)
        self.assertIn('data-node="', js)
        self.assertIn(".paras-topo-edge.hl", self._css())

    def test_selected_path_marks_its_nodes(self):
        js = self._js()
        self.assertIn("function pathNodeOrder(", js)
        self.assertIn('class="paras-topo-dots"', js)
        self.assertIn("end ? 6.3 : 4.5", js)
        css = self._css()
        self.assertIn(".paras-topo-dot { fill: var(--red); }", css)
        self.assertIn(".paras-topo-dot.end { fill: none; stroke: var(--red); stroke-width: 2.5; }", css)
