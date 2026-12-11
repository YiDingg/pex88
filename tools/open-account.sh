#!/bin/bash
# ===========================================================================
# pex88 open-account.sh (root): register one Unix account with PEX88.
#
# Usage:
#   tools/open-account.sh <account> <tech[,tech...]>
#
# Steps, in order:
#   1. site/access.yaml: accounts.<account> = [tech...] (backup first)
#   2. ACL: read on v<version> and site/, read/write on pex88_kb
#   3. install.sh as the account (config, token, ~/.local/bin/pex88)
#   4. out_root: replace a sanitized /work default with /work/<account>
#   5. pex88 restart as the account, verify the technology list, print the URL
#
# PEX88_DEST overrides the shared install root (default /opt/pex88).
# ===========================================================================
set -euo pipefail

DEST=${PEX88_DEST:-/opt/pex88}
ACC=${1:-}
TECHS=${2:-}
[ -n "$ACC" ] && [ -n "$TECHS" ] || { echo "usage: $0 <account> <tech[,tech...]>" >&2; exit 2; }
id "$ACC" >/dev/null 2>&1 || { echo "error: no such account: $ACC" >&2; exit 2; }
[ "$(id -u)" = 0 ] || { echo "error: run as root" >&2; exit 2; }
UHOME=$(getent passwd "$ACC" | cut -d: -f6)
[ -n "$UHOME" ] && [ -d "$UHOME" ] || { echo "error: no home directory for $ACC" >&2; exit 2; }
# Resolve and validate the installed release before touching the access policy.
DEST=$(realpath -e -- "$DEST")
if ! RELEASE=$(realpath -e -- "$DEST/current") ||
   [ "${RELEASE%/*}" != "$DEST" ] ||
   [ ! -f "$RELEASE/VERSION" ] || [ ! -f "$RELEASE/install.sh" ]; then
    echo "error: $DEST/current must resolve to an installed release under $DEST" >&2
    exit 2
fi
VER=$(<"$RELEASE/VERSION")
if ! [[ "$VER" =~ ^[0-9]+\.[0-9]+\.[0-9]+$ ]] ||
   [ "$RELEASE" != "$DEST/v$VER" ]; then
    echo "error: $RELEASE has invalid VERSION ($VER)" >&2
    exit 2
fi
SITE=$DEST/site/access.yaml
[ -f "$SITE" ] || { echo "error: access policy not found: $SITE" >&2; exit 2; }
test -d "$DEST/pex88_kb" || { echo "error: shared problem library not found: $DEST/pex88_kb" >&2; exit 2; }


echo "  release: $RELEASE (VERSION $VER)"
cp -a "$SITE" "$SITE.bak.$(date +%Y%m%d-%H%M%S)"
python3 - "$SITE" "$ACC" "$TECHS" <<'PY'
import re, sys
path, acc, techs = sys.argv[1], sys.argv[2], sys.argv[3]
text = open(path, encoding="utf-8").read()
entry = "  %s: [%s]" % (acc, techs)
lines = text.splitlines()
idx = None
for i, line in enumerate(lines):
    if re.match(r"^\s+%s\s*:" % re.escape(acc), line):
        idx = i
        break
if idx is not None:
    lines[idx] = entry
else:
    start = None
    for i, line in enumerate(lines):
        if line.strip() == "accounts:":
            start = i
            break
    if start is None:
        lines += ["", "accounts:", entry]
    else:
        j = start + 1
        while j < len(lines) and (not lines[j].strip() or lines[j].startswith((" ", "\t"))):
            j += 1
        lines.insert(j, entry)
open(path, "w", encoding="utf-8").write("\n".join(lines) + "\n")
print(entry)
PY

echo "== 2. ACL =="
setfacl -R  -m "u:$ACC:rX" "$RELEASE"
setfacl -R -d -m "u:$ACC:rX" "$RELEASE"
setfacl -m "u:$ACC:rX" "$DEST"
setfacl -m "u:$ACC:x" "$DEST/site"
setfacl -m "u:$ACC:r" "$DEST/site/access.yaml"
setfacl -R -m "u:$ACC:rX" "$DEST/pex88_kb"
setfacl -R -m "u:$ACC:rwX" "$DEST/pex88_kb/inbox"
setfacl -R -d -m "u:$ACC:rwX" "$DEST/pex88_kb/inbox"
if [ -f "$DEST/site/site.yaml" ]; then
    setfacl -m "u:$ACC:r" "$DEST/site/site.yaml"
fi
setfacl -d -m "u:$ACC:rX" "$DEST/site"

echo "== 3. install as $ACC =="
su - "$ACC" -c "bash $DEST/current/install.sh"

echo "== 4. output root =="
python3 - "$UHOME/.pex88/config.json" "$ACC" <<'PY'
import json, os, sys
path, acc = sys.argv[1], sys.argv[2]
with open(path) as fh:
    data = json.load(fh)
want = "/work/%s/PEX88" % acc
current = str(data.get("out_root") or "")
parent = os.path.dirname(current) or "/"
if current.startswith("/work/") or not os.path.isdir(parent):
    data["out_root"] = want
    with open(path, "w") as fh:
        json.dump(data, fh, indent=2, ensure_ascii=False)
        fh.write("\n")
    print("out_root ->", want)
else:
    print("out_root kept:", current)
PY
mkdir -p "/work/$ACC"
chown "$ACC:$ACC" "/work/$ACC"
chmod 755 "/work/$ACC"

echo "== 5. start and verify =="
su - "$ACC" -c "$UHOME/.local/bin/pex88 restart"
PORT=$(python3 -c "import json;print(json.load(open('$UHOME/.pex88/config.json'))['web_port'])")
# Query-string tokens are refused since v0.9.1; pass the token in a header kept
# in a 0600 curl config file so it never shows up in `ps` or the URL.
AUTH=$(mktemp "${TMPDIR:-/tmp}/pex88-auth.XXXXXX")
chmod 600 "$AUTH"
trap 'rm -f "$AUTH"' EXIT
printf 'header = "X-PEX88-Token: %s"\n' "$(cat "$UHOME/.pex88/token")" > "$AUTH"
curl -sI --max-time 5 "http://127.0.0.1:$PORT/" | grep -i "^server" || true
curl -s --max-time 5 -K "$AUTH" "http://127.0.0.1:$PORT/api/config" |
    python3 -c 'import json,sys;d=json.load(sys.stdin);t=[x["id"] for x in d.get("technologies") or []];print("techs:",t);print("out_root:",d.get("out_root"));sys.exit(0 if t else 1)'
curl -s --max-time 5 -o /dev/null -w "bootstrap auth: HTTP %{http_code}\n" -X POST -K "$AUTH" "http://127.0.0.1:$PORT/api/auth"
rm -f "$AUTH"; trap - EXIT
echo "  login: http://127.0.0.1:$PORT/  (the $ACC desktop browser signs in by uid, no token)"
echo "  token file: $UHOME/.pex88/token (0600) for CLI/API from other hosts"
echo "== backup baseline for $ACC =="
PEX88_DEST="$DEST" bash "$RELEASE/tools/install_backup_cron.sh"
runuser -l "$ACC" -c "'$RELEASE/bin/pex88' backup snapshot --all --reason account-setup"
runuser -l "$ACC" -c "'$RELEASE/bin/pex88' backup status"
