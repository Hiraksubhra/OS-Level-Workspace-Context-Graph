#!/usr/bin/env bash
set -euo pipefail

BASE="/tmp/wcg-bench/small"
rm -rf "$BASE"
mkdir -p "$BASE/repo-1"

git init -b main "$BASE/repo-1" >/dev/null
git -C "$BASE/repo-1" config user.name "WCG Bench"
git -C "$BASE/repo-1" config user.email "bench@example.com"
echo "print('small')" > "$BASE/repo-1/app.py"
git -C "$BASE/repo-1" add app.py
git -C "$BASE/repo-1" commit -m "init" >/dev/null
echo "# wip" >> "$BASE/repo-1/app.py"
