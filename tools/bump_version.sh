#!/bin/bash
# ===========================================================================
# pex88 bump_version.sh v1.0.0 (2026-12-02)
# Set the version in every place pex88 writes it, then verify they all agree.
#
# Usage:
#   tools/bump_version.sh 2.4.1              # release date = today
#   tools/bump_version.sh 2.4.1 2026.12.03
#
# Touched files (relative to the repository root, the parent of tools/):
#   pex88/__init__.py    __version__
#   pex88/web.py         server_version = "PEX88/<ver>"
#   skill/pex88_menu.il  pex88Version and pex88Release
#
# Exit 1 if any file does not contain the expected pattern, so a silent miss
# Version lives in VERSION, __init__.py, web.py and the Virtuoso menu; the
# README no longer carries it (git tags are the release record).
# ===========================================================================
set -euo pipefail

VER=${1:-}
REL=${2:-$(date +%Y.%m.%d)}
if [ -z "$VER" ]; then
  echo "usage: $0 <version like 2.4.1> [release date like 2026.12.03]" >&2
  exit 2
fi
if ! printf '%s' "$VER" | grep -Eq '^[0-9]+\.[0-9]+\.[0-9]+$'; then
  echo "error: version must be three parts, got '$VER'" >&2
  exit 2
fi

ROOT=$(cd "$(dirname "$0")/.." && pwd)
# Pick a working interpreter: Git Bash on Windows ships a "python3" stub that
# exits 49, so test each candidate by actually running it.
PY=""
for cand in "${PYTHON:-}" python3 py python; do
  [ -n "$cand" ] || continue
  if command -v "$cand" >/dev/null 2>&1 && "$cand" -c "print(1)" >/dev/null 2>&1; then
    PY="$cand"; break
  fi
done
if [ -z "$PY" ]; then
  echo "error: no working python (tried \$PYTHON, python3, py, python)" >&2
  exit 2
fi

"$PY" - "$ROOT" "$VER" "$REL" <<'PY'
import re, sys
from pathlib import Path

root, ver, rel = Path(sys.argv[1]), sys.argv[2], sys.argv[3]
jobs = [
    ("pex88/__init__.py", r'__version__ = "[^"]*"', '__version__ = "%s"' % ver),
    ("pex88/web.py", r'server_version = "PEX88/[^"]*" % __version__', 'server_version = "PEX88/%s" % __version__'),
    ("skill/pex88_menu.il", r'\(setq pex88Version "[^"]*"\)', '(setq pex88Version "%s")' % ver),
    ("skill/pex88_menu.il", r'\(setq pex88Release "[^"]*"\)', '(setq pex88Release "%s")' % rel),
    # README.md footer is part of package_manifest.version(), so it must move
    # with every release; a stale line fails prepackage_check.sh.
    ("README.md", r'PEX88 v[0-9]+\.[0-9]+\.[0-9]+ [0-9]{4}\.[0-9]{2}\.[0-9]{2}',
     'PEX88 v%s %s' % (ver, rel)),
]
failed = []
for rel_path, pattern, repl in jobs:
    p = root / rel_path
    if not p.is_file():
        failed.append("%s: missing" % rel_path)
        continue
    text = p.read_text(encoding="utf-8")
    new, n = re.subn(pattern, repl, text, count=1)
    if n != 1:
        failed.append("%s: pattern not found (%s)" % (rel_path, pattern))
        continue
    with open(p, "w", encoding="utf-8", newline="\n") as fh:
        fh.write(new)

# Verify the result rather than trusting the substitutions.
checks = {
    "pex88/__init__.py": '__version__ = "%s"' % ver,
    "pex88/web.py": 'server_version = "PEX88/%s" % __version__',
    "skill/pex88_menu.il": '(setq pex88Version "%s")' % ver,
}
for rel_path, needle in checks.items():
    if needle not in (root / rel_path).read_text(encoding="utf-8"):
        failed.append("%s: verify failed, expected %r" % (rel_path, needle))
if '(setq pex88Release "%s")' % rel not in (root / "skill/pex88_menu.il").read_text(encoding="utf-8"):
    failed.append("skill/pex88_menu.il: release date not set")

if failed:
    print("FAILED")
    for f in failed:
        print("  - " + f)
    sys.exit(1)
print("version %s (%s) written to 4 files" % (ver, rel))
PY

# VERSION is what a running process compares against `current` so the UI can
# show "restart to update"; keep it in step with __init__.py.
printf '%s\n' "$VER" > "$ROOT/VERSION"

echo "next: tools/deploy.sh, then reload skill/pex88_menu.il in Virtuoso"
