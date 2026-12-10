#!/bin/bash
# ===========================================================================
# pex88 deploy.sh v2.0.0 (2026-12-02)
# Shared, read-only install for every account on the host.
#
# Layout produced on the server:
#   /opt/pex88/v<ver>/      code, root:root, not writable by users
#   /opt/pex88/current  ->  v<ver>
#   /opt/pex88/pex88_kb/    shared problem library (inbox is sticky)
#
# Deploy never restarts a user's web service: each account runs
# `pex88 restart` when convenient, and the UI shows "restart to update"
# while the running process is older than `current`.
#
# Usage:
#   tools/deploy.sh                      # eda-root, /opt/pex88
#   tools/deploy.sh eda-root /opt/pex88
#   FORCE=1 tools/deploy.sh              # replace an existing version dir
# ===========================================================================
set -euo pipefail

SRC=$(cd "$(dirname "$0")/.." && pwd)
NAME=$(basename "$SRC")
VER=$(sed -n 's/^__version__ = "\(.*\)"/\1/p' "$SRC/pex88/__init__.py" | head -1)
if [ -z "$VER" ]; then
    echo "error: cannot read __version__ from $SRC/pex88/__init__.py" >&2
    exit 2
fi

REMOTE=${1:-eda-root}
DEST=${2:-/opt/pex88}
STAMP=$(date +%Y%m%d-%H%M)
TAR="/tmp/${NAME}-${STAMP}.tgz"
# Never leave the release tarball behind, locally or on the host.
trap 'rm -f "$TAR"' EXIT

echo "source : $SRC"
echo "version: $VER"
echo "remote : $REMOTE:$DEST/v$VER"

tar czf "$TAR" -C "$(dirname "$SRC")" "$NAME"
# scp carries the file over the SSH channel, so it does not depend on ssh's
# stdin (which the askpass flow can consume). MSYS2_ARG_CONV_EXCL keeps Git
# Bash from rewriting the remote ":/tmp/" into a Windows path.
MSYS2_ARG_CONV_EXCL='*' scp -q "$TAR" "$REMOTE:/tmp/"

ssh "$REMOTE" "NAME='$NAME' VER='$VER' DEST='$DEST' TAR='/tmp/$(basename "$TAR")' FORCE='${FORCE:-0}' bash -s" <<'EOF'
set -e
if [ -d "$DEST/v$VER" ] && [ "${FORCE:-0}" != "1" ]; then
    echo "ABORT: $DEST/v$VER already exists. Bump the version or rerun with FORCE=1." >&2
    exit 3
fi
mkdir -p "$DEST"
# Site-wide paths live here, not in the code: one file per host.  It is also
# the only place that carries absolute lab paths, so the package stays portable.
if [ ! -f "$DEST/site/site.yaml" ]; then
    mkdir -p "$DEST/site"
    cat > "$DEST/site/site.yaml" <<SITE
# Paths used when a user config does not set them.
work_root: ${PEX88_WORK_ROOT:-/work/%s/PEX88}
kb_dir: $DEST/pex88_kb
backup_root: ${PEX88_BACKUP_ROOT:-/opt/pex88_backup}
SITE
    chown root:root "$DEST/site" "$DEST/site/site.yaml"
    chmod 755 "$DEST/site"
    chmod 644 "$DEST/site/site.yaml"
    echo "site/site.yaml written"
fi
STAGE=$(mktemp -d /tmp/pex88-stage-XXXXXX)
tar xzf "$TAR" -C "$STAGE"
rm -rf "$DEST/v$VER"
mv "$STAGE/$NAME" "$DEST/v$VER"
rmdir "$STAGE" 2>/dev/null || true

chown -R root:root "$DEST/v$VER"
chmod -R u=rwX,g=rX,o= "$DEST/v$VER"
chmod +x "$DEST/v$VER/bin/pex88" "$DEST/v$VER/bin/pex88.py" \
         "$DEST/v$VER/install.sh" "$DEST/v$VER/tools/"*.sh \
         "$DEST/v$VER/skill/"*.sh
printf '%s\n' "$VER" > "$DEST/v$VER/VERSION"

