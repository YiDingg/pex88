#!/bin/bash
# ===========================================================================
# pex88 check.sh v1.0.0 (2026-12-02)
# Per-user health check: config, token, port, service and HTTP responses.
# ===========================================================================
set -u

TOOL="$(cd "$(dirname "$0")/.." && pwd)"
BIN="$TOOL/bin/pex88"
HOME_DIR="${PEX88_HOME:-$HOME/.pex88}"
TOKEN=$(cat "$HOME_DIR/token" 2>/dev/null || true)

"$BIN" status
PORT=$("$BIN" show web_port)
PORT=${PORT:-8765}

echo "--- http ---"
curl -s -o /dev/null -w "GET /            -> %{http_code}\n" \
    "http://127.0.0.1:${PORT}/?token=${TOKEN}"
curl -s -o /dev/null -w "GET /api/config  -> %{http_code}\n" \
    "http://127.0.0.1:${PORT}/api/config?token=${TOKEN}"
