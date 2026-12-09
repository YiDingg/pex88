#!/bin/bash
# ===========================================================================
# pex88 preflight.sh v1.0.0 (2026-12-03)
# Run every offline check before a deploy: Python syntax, JS syntax, shell
# syntax, and the problem-library regression cases. Read-only.
#
# Usage:
#   tools/preflight.sh
# Exit 1 on the first failed check.
# ===========================================================================
set -euo pipefail

TOOL="$(cd "$(dirname "$0")/.." && pwd)"

PY=""
for cand in "${PYTHON:-}" /usr/bin/python3 python3 py python; do
    [ -n "$cand" ] || continue
    if command -v "$cand" >/dev/null 2>&1 && "$cand" -c "print(1)" >/dev/null 2>&1; then
        PY="$cand"
        break
    fi
done
[ -n "$PY" ] || { echo "FAIL no working python" >&2; exit 2; }
# Resolve the real interpreter: py.exe cannot open scripts whose path
# contains non-ASCII directory names on Windows.
PYEXE=$("$PY" -c 'import sys;print(sys.executable)')

echo "== python syntax =="
"$PYEXE" - "$TOOL" <<'PY'
import ast, pathlib, sys
root = pathlib.Path(sys.argv[1])
files = list(root.glob("pex88/*.py")) + [root / "bin" / "pex88.py"]
for path in files:
    ast.parse(path.read_text(encoding="utf-8"), filename=str(path))
print("ok: %d files" % len(files))
PY

if command -v node >/dev/null 2>&1; then
    echo "== javascript syntax =="
    node --check "$TOOL/web/app.js"
    echo "ok: web/app.js"
else
    echo "skip: node not found"
fi

echo "== shell syntax =="
for f in "$TOOL/bin/pex88" "$TOOL/install.sh" "$TOOL/skill/"*.sh "$TOOL/tools/"*.sh; do
    bash -n "$f"
done
echo "ok: $(ls "$TOOL"/tools/*.sh "$TOOL"/skill/*.sh | wc -l) + 2 scripts"

echo "== problem library =="
"$PYEXE" "$TOOL/tools/selftest.py"

echo "preflight OK"
