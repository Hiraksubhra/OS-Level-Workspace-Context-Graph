"""Append one JSON line per measurement so every number in the report is traceable."""

from __future__ import annotations

import json
import pathlib
import time

RESULTS = pathlib.Path(__file__).parent / "results" / "raw"
ENV_FILE = pathlib.Path(__file__).parent / "results" / "env.json"


def load_env_id() -> str:
    """Return the kernel/env identifier from `results/env.json`, or `'unknown'`."""
    if ENV_FILE.is_file():
        data = json.loads(ENV_FILE.read_text(encoding="utf-8"))
        return str(data.get("kernel", "unknown"))
    return "unknown"


def record(
    experiment: str,
    scenario: str,
    run: int,
    metric: str,
    value: float,
    unit: str,
    env_id: str,
    **extra: object,
) -> None:
    """Append one JSONL measurement row to `benchmarks/results/raw/<experiment>.jsonl`."""
    RESULTS.mkdir(parents=True, exist_ok=True)
    row = {
        "experiment": experiment,
        "scenario": scenario,
        "run": run,
        "metric": metric,
        "value": value,
        "unit": unit,
        "env_id": env_id,
        "ts": time.time(),
        **extra,
    }
    with (RESULTS / f"{experiment}.jsonl").open("a", encoding="utf-8") as fh:
        fh.write(json.dumps(row) + "\n")
