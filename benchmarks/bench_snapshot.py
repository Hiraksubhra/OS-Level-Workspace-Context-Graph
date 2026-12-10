"""Snapshot latency and payload size benchmark per scenario."""

from __future__ import annotations

import argparse
import json
import pathlib
import subprocess
import tempfile
import time

from common import load_env_id, record

from wcg.config import WcgConfig
from wcg.engine import WorkspaceEngine

SCEN = pathlib.Path(__file__).resolve().parent / "scenarios"


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--scenario", required=True, choices=["small", "typical", "heavy"])
    ap.add_argument("--runs", type=int, default=30)
    args = ap.parse_args()

    env_id = load_env_id()
    scen_dir = SCEN / args.scenario
    manifest = json.loads((scen_dir / "manifest.json").read_text(encoding="utf-8"))
    subprocess.run(["bash", str(scen_dir / "setup.sh")], check=True)

    with tempfile.TemporaryDirectory(prefix="wcg-snap-bench-") as tmp:
        tmp_path = pathlib.Path(tmp)
        cfg = WcgConfig(
            db_path=tmp_path / "bench.db",
            audit_log_path=tmp_path / "events.jsonl",
        )
        engine = WorkspaceEngine(cfg)

        # Warm-up
        engine.snapshot(args.scenario, extra_cwds=manifest["git_repos"])

        for run in range(1, args.runs + 1):
            t0 = time.perf_counter_ns()
            res = engine.snapshot(args.scenario, extra_cwds=manifest["git_repos"])
            ms = (time.perf_counter_ns() - t0) / 1e6
            payload_bytes = len(res.snapshot.to_json().encode("utf-8"))
            record("snapshot", args.scenario, run, "snapshot_total", ms, "ms", env_id)
            record(
                "snapshot",
                args.scenario,
                run,
                "snapshot_size",
                float(payload_bytes),
                "bytes",
                env_id,
            )


if __name__ == "__main__":
    main()
