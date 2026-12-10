# Benchmarks and Experiments

This directory holds the reproducible benchmark scenarios, experiment scripts, manual baseline templates, summary evaluation cases, and raw JSONL evidence (`results/raw/`).

## Quick Start (inside Ubuntu VM)

```bash
source .venv/bin/activate
./benchmarks/exp_env_report.sh
./benchmarks/bench_startup.sh
./benchmarks/exp_port_collision.sh
./benchmarks/exp_proc_permissions.sh

python benchmarks/bench_store.py --runs 30
python benchmarks/bench_capture_coverage.py --scenario typical
python benchmarks/bench_snapshot.py --scenario typical --runs 30
python benchmarks/bench_restore.py --scenario typical --runs 30
python benchmarks/bench_hibernate.py --runs 30
python benchmarks/bench_logging_overhead.py --runs 30
python benchmarks/exp_partial_restore.py

python benchmarks/analyze.py
```

## Method Rules

- Run at least **30** iterations per scenario and condition.
- Record `benchmarks/results/env.json` before every benchmark session.
- Pre-pull `nginx:alpine`, `redis:alpine`, and `postgres:16-alpine` so image download time is never measured.
- Commit `results/raw/*.jsonl` as report evidence; regenerate `results/tables/` and `results/figures/` with `python benchmarks/analyze.py`.
