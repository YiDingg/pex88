"""Guard the English-only rule for the PEX88 Web UI.

The Docs centre is deliberately bilingual; every other page, label and
message in ``web/`` is English.  Docs language-switch strings are the only
allowed CJK lines outside ``web/docs/``.
"""

import re
import unittest
from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]
UI_FILES = sorted(
    p for p in (ROOT / "web").iterdir()
    if p.suffix in (".js", ".html", ".css")
)
ALLOWED = ("docs-lang", "DOCS_LANG_LABEL", "Switch documentation",
           "切换文档")


class UiLanguage(unittest.TestCase):
    def test_ui_text_is_english(self):
        offenders = []
        for path in UI_FILES:
            if path.name == "docs.html":
                continue
            for number, line in enumerate(path.read_text(encoding="utf-8").splitlines(), 1):
                if not re.search(r"[\u4e00-\u9fff]", line):
                    continue
                if any(token in line for token in ALLOWED):
                    continue
                offenders.append("%s:%d: %s" % (path.name, number, line.strip()))
        self.assertEqual(offenders, [], "CJK outside Docs:\n" + "\n".join(offenders))

    def test_topbar_links_to_github(self):
        html = (ROOT / "web" / "index.html").read_text(encoding="utf-8")
        self.assertIn('class="gh-btn"', html)
        self.assertIn('href="https://github.com/YiDingg/pex88"', html)
        self.assertIn('target="_blank"', html)
        # The GitHub icon is the right-most item in the top bar.
        self.assertLess(html.index('id="server-pill"'), html.index('class="gh-btn"'))
        css = (ROOT / "web" / "style.css").read_text(encoding="utf-8")
        self.assertIn(".gh-btn", css)


if __name__ == "__main__":
    unittest.main()
