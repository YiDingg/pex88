#!/bin/bash
# Run as user2: exercise the Open folder endpoint on the reported job.
TOKEN=$(cat "$HOME/.pex88/token")
curl -s -X POST -H 'Content-Type: application/json' -d '{}' \
  "http://127.0.0.1:8902/api/jobs/20261206-002304-f27503/open-folder?token=$TOKEN"
echo
sleep 3
ps -u "$USER" -o pid,args | grep -E 'nautilus|xdg-open' | grep -v grep | head -5
