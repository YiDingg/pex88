"""Static checks for the expanded documentation set."""

import re
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
DOCS = ROOT / "docs"

PAGES = {
    "cli", "batch", "outputs", "postsim", "parasitics", "reduction",
    "technologies", "problem-library", "admin", "release-notes", "api",
    "glossary",
}


class DocsPages(unittest.TestCase):
    def test_build_order_registers_new_pages(self):
        text = (ROOT / "tools" / "build_docs.py").read_text(encoding="utf-8")
        for page in PAGES:
            self.assertIn('("%s", "%s.md")' % (page, page), text)

    def test_nav_order_follows_usage_path(self):
        text = (ROOT / "tools" / "build_docs.py").read_text(encoding="utf-8")
        start = text.index("ORDER = [")
        order = text[start:text.index("]", start)]
        positions = [order.index('("%s"' % page) for page in
                     ("readme", "quickstart", "cli", "outputs", "batch")]
        self.assertEqual(positions, sorted(positions))

    def test_relative_links_resolve_in_both_languages(self):
        for folder in (DOCS, DOCS / "zh"):
            for md in folder.glob("*.md"):
                text = md.read_text(encoding="utf-8")
                for target in re.findall(r"\]\(([\w.-]+\.md)(?:#[^)]*)?\)", text):
                    self.assertTrue(
                        (folder / target).is_file(),
                        "broken link %s in %s" % (target, md.name))

    def test_internal_link_navigation_is_intercepted(self):
        app = (ROOT / "web" / "app.js").read_text(encoding="utf-8")
        self.assertIn('match(/^([\\w.-]+)\\.md', app)
        self.assertIn("loadDoc(m[1])", app)


if __name__ == "__main__":
    unittest.main()
