#!/bin/bash
# ===========================================================================
# PEX88 Virtuoso menu launcher (shared install)
# Usage: pex88_launch.sh <lib> <cell> <view> <cdslib> [out_root] [tech]
# Opens the prefilled web page; extraction starts only after the user clicks
# "Extract GDS / CDL" in the page. Port, output root and token come from the
# user's ~/.pex88/config.json, so one shared install serves every account.
# ===========================================================================
set -u

TOOL="$(cd "$(dirname "$0")/.." && pwd)"
BIN="$TOOL/bin/pex88"
HOME_DIR="${PEX88_HOME:-$HOME/.pex88}"
STATE="$HOME_DIR/run"
LOGDIR="$HOME_DIR/logs"
mkdir -p "$STATE" "$LOGDIR"
LOG="$LOGDIR/launch.log"
URLFILE="$STATE/url.txt"
CIWFILE="$STATE/ciw.txt"

ciw_start() { printf 'STATE=%s\n' "$1" > "$CIWFILE"; }
ciw_add()   { printf '%s\n' "$*" >> "$CIWFILE"; }

ciw_fail() {
    local msg="$1"
    ciw_start FAILED
    ciw_add "PEX88 | FAILED"
    ciw_add "  cell     : $CELL"
    ciw_add "  message  : $msg"
    ciw_add "  log      : $LOG"
}

LIB="${1:-}"
CELL="${2:-}"
VIEW="${3:-layout}"
CDSLIB="${4:-}"
OUTROOT="${5:-}"
TECH="${6:-auto}"

# Virtuoso sh() inherits Cadence's bundled Python environment. Two things break
# the system interpreter: PYTHONHOME/PYTHONPATH, and Cadence's libpython3.9 in
# LD_LIBRARY_PATH. Clear the former and drop only the Cadence Python lib path
# from the latter, so strmout/si keep their other Cadence libraries.
unset PYTHONHOME PYTHONPATH
if [ -n "${LD_LIBRARY_PATH:-}" ]; then
    LD_LIBRARY_PATH=$(printf '%s' "$LD_LIBRARY_PATH" | tr ':' '\n' \
        | grep -vE '/tools\.lnx86/python/64bit/lib/?$' | paste -sd: -)
    export LD_LIBRARY_PATH
fi

PY=/usr/bin/python3
if [ ! -x "$PY" ]; then
    PY="$(command -v python3)"
fi

# Per-user values. A missing config/token is repaired by `pex88 url`, which
# creates the token file before printing.
PORT=$("$BIN" show web_port 2>/dev/null)
[ -z "$PORT" ] && PORT=8765
CONF_OUT=$("$BIN" show out_root 2>/dev/null)
[ -n "$OUTROOT" ] || OUTROOT="$CONF_OUT"
TOKEN=$(cat "$HOME_DIR/token" 2>/dev/null || true)
if [ -z "$TOKEN" ]; then
    "$BIN" url >/dev/null 2>&1 || true
    TOKEN=$(cat "$HOME_DIR/token" 2>/dev/null || true)
fi

echo "RUNNING" > "$URLFILE"

echo "===== $(date '+%F %T') =====" >> "$LOG"
echo "user=$USER lib=$LIB cell=$CELL view=$VIEW cdslib=$CDSLIB outroot=$OUTROOT tech=$TECH port=$PORT" >> "$LOG"
echo "python=$PY" >> "$LOG"

ciw_start RUNNING
ciw_add "PEX88 | RUNNING"
ciw_add "  cell     : $CELL"
ciw_add "  library  : $LIB"
ciw_add "  technology: $TECH"
ciw_add "  view     : $VIEW"
ciw_add "  cds.lib  : $CDSLIB"
ciw_add "  out root : $OUTROOT"
ciw_add "  log      : $LOG"

if [ -z "$LIB" ] || [ -z "$CELL" ]; then
    echo "Missing library or cell" >> "$LOG"
    echo "FAILED: missing library or cell" > "$URLFILE"
    ciw_fail "missing library or cell"
    exit 2
fi
if [ -z "$CDSLIB" ] || [ ! -f "$CDSLIB" ]; then
    CDSLIB="$(pwd)/cds.lib"
fi
if [ ! -f "$CDSLIB" ]; then
    echo "cds.lib not found: $CDSLIB" >> "$LOG"
    echo "FAILED: cds.lib not found" > "$URLFILE"
    ciw_fail "cds.lib not found: $CDSLIB"
    exit 3
fi

URL=$("$PY" - "$LIB" "$CELL" "$VIEW" "$CDSLIB" "$OUTROOT" "$PORT" "$TOKEN" "$TECH" <<'PY'
import sys, urllib.parse
lib, cell, view, cdslib, outroot, port, token, tech = sys.argv[1:9]
params = {
    "mode": "lib", "lib": lib, "cell": cell, "view": view,
    "cdslib": cdslib, "out_root": outroot,
}
if tech and tech.lower() != "auto":
    params["tech"] = tech.lower()
q = urllib.parse.urlencode(params)
url = "http://127.0.0.1:%s/?%s" % (port, q)
if token:
    url += "&token=" + token
print(url)
PY
)
printf '%s\n' "$URL" > "$URLFILE"
echo "URL=$URL" >> "$LOG"

# Ensure this user's web service is running on this user's port.
if ! curl -s --max-time 1 "http://127.0.0.1:$PORT/api/config?token=$TOKEN" >/dev/null 2>&1; then
    nohup "$BIN" serve --port "$PORT" >> "$LOGDIR/web.log" 2>&1 &
    echo $! > "$STATE/web.pid"
    sleep 1
fi

# Prefer Firefox on the VNC desktop. The URL file is the fallback.
OPENED=0
if [ -n "${DISPLAY:-}" ] && command -v firefox >/dev/null 2>&1; then
    # Some accounts have a root-owned ~/.config, so Firefox cannot create its
    # profile there. Point XDG at a writable directory under ~/.mozilla instead.
    if [ ! -w "${XDG_CONFIG_HOME:-$HOME/.config}" ]; then
        export XDG_CONFIG_HOME="$HOME/.mozilla/xdg"
        export XDG_CACHE_HOME="$HOME/.mozilla/cache"
        mkdir -p "$XDG_CONFIG_HOME" "$XDG_CACHE_HOME"
    fi
    nohup firefox --new-tab "$URL" >/dev/null 2>&1 &
    echo "opener=firefox" >> "$LOG"
    OPENED=1
fi

# Fall back to the desktop default browser.
if [ "$OPENED" -eq 0 ]; then
    for opener in gio xdg-open google-chrome chromium chromium-browser; do
        if command -v "$opener" >/dev/null 2>&1; then
            if [ "$opener" = "gio" ]; then
                gio open "$URL" >/dev/null 2>&1 &
            else
                "$opener" "$URL" >/dev/null 2>&1 &
            fi
            echo "opener=$opener" >> "$LOG"
            OPENED=1
            break
        fi
    done
fi

ciw_start READY
ciw_add "PEX88 | READY"
ciw_add "  cell     : $CELL"
ciw_add "  library  : $LIB"
ciw_add "  technology: $TECH"
ciw_add "  view     : $VIEW"
ciw_add "  cds.lib  : $CDSLIB"
ciw_add "  out root : $OUTROOT"
ciw_add "  log      : $LOG"
ciw_add "  URL      : $URL"
if [ "$OPENED" -eq 1 ]; then
    ciw_add "  note     : click Extract GDS / CDL in the page, then Start extraction"
else
    ciw_add "  note     : browser did not open; use the URL above, then Extract GDS / CDL"
fi

exit 0
