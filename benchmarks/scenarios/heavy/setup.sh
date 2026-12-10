#!/usr/bin/env bash
set -euo pipefail

DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
BASE="/tmp/wcg-bench/heavy"

docker compose -p wcg-heavy -f "$DIR/docker-compose.yml" down -v >/dev/null 2>&1 || true
rm -rf "$BASE"
mkdir -p "$BASE/repo-1/pkg" "$BASE/repo-2/cmd" "$BASE/repo-3" "$BASE/repo-4"

for i in 1 2 3 4; do
  repo="$BASE/repo-$i"
  git init -b "feat/svc-$i" "$repo" >/dev/null
  git -C "$repo" config user.name "WCG Bench"
  git -C "$repo" config user.email "bench@example.com"
  echo "print('svc $i')" > "$repo/service.py"
  git -C "$repo" add service.py
  git -C "$repo" commit -m "init" >/dev/null
  echo "# change $i" >> "$repo/service.py"
done

docker compose -p wcg-heavy -f "$DIR/docker-compose.yml" up -d >/dev/null
