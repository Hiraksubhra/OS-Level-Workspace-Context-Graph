"""SQLite store write/read latency, version-growth scaling, and two-writer test."""

from __future__ import annotations

import argparse
import pathlib
import tempfile
import time
from concurrent.futures import ThreadPoolExecutor

from common import load_env_id, record

from wcg.models import GitState, TerminalState, WorkspaceSnapshot
from wcg.store.db import Database
from wcg.store.repository import SnapshotRepository


def _sample_snapshot(idx: int) -> WorkspaceSnapshot:
    return WorkspaceSnapshot(
        workspace="bench-store",
        terminals=[TerminalState(pid=1000 + idx, cwd=f"/work/repo/{idx}", shell="bash")],
        git_repos=[GitState(repo_root="/work/repo", branch="main", head_commit="a" * 40)],
    )


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--runs", type=int, default=30)
    args = ap.parse_args()
    env_id = load_env_id()

    with tempfile.TemporaryDirectory(prefix="wcg-store-bench-") as tmp:
        db = Database(pathlib.Path(tmp) / "store.db")
        db.initialize()
        repo = SnapshotRepository(db)

        for run in range(1, args.runs + 1):
            t0 = time.perf_counter_ns()
            repo.save_snapshot(_sample_snapshot(run))
            w_ms = (time.perf_counter_ns() - t0) / 1e6

            t1 = time.perf_counter_ns()
            repo.load_snapshot("bench-store")
            r_ms = (time.perf_counter_ns() - t1) / 1e6

            record("store", "single_writer", run, "write", w_ms, "ms", env_id)
            record("store", "single_writer", run, "read_latest", r_ms, "ms", env_id)

        # Two concurrent writers
        db_path = pathlib.Path(tmp) / "concurrent.db"
        Database(db_path).initialize()

        def worker(wid: int) -> list[float]:
            w_repo = SnapshotRepository(Database(db_path))
            times: list[float] = []
            for i in range(args.runs):
                t0 = time.perf_counter_ns()
                w_repo.save_snapshot(_sample_snapshot(wid * 1000 + i))
                times.append((time.perf_counter_ns() - t0) / 1e6)
            return times

        with ThreadPoolExecutor(max_workers=2) as pool:
            f1 = pool.submit(worker, 1)
            f2 = pool.submit(worker, 2)
            all_times = f1.result() + f2.result()

        for idx, ms in enumerate(all_times, start=1):
            record("store", "two_writers", idx, "write", ms, "ms", env_id)


if __name__ == "__main__":
    main()
