#!/usr/bin/env bash
# How much of the 3-second budget is spent before the tool does anything?
set -euo pipefail
mkdir -p benchmarks/results/raw
hyperfine --warmup 3 --runs 50 \
  --export-json benchmarks/results/raw/startup_hyperfine.json \
  'python3.12 -c pass' \
  'python3.12 -c "import psutil, docker, sqlite3"' \
  'wcg --help'
python3.12 -X importtime -c "import wcg.cli" 2> benchmarks/results/raw/importtime.txt
