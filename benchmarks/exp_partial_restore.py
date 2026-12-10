"""Failure injection experiment for partial restore warnings and exit codes."""

from __future__ import annotations

import pathlib
import shutil
import subprocess
import tempfile
import warnings

from common import load_env_id, record

from wcg.cli import EXIT_PARTIAL, main
from wcg.config import WcgConfig
from wcg.engine import WorkspaceEngine
from wcg.errors import PartialRestoreWarning
from wcg.models import ContainerState, TerminalState, WorkspaceSnapshot
from wcg.restore.terminal import TerminalRestorer


def _init_repo(path: pathlib.Path, branch: str) -> None:
    path.mkdir(parents=True, exist_ok=True)
    subprocess.run(["git", "init", "-b", branch, str(path)], check=True, capture_output=True)
    subprocess.run(["git", "-C", str(path), "config", "user.name", "Exp"], check=True)
    subprocess.run(["git", "-C", str(path), "config", "user.email", "e@example.com"], check=True)
    (path / "f.txt").write_text("x\n", encoding="utf-8")
    subprocess.run(["git", "-C", str(path), "add", "f.txt"], check=True)
    subprocess.run(["git", "-C", str(path), "commit", "-m", "init"], check=True)


def main_exp() -> None:
    env_id = load_env_id()
    with tempfile.TemporaryDirectory(prefix="wcg-partial-exp-") as tmp:
        tmp_path = pathlib.Path(tmp)
        db_path = tmp_path / "exp.db"
        log_path = tmp_path / "exp.jsonl"
        cfg = WcgConfig(db_path=db_path, audit_log_path=log_path)
        engine = WorkspaceEngine(
            cfg,
            terminal_restorer=TerminalRestorer(launcher=lambda _c, _cmd: True),
            history_paths=[tmp_path / "no_hist"],
        )

        # Case 1: Deleted directory
        doomed = tmp_path / "deleted_dir"
        doomed.mkdir()
        engine.repo.save_snapshot(
            WorkspaceSnapshot(
                workspace="deleted_dir",
                terminals=[TerminalState(pid=1, cwd=str(doomed), shell="bash")],
            )
        )
        shutil.rmtree(doomed)
        with warnings.catch_warnings():
            warnings.simplefilter("ignore", PartialRestoreWarning)
            rc1 = main(["--db", str(db_path), "switch", "deleted_dir", "--no-docker"])
        record(
            "partial",
            "deleted_dir",
            1,
            "exit_code",
            float(rc1),
            "code",
            env_id,
            expected=EXIT_PARTIAL,
        )

        # Case 2: Missing Git branch
        repo = tmp_path / "missing_branch_repo"
        _init_repo(repo, "feat/temp")
        engine.repo.save_snapshot(engine.snapshot("missing_branch", extra_cwds=[repo]).snapshot)
        subprocess.run(["git", "-C", str(repo), "checkout", "-b", "main"], check=True)
        subprocess.run(["git", "-C", str(repo), "branch", "-D", "feat/temp"], check=True)
        with warnings.catch_warnings():
            warnings.simplefilter("ignore", PartialRestoreWarning)
            res2 = engine.switch("missing_branch", include_docker=False, restore_terminals=False)
        record(
            "partial",
            "missing_branch",
            1,
            "warnings",
            float(len(res2.warnings)),
            "count",
            env_id,
        )

        # Case 3: Vanished container
        engine.repo.save_snapshot(
            WorkspaceSnapshot(
                workspace="vanished_container",
                containers=[
                    ContainerState(
                        container_id="deadbeef0000",
                        name="wcg-nonexistent-container",
                        image="nginx:alpine",
                        status="running",
                    )
                ],
            )
        )
        with warnings.catch_warnings():
            warnings.simplefilter("ignore", PartialRestoreWarning)
            res3 = engine.switch("vanished_container", include_docker=True, restore_terminals=False)
        record(
            "partial",
            "vanished_container",
            1,
            "warnings",
            float(len(res3.warnings)),
            "count",
            env_id,
        )


if __name__ == "__main__":
    main_exp()
