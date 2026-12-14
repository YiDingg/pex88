#!/bin/bash
# Pre-package smoke test for PEX88.  Run before tar/deploy:
#   bash tools/prepackage_check.sh
# Set PYTHON=... to choose the interpreter (default: python3).
set -euo pipefail
cd "$(dirname "$0")/.."
PY="${PYTHON:-python3}"

echo "== tree identity =="
if [ -e .SANITIZED ] || grep -q 'return "/work/' pex88/config.py 2>/dev/null; then
    if [ "${PEX88_ALLOW_SANITIZED:-0}" = 1 ]; then
        echo "sanitized public tree (allowed by PEX88_ALLOW_SANITIZED=1)"
    else
        echo "FAIL: sanitized public tree; build packages from the internal tree" >&2
        exit 1
    fi
fi


echo "== version consistency =="
ver_file=$(tr -d '[:space:]' < VERSION)
ver_py=$("$PY" -c "import pex88; print(pex88.__version__)")
ver_menu=$(sed -n 's/.*pex88Version "\([0-9.]*\)".*/\1/p' skill/pex88_menu.il | head -1)
printf 'VERSION=%s python=%s menu=%s\n' "$ver_file" "$ver_py" "$ver_menu"
test "$ver_file" = "$ver_py"
test "$ver_file" = "$ver_menu"

"$PY" -B -c 'from pathlib import Path; from tools.package_manifest import version; version(Path("."))'

echo "== unit tests =="
ACCESS_TMP=$(mktemp 2>/dev/null || echo "${TMPDIR:-/tmp}/pex88-access.$$")
SITE_TMP=$(mktemp -d 2>/dev/null || echo "${TMPDIR:-/tmp}/pex88-site.$$")
mkdir -p "$SITE_TMP"
printf '{"default_policy": "allow", "admins": [], "accounts": {}}\n' > "$ACCESS_TMP"
PEX88_ACCESS_FILE="$ACCESS_TMP" PEX88_SITE="$SITE_TMP" "$PY" -m unittest discover -s tests -q
rm -f "$ACCESS_TMP"
rmdir "$SITE_TMP"

echo "== import and CLI entry points =="
"$PY" -c "import pex88.web, pex88.cli, pex88.details, pex88.reduction.schematic"
"$PY" bin/pex88.py --help >/dev/null
"$PY" bin/pex88.py reduce --help >/dev/null
"$PY" bin/pex88.py rc-view --help >/dev/null
"$PY" bin/pex88.py rc-view-batch --help >/dev/null
"$PY" bin/pex88.py schematic --help >/dev/null
"$PY" bin/pex88.py schematic-batch --help >/dev/null
"$PY" bin/pex88.py reduce --help | grep -q "usage: pex88 reduce"
"$PY" bin/pex88.py rc-view --help | grep -q "usage: pex88 rc-view"

echo "== docs freshness =="
"$PY" - <<'PY'
import sys
from pathlib import Path

root = Path(".")
docs = root / "docs"
built = root / "web" / "docs" / "docs.json"
if docs.is_dir() and built.is_file():
    newest = max((p.stat().st_mtime for p in docs.rglob("*.md")), default=0)
    if newest > built.stat().st_mtime + 1:
        print("FAIL: docs/*.md changed after web/docs/docs.json; run tools/build_docs.py")
        sys.exit(1)
print("docs.json is up to date")
PY

echo "== docs release-notes coverage =="
"$PY" - <<'PY'
import sys
from pathlib import Path

ver = Path("VERSION").read_text(encoding="utf-8").strip()
pages = [Path("docs/release-notes.md"), Path("docs/zh/release-notes.md")]
missing = [str(p) for p in pages if ("| v%s |" % ver) not in p.read_text(encoding="utf-8")]
if missing:
    print("FAIL: VERSION %s has no row in: %s" % (ver, ", ".join(missing)))
    print("      add a release-notes row (English and Chinese) before packaging")
    sys.exit(1)
print("release-notes has a row for v%s in both languages" % ver)
PY

echo "== bump_version.sh embedded python =="
"$PY" - <<'PY'
import sys
text = open("tools/bump_version.sh", encoding="utf-8").read()
nl = chr(10)
mark = "<<'PY'" + nl
start = text.find(mark)
end = text.find(nl + "PY" + nl, start)
if start < 0 or end < 0:
    print("FAIL: embedded PY heredoc not found")
    sys.exit(1)
code = text[start + len(mark):end + 1]
try:
    compile(code, "bump_version.sh:<python>", "exec")
except SyntaxError as exc:
    print("FAIL: embedded python does not compile: %s" % exc)
    sys.exit(1)
print("embedded python compiles")
PY

echo "== line endings =="
# Git Bash grep opens files in text mode and never sees the CR, so use file(1).
find . -type f \( -name '*.py' -o -name '*.sh' -o -name '*.il' \)     -not -path './.git/*' -exec file {} + >/tmp/pex88_crlf.$$ 2>/dev/null
if grep -q 'CRLF' /tmp/pex88_crlf.$$; then
    echo "CRLF found in:"
    grep 'CRLF' /tmp/pex88_crlf.$$ | sed 's/,.*//'
    rm -f /tmp/pex88_crlf.$$
    exit 1
fi
rm -f /tmp/pex88_crlf.$$

echo "PASS: prepackage checks passed"
