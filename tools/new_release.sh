#!/bin/bash
# ===========================================================================
# pex88 new_release.sh v1.0.0 (2026-12-13)
# One-key release build: copy the current tree to a new version directory,
# bump the version, prepend a CHANGELOG entry, run the full check, and build
# the deployment tarball.
#
# Usage:
#   bash tools/new_release.sh 0.9.10
#   bash tools/new_release.sh 0.9.10 --note "fix: ..."
#   bash tools/new_release.sh 0.9.10 20261213-1200 --note "..."
#   bash tools/new_release.sh 0.9.10 --dry-run
#
# Steps (stop at the first failure):
#   1. copy this tree to ../pex88_v<ver>_<stamp>/ (no caches, no tarballs)
#   2. tools/bump_version.sh <ver> <YYYY.MM.DD>
#   3. prepend the --note block to CHANGELOG.md
#   4. tools/package.sh --force <stamp>   (docs + prepackage_check + tar)
#
# It never deploys or restarts a service; deploy and cutover stay manual:
#   tools/deploy.sh eda-root /opt/pex88
#   python tools/pex88_cutover.py --apply
# ===========================================================================
set -euo pipefail

VER=""
STAMP=""
NOTE=""
DRY=0
while [ $# -gt 0 ]; do
    case "$1" in
        --note) NOTE=${2:-}; shift 2 ;;
        --dry-run) DRY=1; shift ;;
        -h|--help) sed -n '2,30p' "$0"; exit 0 ;;
        *) if [ -z "$VER" ]; then VER=$1; elif [ -z "$STAMP" ]; then STAMP=$1; else
               echo "error: unexpected argument '$1'" >&2; exit 2; fi; shift ;;
    esac
done

if ! printf '%s' "$VER" | grep -Eq '^[0-9]+\.[0-9]+\.[0-9]+$'; then
    echo "usage: $0 <version like 0.9.10> [stamp YYYYMMDD-HHMM] [--note text] [--dry-run]" >&2
    exit 2
fi
[ -n "$STAMP" ] || STAMP=$(date +%Y%m%d-%H%M)

SRC=$(cd "$(dirname "$0")/.." && pwd)
PARENT=$(dirname "$SRC")
DEST="$PARENT/pex88_v${VER}_${STAMP}"
REL_DATE=$(printf '%s' "$STAMP" | sed -n 's/^\([0-9]\{4\}\)\([0-9]\{2\}\)\([0-9]\{2\}\)-.*/\1.\2.\3/p')

if [ -e "$DEST" ]; then
    echo "error: $DEST already exists" >&2
    exit 3
fi
if [ -e "$SRC/.SANITIZED" ]; then
    echo "error: build releases from the internal tree, not the public tree" >&2
    exit 4
fi

echo "source : $SRC"
echo "target : $DEST"
echo "version: $VER ($REL_DATE)"
echo "stamp  : $STAMP"

if [ "$DRY" = 1 ]; then
    echo "dry-run: no files written"
    exit 0
fi

echo "== 1/4 copy tree =="
mkdir -p "$DEST"
tar -C "$SRC" \
    --exclude='__pycache__' --exclude='.pytest_cache' --exclude='*.pyc' \
    --exclude='*.tar.gz' --exclude='*.tgz' -cf - . | tar -C "$DEST" -xf -

echo "== 2/4 bump version =="
PYTHON="${PYTHON:-python3}" bash "$DEST/tools/bump_version.sh" "$VER" "$REL_DATE"

echo "== 3/4 changelog =="
if [ -n "$NOTE" ]; then
    {
        printf '# v%s — %s\n\n' "$VER" "$REL_DATE"
        printf '%s\n\n' "$NOTE"
        cat "$DEST/CHANGELOG.md"
    } > "$DEST/CHANGELOG.md.new"
    mv "$DEST/CHANGELOG.md.new" "$DEST/CHANGELOG.md"
    echo "prepended: $NOTE"
else
    echo "no --note given; CHANGELOG.md left as copied"
fi

echo "== 4/4 package =="
( cd "$DEST" && PYTHON="${PYTHON:-python3}" bash tools/package.sh --force "$STAMP" )

echo
echo "release tree : $DEST"
echo "package      : $PARENT/pex88_v${VER}_${STAMP}.tar.gz"
echo "next         : tools/deploy.sh eda-root /opt/pex88"
echo "               then run tools/pex88_cutover.py --dry-run / --apply"
