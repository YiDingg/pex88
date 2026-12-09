#!/bin/bash
# ===========================================================================
# pex88 install-user.sh v1.0.0 (2026-12-02)
# Register one account against the shared PEX88 install. Runs as the user,
# never needs root; writes go to ~/.pex88 and the named workspace.
#
# Usage:
#   bash tools/install-user.sh                  # config, token, port, symlink
#
# What it does (via `pex88 setup`):
#   ~/.pex88/config.json   out_root=/work/<user>/PEX88, web_port
#   ~/.pex88/token         32-byte token, mode 0600
#   ~/.pex88/{logs,run,state}
#   ~/.local/bin/pex88     -> <install>/bin/pex88
# No cdsinit is written: the menu line is added to the site-level cdsinit
# after acceptance, not to any user or workspace file.
# ===========================================================================
set -euo pipefail

TOOL="$(cd "$(dirname "$0")/.." && pwd)"
exec "$TOOL/bin/pex88" setup "$@"
