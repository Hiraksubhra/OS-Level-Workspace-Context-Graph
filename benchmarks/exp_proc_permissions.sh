#!/usr/bin/env bash
# Can an unprivileged user read the working directory of another user's process?
set -euo pipefail
sudo -u nobody sleep 60 &
sleep 1
PID=$(pgrep -u nobody -n sleep)
echo "own process cwd:"
readlink "/proc/$$/cwd"
echo "other user's process cwd:"
readlink "/proc/${PID}/cwd" || echo "denied (expected)"
sudo kill "$PID" || true
wait 2>/dev/null || true
