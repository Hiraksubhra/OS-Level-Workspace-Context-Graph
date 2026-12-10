"""Audit logging overhead benchmark (logging on vs. off)."""

from __future__ import annotations

import argparse
import pathlib
import subprocess
import tempfile
import time

from common import load_env_id, record

from wcg.config import WcgConfig
from wcg.engine import WorkspaceEngine
from wcg.models import TerminalState
from wcg.restore.terminal import TerminalRestorer


class _FixedTerminals:
    name = "terminal"

    def __init__(self, cwd: str) -> None:
        self._cwd = cwd

    def collect(self) -> list[TerminalState]:
        return [TerminalState(pid=9001, cwd=self._cwd, shell="bash")]


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--runs", type=int, default=30)
    args = ap.parse_args()
    env_id = load_env_id()

    with tempfile.TemporaryDirectory(prefix="wcg-log-bench-") as tmp:
        tmp_path = pathlib.Path(tmp)
        repo = tmp_path / "repo"
        repo.mkdir()
        subprocess.run(["git", "init", "-b", "main", str(repo)], check=True, capture_output=True)
        subprocess.run(["git", "-C", str(repo), "config", "user.name", "Bench"], check=True)
        subprocess.run(
            ["git", "-C", str(repo), "config", "user.email", "b@example.com"], check=True
        )
        (repo / "a.txt").write_text("hi\n", encoding="utf-8")
        subprocess.run(["git", "-C", str(repo), "add", "a.txt"], check=True)
        subprocess.run(["git", "-C", str(repo), "commit", "-m", "init"], check=True)

        for enabled in (True, False):
            label = "logging_on" if enabled else "logging_off"
            cfg = WcgConfig(
                db_path=tmp_path / f"{label}.db",
                audit_log_path=tmp_path / f"{label}.jsonl",
            )
            engine = WorkspaceEngine(
                cfg,
                terminal_collector=_FixedTerminals(str(repo)),
                terminal_restorer=TerminalRestorer(launcher=lambda _c, _cmd: True),
                audit_enabled=enabled,
                history_paths=[tmp_path / "no_hist"],
            )
            engine.snapshot("bench", include_docker=False)
            for run in range(1, args.runs + 1):
                t0 = time.perf_counter_ns()
                engine.switch("bench", include_docker=False)
                ms = (time.perf_counter_ns() - t0) / 1e6
                record("logging", label, run, "switch_total", ms, "ms", env_id)


if __name__ == "__main__":
    main()
