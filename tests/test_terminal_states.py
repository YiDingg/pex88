"""Static guards for terminal-state UI and GF45 query placement."""

import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


class TerminalStates(unittest.TestCase):
    def test_progress_stripes_only_while_live(self):
        text = (ROOT / "web" / "app-jobs.js").read_text(encoding="utf-8")
        self.assertIn('status === "queued" || status === "running"', text)
        self.assertIn('job.status === "queued" || job.status === "running"', text)
        self.assertIn('(live ? Math.max(0, estPct - pct) : 0)', text)

    def test_gf45_query_files_sit_with_starrc_lookup(self):
        text = (ROOT / "pex88" / "core.py").read_text(encoding="utf-8")
        self.assertIn('query_cmd = lvs_dir / "query.cmd"', text)
        self.assertIn("_run([starx, str(star)], task, cfg, update, cwd=out_dir)", text)

    def test_view_name_tracks_options_until_edited(self):
        text = (ROOT / "web" / "reduction.js").read_text(encoding="utf-8")
        self.assertIn("function autoViewName()", text)
        self.assertIn('state.viewDirty = $("red-view").value.trim() !== "";', text)
        self.assertIn("state.viewDirty || !state.viewTail", text)


if __name__ == "__main__":
    unittest.main()
