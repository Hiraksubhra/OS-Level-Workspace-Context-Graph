#!/usr/bin/env bash
set -euo pipefail

DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
BASE="/tmp/wcg-bench/typical"

docker compose -p wcg-typical -f "$DIR/docker-compose.yml" down -v >/dev/null 2>&1 || true
rm -rf "$BASE"
mkdir -p "$BASE/repo-api/services" "$BASE/repo-web"

for repo in "$BASE/repo-api" "$BASE/repo-web"; do
  git init -b feat/bench "$repo" >/dev/null
  git -C "$repo" config user.name "WCG Bench"
  git -C "$repo" config user.email "bench@example.com"
  echo "print('hello')" > "$repo/main.py"
  git -C "$repo" add main.py
  git -C "$repo" commit -m "init" >/dev/null
  echo "print('wip')" >> "$repo/main.py"
done

docker compose -p wcg-typical -f "$DIR/docker-compose.yml" up -d >/dev/null
