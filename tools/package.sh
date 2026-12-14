#!/bin/bash
# One-shot release build: rebuild docs, run checks, tar the source tree, print MD5.
#
#   bash tools/package.sh               # stamp = the stamp in this directory name
#   bash tools/package.sh 20261209-0640  # explicit stamp
#   bash tools/package.sh --force        # allow replacing an existing tarball
#
# The docs step is unconditional: build_docs.py is cheap and it is the step that
# gets forgotten, which is exactly what prepackage_check.sh fails on.
set -euo pipefail
cd "$(dirname "$0")/.."

# Pick an interpreter that actually runs.  Git Bash on Windows ships a
# "python3" stub that exits 49, and the old code failed right after
# "== rebuild docs ==" with no explanation.
PY=""
for cand in "${PYTHON:-}" python3 py python; do
    [ -n "$cand" ] || continue
    if command -v "$cand" >/dev/null 2>&1 && "$cand" -c "print(1)" >/dev/null 2>&1; then
        PY="$cand"; break
    fi
done
if [ -z "$PY" ]; then
    echo "error: no working python (tried \$PYTHON, python3, py, python)." >&2
    echo "       On Windows use: PYTHON=/d/aa_my_apps_main/Anaconda/python bash tools/package.sh" >&2
    exit 2
fi
export PYTHON="$PY"
VER=$(tr -d '[:space:]' < VERSION)
# A sanitized public tree must never become a deployment package: its
# defaults point at placeholders (/work, /opt/pex88) that do not exist on a
# real host.  Build packages from the internal tree only.
if [ -e .SANITIZED ] || grep -q 'return "/work/' pex88/config.py 2>/dev/null; then
    echo "error: this is the sanitized public tree; build from the internal tree" >&2
    exit 4
fi
DIR=$(basename "$PWD")
FORCE=""
STAMP=""
for arg in "$@"; do
    case "$arg" in
        --force) FORCE=1 ;;
        *) STAMP="$arg" ;;
    esac
done
if [ -z "$STAMP" ]; then
    # pex88_v0.6.35_20261209-0550 -> 20261209-0550
    STAMP=$(printf '%s' "$DIR" | sed -n 's/^pex88_v[0-9.]*_\([0-9]\{8\}-[0-9]\{4\}\)$/\1/p')
fi
[ -n "$STAMP" ] || { echo "error: cannot derive stamp; pass YYYYMMDD-HHMM" >&2; exit 2; }

echo "== rebuild docs =="
"$PYTHON" tools/build_docs.py

echo "== checks =="
bash tools/prepackage_check.sh

OUT="$(dirname "$PWD")/pex88_v${VER}_${STAMP}.tar.gz"
if [ -e "$OUT" ] && [ -z "$FORCE" ]; then
    echo "error: $OUT exists; rerun with --force or a new stamp" >&2
    exit 3
fi
"$PYTHON" tools/package_manifest.py "$OUT" ${FORCE:+--force}
SIZE=$(wc -c < "$OUT")
MD5=$(md5sum "$OUT" | cut -d' ' -f1)
echo "== package =="
echo "file  $OUT"
echo "size  $SIZE bytes"
echo "md5   $MD5"
