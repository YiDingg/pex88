#!/bin/bash
# Manage a weekly, administrator-readable export for named PEX88 accounts.
set -euo pipefail
[ "$(id -u)" = 0 ] || { echo "error: run as root" >&2; exit 2; }
DEST=${PEX88_DEST:-/opt/pex88}
GROUP=${PEX88_EXPORT_GROUP:-user1}
[[ "$DEST" =~ ^/[A-Za-z0-9_./-]+$ && "$GROUP" =~ ^[A-Za-z_][A-Za-z0-9_.-]*$ ]] || exit 2
RELEASE="$DEST/current"

if [ "${1:-}" != --export ]; then
    LINE="20 3 * * 0 PEX88_DEST=$DEST PEX88_EXPORT_GROUP=$GROUP bash $RELEASE/tools/install_offsite_export.sh --export # PEX88_OFFSITE_EXPORT"
    cur=$(crontab -l 2>/dev/null || true)
    { printf '%s\n' "$cur" | awk '!/PEX88_OFFSITE_EXPORT|pex88_backup_.*tar/'; printf '%s\n' "$LINE"; } | crontab -
    exit 0
fi

ROOT=$(PYTHONDONTWRITEBYTECODE=1 python3 - "$RELEASE" "$DEST" <<'PYTHON'
import sys
from pathlib import Path
release, dest = map(Path, sys.argv[1:])
sys.path.insert(0, str(release.resolve()))
from pex88 import profile
profile.SITE_DIR = dest / "site"
print(profile.site_paths()["backup_root"] or "")
PYTHON
)
[[ "$ROOT" =~ ^/[A-Za-z0-9_./-]+$ && "$ROOT" != / ]] || { echo "error: configure a shared backup_root" >&2; exit 2; }
EXPORT="$ROOT/_export"
[ ! -L "$EXPORT" ] || exit 2
install -d -m 750 -o root -g "$GROUP" "$EXPORT"
ROSTER=$(PEX88_DEST="$DEST" bash "$RELEASE/tools/install_backup_cron.sh" --accounts)
MEMBERS=()
while IFS= read -r acct; do
    [ -n "$acct" ] || continue
    if ! id "$acct" >/dev/null 2>&1; then
        echo "skip absent Unix account: $acct" >&2
        continue
    fi
    report=$(runuser -u "$acct" -- "$RELEASE/bin/pex88" backup status --json)
    printf '%s' "$report" | python3 -c '
import json, sys
from pathlib import Path
report = json.load(sys.stdin)
expected = Path(sys.argv[1]) / sys.argv[2]
if Path(report["store"]).resolve() != expected or not {"config.json", "token"}.issubset(report["health"]["keys"]):
    raise SystemExit("backup coverage/root mismatch for %s" % sys.argv[2])
' "$ROOT" "$acct"
    MEMBERS+=("$acct")
done <<< "$ROSTER"
[ "${#MEMBERS[@]}" -gt 0 ] || { echo "error: no eligible backup members" >&2; exit 2; }
OUT="$EXPORT/pex88_backup_$(date +%G-W%V).tar.gz"
STAGED=$(mktemp "$EXPORT/.pex88_export.XXXXXXXX")
trap 'rm -f -- "$STAGED"' EXIT
umask 077
tar czf "$STAGED" -C "$ROOT" -- "${MEMBERS[@]}"
LIST=$(tar tzf "$STAGED")
for acct in "${MEMBERS[@]}"; do
    printf '%s\n' "$LIST" | grep -Fx "$acct/heartbeat.json" >/dev/null
    printf 'archive member verified: %s\n' "$acct"
done
chown "root:$GROUP" "$STAGED"
chmod 640 "$STAGED"
mv -f -- "$STAGED" "$OUT"
printf '%s\n' "$OUT"
