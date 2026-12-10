#!/usr/bin/env bash
# Helper wrapper for common development, testing, and benchmark commands.
set -euo pipefail

cmd="${1:-help}"
case "$cmd" in
  setup)
    bash scripts/setup_ubuntu.sh
    ;;
  lint)
    ruff check .
    mypy src
    ;;
  test)
    pytest -v -m "not docker"
    ;;
  test-all)
    pytest -v
    ;;
  bench)
    bash benchmarks/exp_env_report.sh
    python benchmarks/bench_store.py --runs 30
    python benchmarks/bench_snapshot.py --scenario typical --runs 30
    python benchmarks/bench_restore.py --scenario typical --runs 30
    python benchmarks/bench_logging_overhead.py --runs 30
    python benchmarks/exp_partial_restore.py
    ;;
  analyze)
    python benchmarks/analyze.py
    ;;
  *)
    echo "Usage: $0 {setup|lint|test|test-all|bench|analyze}"
    exit 1
    ;;
esac
