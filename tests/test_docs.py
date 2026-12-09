"""Pre-rendered bilingual documentation bundle."""

import json
import tempfile
import unittest
from pathlib import Path

from pex88 import docs

SAMPLE = {
    "generated": "2026-12-06 22:04",
    "langs": ["en", "zh"],
    "docs": [
        {"id": "readme",
         "titles": {"en": "README", "zh": "说明"},
         "html": {"en": "<h1>README</h1>", "zh": "<h1>说明</h1>"}},
        {"id": "help",
         "titles": {"en": "Help", "zh": "帮助"},
         "html": {"en": "<h1>Help</h1>", "zh": "<h1>帮助</h1>"}},
    ],
}

LEGACY = {
    "generated": "2026-12-01 10:00",
    "docs": [
        {"id": "readme", "title": "README", "html": "<h1>README</h1>"},
    ],
}

EMPTY = {"generated": "", "langs": ["en"], "docs": []}


class DocsBundle(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.path = Path(self.tmp.name) / "docs.json"
        self.path.write_text(json.dumps(SAMPLE), encoding="utf-8")

    def tearDown(self):
        self.tmp.cleanup()

    def test_index_omits_html(self):
        idx = docs.index(self.path)
        self.assertEqual(idx["generated"], "2026-12-06 22:04")
        self.assertEqual(idx["langs"], ["en", "zh"])
        self.assertEqual(idx["docs"][0],
                         {"id": "readme",
                          "titles": {"en": "README", "zh": "说明"}})

    def test_get_bilingual(self):
        doc = docs.get("help", self.path)
        self.assertEqual(doc["titles"], {"en": "Help", "zh": "帮助"})
        self.assertEqual(doc["html"]["zh"], "<h1>帮助</h1>")
        self.assertIn("<h1>Help</h1>", doc["html"]["en"])
        self.assertIsNone(docs.get("missing", self.path))

    def test_legacy_single_language_falls_back_to_english(self):
        legacy = Path(self.tmp.name) / "legacy.json"
        legacy.write_text(json.dumps(LEGACY), encoding="utf-8")
        idx = docs.index(legacy)
        self.assertEqual(idx["langs"], ["en"])
        self.assertEqual(idx["docs"][0]["titles"], {"en": "README"})
        doc = docs.get("readme", legacy)
        self.assertEqual(doc["html"], {"en": "<h1>README</h1>"})

    def test_missing_or_broken_file(self):
        missing = Path(self.tmp.name) / "none.json"
        self.assertEqual(docs.index(missing), EMPTY)
        broken = Path(self.tmp.name) / "broken.json"
        broken.write_text("{not json", encoding="utf-8")
        self.assertEqual(docs.load(broken), EMPTY)

    def test_bad_payload_shape(self):
        bad = Path(self.tmp.name) / "bad.json"
        bad.write_text(json.dumps({"docs": "nope"}), encoding="utf-8")
        self.assertEqual(docs.load(bad), EMPTY)


if __name__ == "__main__":
    unittest.main()
