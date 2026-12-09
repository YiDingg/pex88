#!/bin/bash
# Weekly export bundle for the offsite copy.
#
# The Windows host cannot read ~600 files owned by user2, so root packs both
# per-user snapshot trees into one archive that the admin account can read.
set -euo pipefail
EXPORT=/opt/pex88_backup/_export
mkdir -p "$EXPORT"
chown root:user1 "$EXPORT"
chmod 750 "$EXPORT"

LINE="20 3 * * 0 mkdir -p $EXPORT && f=$EXPORT/pex88_backup_\$(date +\\%G-W\\%V).tar.gz && tar czf \"\$f\" -C /opt/pex88_backup user1 user2 && chown root:user1 \"\$f\" && chmod 640 \"\$f\" && find $EXPORT -name 'pex88_backup_*.tar.gz' -mtime +400 -delete"

cur=$(crontab -l 2>/dev/null || true)
if printf '%s\n' "$cur" | grep -q "pex88_backup_"; then
    echo "ROOT_CRON_KEPT"
else
    { [ -n "$cur" ] && printf '%s\n' "$cur"; printf '%s\n' "$LINE"; } | crontab -
    echo "ROOT_CRON_INSTALLED"
fi
echo "--- root crontab ---"
crontab -l | tail -3

# Build one bundle right away so the Windows pull has something to fetch.
STAMP=$(date +%G-W%V)
OUT="$EXPORT/pex88_backup_$STAMP.tar.gz"
tar czf "$OUT" -C /opt/pex88_backup user1 user2
chown root:user1 "$OUT"
chmod 640 "$OUT"
ls -l "$OUT"
