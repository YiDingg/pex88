"""Read the pre-rendered documentation bundle written by tools/build_docs.py.

The bundle is bilingual: each document carries ``titles`` and ``html`` maps keyed
by language code (``en``, ``zh``).  Older single-language bundles are normalized
to an English-only map so the Web UI keeps working after an upgrade.
"""

import json
from pathlib import Path

DOCS_FILE = Path(__file__).resolve().parent.parent / "web" / "docs" / "docs.json"


def _titles(doc):
    titles = doc.get("titles")
    if isinstance(titles, dict):
        return titles
    return {"en": doc.get("title", "")}


def _bodies(doc):
    bodies = doc.get("html")
    if isinstance(bodies, dict):
        return bodies
    return {"en": doc.get("html", "")}


def load(path=DOCS_FILE):
    """Return the docs payload, or an empty bundle if it was not built."""
    try:
        data = json.loads(Path(path).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {"generated": "", "langs": ["en"], "docs": []}
    if not isinstance(data, dict) or not isinstance(data.get("docs"), list):
        return {"generated": "", "langs": ["en"], "docs": []}
    return data


def index(path=DOCS_FILE):
    data = load(path)
    return {"generated": data.get("generated", ""),
            "langs": data.get("langs", ["en"]),
            "docs": [{"id": d.get("id", ""), "titles": _titles(d)}
                     for d in data["docs"]]}


def get(doc_id, path=DOCS_FILE):
    for doc in load(path)["docs"]:
        if doc.get("id") == doc_id:
            return {"id": doc.get("id", ""),
                    "titles": _titles(doc),
                    "html": _bodies(doc)}
    return None
