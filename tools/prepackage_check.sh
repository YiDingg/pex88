#!/bin/bash
# Pre-package smoke test for PEX88.  Run before tar/deploy:
#   bash tools/prepackage_check.sh
# Set PYTHON=... to choose the interpreter (default: python3).
set -euo pipefail
cd "$(dirname "$0")/.."
PY="${PYTHON:-python3}"

echo "== version consistency =="
ver_file=$(tr -d '[:space:]' < VERSION)
ver_py=$("$PY" -c "import pex88; print(pex88.__version__)")
ver_menu=$(sed -n 's/.*pex88Version "\([0-9.]*\)".*/\1/p' skill/pex88_menu.il | head -1)
printf 'VERSION=%s python=%s menu=%s\n' "$ver_file" "$ver_py" "$ver_menu"
test "$ver_file" = "$ver_py"
test "$ver_file" = "$ver_menu"

echo "== unit tests =="
ACCESS_TMP=$(mktemp 2>/dev/null || echo "${TMPDIR:-/tmp}/pex88-access.$$")
printf '%s
' '{"default_policy": "allow", "admins": [], "accounts": {}}' > "$ACCESS_TMP"
PEX88_ACCESS_FILE="$ACCESS_TMP" "$PY" -m unittest discover -s tests -q
rm -f "$ACCESS_TMP"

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
