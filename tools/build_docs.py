#!/usr/bin/env python3
"""build_docs.py v1.0.0 (2026-12-06)

Render docs/*.md into web/docs/docs.json for the in-page documentation.

Run this after editing any file under docs/.  The runtime only reads the
generated JSON, so the Web service needs no Markdown package.
"""

import json
import re
import shutil
import sys
from datetime import datetime, timedelta, timezone
from pathlib import Path

try:
    import markdown
except ImportError:
    sys.exit("markdown package is required: pip install markdown")

ROOT = Path(__file__).resolve().parent.parent
DOCS = ROOT / "docs"
OUT = ROOT / "web" / "docs"
ORDER = [("readme", "README.md"), ("quickstart", "quickstart.md"),
         ("cli", "cli.md"), ("outputs", "outputs.md"), ("batch", "batch.md"),
         ("postsim", "postsim.md"), ("parasitics", "parasitics.md"),
         ("reduction", "reduction.md"), ("technologies", "technologies.md"),
         ("help", "help.md"), ("problem-library", "problem-library.md"),
         ("admin", "admin.md"), ("release-notes", "release-notes.md"),
         ("api", "api.md"), ("glossary", "glossary.md"),
         ("rc-setup", "rc-setup.md"), ("about", "about.md")]
LANGS = [("en", ""), ("zh", "zh")]


def strip_dangerous(html):
    """Remove script/iframe blocks and inline event handlers.

    The source is authored in this repository, but the generated HTML is
    injected into the page, so keep a small allow-list style filter.
    """
    html = re.sub(r"(?is)<script.*?</script>", "", html)
    html = re.sub(r"(?is)<iframe.*?</iframe>", "", html)
    html = re.sub(r"(?i)\son\w+\s*=\s*\"[^\"]*\"", "", html)
    html = re.sub(r"(?i)\son\w+\s*=\s*'[^']*'", "", html)
    return html


def link_images(html):
    """Wrap every <img> in a link so a click opens the full-size picture."""
    def repl(match):
        tag = match.group(0)
        src = re.search(r'src="([^"]+)"', tag)
        if not src:
            return tag
        return ('<a class="docs-fig" href="%s" target="_blank" rel="noopener">'
                "%s</a>" % (src.group(1), tag))
    return re.sub(r"<img\b[^>]*>", repl, html)


def render(path):
    text = path.read_text(encoding="utf-8")
    md = markdown.Markdown(extensions=["tables", "fenced_code", "toc", "sane_lists"])
    html = link_images(md.convert(text))
    title = next((line[2:].strip() for line in text.splitlines()
                  if line.startswith("# ")), path.stem)
    return title, strip_dangerous(html)


def build(*, copy_assets=True):
    docs = []
    for doc_id, name in ORDER:
        titles, bodies = {}, {}
        for lang, sub in LANGS:
            path = DOCS / sub / name
            if not path.is_file():
                continue
            titles[lang], bodies[lang] = render(path)
        if not bodies:
            print("skip missing", name)
            continue
        # Fall back to English if a translation is incomplete.
        for lang, _ in LANGS:
            if lang not in bodies:
                titles[lang] = titles.get("en", name)
                bodies[lang] = bodies.get("en", "")
        docs.append({"id": doc_id, "titles": titles, "html": bodies})
    OUT.mkdir(parents=True, exist_ok=True)
    # Figures referenced from the docs pages are served from /docs/assets/.
    assets = DOCS / "assets"
    assets_out = OUT / "assets"
    if copy_assets and assets_out.exists():
        shutil.rmtree(assets_out)
    if copy_assets and assets.is_dir():
        assets_out.mkdir(parents=True)
        for item in sorted(assets.iterdir()):
            if item.is_file() and item.suffix.lower() in (
                    ".png", ".jpg", ".jpeg", ".svg", ".webp", ".gif"):
                shutil.copy2(item, assets_out / item.name)
        print("copied %d doc assets" % len(list(assets_out.iterdir())))
    now = datetime.now(timezone(timedelta(hours=8))).strftime("%Y-%m-%d %H:%M")
    payload = {"generated": now, "langs": [lang for lang, _ in LANGS], "docs": docs}
    target = OUT / "docs.json"
    with target.open("w", encoding="utf-8", newline=chr(10)) as handle:
        handle.write(json.dumps(payload, ensure_ascii=False, indent=1))
    print("wrote %s (%d docs, %d bytes)" % (target, len(docs), target.stat().st_size))


if __name__ == "__main__":
    build(copy_assets="--json-only" not in sys.argv[1:])