# Shared problem library. inbox is the only writable part.
mkdir -p "$DEST/pex88_kb/inbox" "$DEST/pex88_kb/pending" "$DEST/pex88_kb/archive"
# Seed or upgrade the shared KB only when the bundled version is newer, so a
# curated shared file is never rolled back by an older tool release.
if [ -f "$DEST/v$VER/kb/causes.json" ]; then
    NEWV=$(python3 -c 'import json,sys;print(json.load(open(sys.argv[1])).get("version","0.0.0"))'         "$DEST/v$VER/kb/causes.json" 2>/dev/null || echo 0.0.0)
    OLDV=0.0.0
    if [ -f "$DEST/pex88_kb/causes.json" ]; then
        OLDV=$(python3 -c 'import json,sys;print(json.load(open(sys.argv[1])).get("version","0.0.0"))'             "$DEST/pex88_kb/causes.json" 2>/dev/null || echo 0.0.0)
    fi
    NEWER=$(python3 -c 'import sys;f=lambda s:[int(x) for x in str(s).split(".")];print(1 if f(sys.argv[2])>f(sys.argv[1]) else 0)'         "$OLDV" "$NEWV")
    if [ "$NEWER" = "1" ]; then
        if [ -f "$DEST/pex88_kb/causes.json" ]; then
            cp -a "$DEST/pex88_kb/causes.json"                 "$DEST/pex88_kb/causes.json.bak.$(date +%Y%m%d-%H%M%S)"
        fi
        install -m 644 "$DEST/v$VER/kb/causes.json" "$DEST/pex88_kb/causes.json"
        echo "kb upgraded: v$OLDV -> v$NEWV"
    fi
fi
chown root:root "$DEST/pex88_kb" "$DEST/pex88_kb/inbox"       "$DEST/pex88_kb/pending" "$DEST/pex88_kb/archive"
[ -f "$DEST/pex88_kb/causes.json" ] && chown root:root "$DEST/pex88_kb/causes.json"
chmod 750 "$DEST/pex88_kb" "$DEST/pex88_kb/pending" "$DEST/pex88_kb/archive"
chmod 1770 "$DEST/pex88_kb/inbox"
# Summaries belong to the account that wrote them. Root-owned ones are
# leftovers from the old recursive chown; remove them, never touch user files.
find "$DEST/pex88_kb/inbox" -maxdepth 1 -type f -user root -name '*.json' -print -delete

# Apply current named-account grants after chmod (which can reset ACL masks).
RELEASE="$DEST/v$VER"
ROSTER=$(PEX88_DEST="$DEST" bash "$RELEASE/tools/install_backup_cron.sh" --accounts "$RELEASE")
while IFS= read -r acct; do
    [ -n "$acct" ] || continue
    if ! id "$acct" >/dev/null 2>&1; then
        echo "skip absent Unix account: $acct" >&2
        continue
    fi
    setfacl -m "u:$acct:rX" "$DEST"
    setfacl -m "u:$acct:rX" "$DEST/site"
    setfacl -R -m "u:$acct:rX" "$DEST/site" "$RELEASE"
    setfacl -R -d -m "u:$acct:rX" "$DEST/site" "$RELEASE"
    setfacl -R -m "u:$acct:rX" "$DEST/pex88_kb"
    setfacl -R -m "u:$acct:rwX" "$DEST/pex88_kb/inbox"
    setfacl -R -d -m "u:$acct:rwX" "$DEST/pex88_kb/inbox"
    runuser -u "$acct" -- test -r "$RELEASE/VERSION"
    runuser -u "$acct" -- test -x "$RELEASE/bin/pex88"
    runuser -u "$acct" -- test -w "$DEST/pex88_kb/inbox"
    if [ -f "$DEST/site/access.yaml" ]; then
        runuser -u "$acct" -- test -r "$DEST/site/access.yaml"
    fi
done <<< "$ROSTER"

ln -sfn "v$VER" "$DEST/current"
PEX88_DEST="$DEST" bash "$RELEASE/tools/install_backup_cron.sh"
restorecon -Rv "$DEST" >/dev/null 2>&1 || true

echo "installed: $DEST/v$VER"
ls -l "$DEST/current"
"$DEST/current/bin/pex88" --version

# Report running per-user services whose process predates this version.
echo
echo "== running web services =="
found=0
for cfg in /home/*/.pex88/config.json; do
    [ -f "$cfg" ] || continue
    user=$(basename "$(dirname "$(dirname "$cfg")")")
    port=$(grep -o '"web_port"[[:space:]]*:[[:space:]]*[0-9]*' "$cfg" | grep -o '[0-9]*$')
    [ -n "$port" ] || continue
    hdr=$(curl -s -o /dev/null -D - --max-time 2 "http://127.0.0.1:$port/" 2>/dev/null | awk 'tolower($1)=="server:"{print $2}' | tr -d '\r')
    case "$hdr" in
        "PEX88/$VER") echo "  $user:$port OK ($hdr)" ;;
        "")           echo "  $user:$port not running / no reply" ;;
        *)            echo "  $user:$port STALE ($hdr) -> pex88 restart" ;;
    esac
    found=1
done
[ "$found" = 1 ] || echo "  no per-user config found"
rm -f "$TAR"
EOF

echo
echo "next:"
echo "  - each user: $DEST/current/install.sh"
echo "  - each user: pex88 restart"
echo "  - health:    $DEST/current/tools/check.sh"
