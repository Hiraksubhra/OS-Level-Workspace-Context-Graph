"""End-to-end restore latency and stage breakdown benchmark."""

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
from wcg.hibernate.freezer import ContainerFreezer
from wcg.restore.terminal import TerminalRestorer

SCEN = pathlib.Path(__file__).resolve().parent / "scenarios"


def drop_caches() -> None:
    subprocess.run(["sync"], check=True)
    subprocess.run(
        ["sudo", "tee", "/proc/sys/vm/drop_caches"],
        input=b"3",
        check=True,
        stdout=subprocess.DEVNULL,
    )


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--scenario", required=True, choices=["small", "typical", "heavy"])
    ap.add_argument("--runs", type=int, default=30)
    ap.add_argument("--cold", action="store_true")
    args = ap.parse_args()

    env_id = load_env_id()
    scen_dir = SCEN / args.scenario
    manifest = json.loads((scen_dir / "manifest.json").read_text(encoding="utf-8"))
    containers: list[str] = list(manifest.get("containers", []))

    with tempfile.TemporaryDirectory(prefix="wcg-restore-bench-") as tmp:
        tmp_path = pathlib.Path(tmp)
        cfg = WcgConfig(
            db_path=tmp_path / "bench.db",
            audit_log_path=tmp_path / "events.jsonl",
        )
        engine = WorkspaceEngine(
            cfg,
            terminal_restorer=TerminalRestorer(launcher=lambda _cwd, _cmd: True),
            history_paths=[tmp_path / "no_hist"],
        )
        freezer = ContainerFreezer()

        subprocess.run(["bash", str(scen_dir / "setup.sh")], check=True)
        engine.snapshot(args.scenario, extra_cwds=manifest["git_repos"])

        # Warm-up runs when not cold
        if not args.cold:
            for _ in range(3):
                if containers:
                    freezer.pause(containers)
                engine.switch(args.scenario, restore_terminals=True)

        for run in range(1, args.runs + 1):
            if containers:
                freezer.pause(containers)
            if args.cold:
                drop_caches()

            t0 = time.perf_counter_ns()
            res = engine.switch(args.scenario, restore_terminals=True)
            ms = (time.perf_counter_ns() - t0) / 1e6

            record(
                "restore",
                args.scenario,
                run,
                "switch_total",
                ms,
                "ms",
                env_id,
                cold=args.cold,
            )
            for stage_name, stage_ms in res.stages_ms.items():
                record(
                    "restore",
                    args.scenario,
                    run,
                    f"stage_{stage_name}",
                    stage_ms,
                    "ms",
                    env_id,
                    cold=args.cold,
                )


if __name__ == "__main__":
    main()
