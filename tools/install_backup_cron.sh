#!/bin/bash
# Install the daily backup baseline for both PEX88 accounts.
set -euo pipefail
SRC=/tmp/pex88_deploy_0810/pex88_cron.txt
test -f "$SRC"
for acct in user1 user2; do
    cur=$(crontab -u "$acct" -l 2>/dev/null || true)
    if printf '%s\n' "$cur" | grep -q "pex88 backup snapshot"; then
        echo "CRON_KEPT $acct"
    else
        { [ -n "$cur" ] && printf '%s\n' "$cur"; cat "$SRC"; } | crontab -u "$acct" -
        echo "CRON_INSTALLED $acct"
    fi
    echo "--- $acct ---"
    crontab -u "$acct" -l | tail -3
done
