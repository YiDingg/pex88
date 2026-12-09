#!/bin/bash
# ===========================================================================
# PEX88 per-user installer (shared install)
# Usage:
#   bash install.sh                  # config, token, port, ~/.local/bin/pex88
# No root needed: writes go to ~/.pex88 and the workspace you name.
# ===========================================================================
set -e

TOOL="$(cd "$(dirname "$0")" && pwd)"
exec bash "$TOOL/tools/install-user.sh" "$@"
