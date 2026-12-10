#!/bin/bash
# Install one managed daily baseline for each explicitly authorized account.
set -euo pipefail
DEST=${PEX88_DEST:-/opt/pex88}
RELEASE=${2:-$DEST/current}

accounts() {
    env -u PEX88_ACCESS_FILE PYTHONDONTWRITEBYTECODE=1 python3 - "$RELEASE" "$DEST" <<'PYTHON'
import re
import sys
from pathlib import Path

release, dest = map(Path, sys.argv[1:])
sys.path.insert(0, str(release.resolve()))
from pex88 import profile

profile.CONFIG_DIR = release / "config"
profile.SITE_DIR = dest / "site"
policy = profile.load_access()
names = set(policy["admins"]) | {key for key, techs in policy["accounts"].items() if techs}
for name in sorted(names):
    if not re.fullmatch(r"[A-Za-z_][A-Za-z0-9_.-]*", name):
        raise SystemExit("invalid named account in access policy")
    print(name)
PYTHON
}

roster=$(accounts)
if [ "${1:-}" = --accounts ]; then
    printf '%s\n' "$roster"
    exit 0
fi
[ "$(id -u)" = 0 ] || { echo "error: run as root" >&2; exit 2; }
[[ "$DEST" =~ ^/[A-Za-z0-9_./-]+$ ]] || { echo "error: unsupported install root" >&2; exit 2; }
LINE="10 3 * * * $DEST/current/bin/pex88 backup snapshot --all --reason daily && $DEST/current/bin/pex88 backup status && $DEST/current/bin/pex88 backup prune --days 360 # PEX88_DAILY_BACKUP"
while IFS= read -r acct; do
    [ -n "$acct" ] || continue
    if ! id "$acct" >/dev/null 2>&1; then
        echo "skip absent Unix account: $acct" >&2
        continue
    fi
    cur=$(crontab -u "$acct" -l 2>/dev/null || true)
    { printf '%s\n' "$cur" | awk '!/PEX88_DAILY_BACKUP|pex88 backup snapshot/'; printf '%s\n' "$LINE"; } | crontab -u "$acct" -
    printf 'daily backup scheduled for %s\n' "$acct"
done <<< "$roster"
