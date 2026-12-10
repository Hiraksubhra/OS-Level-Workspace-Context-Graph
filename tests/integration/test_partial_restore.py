"""Integration tests for partial restore resilience, warning events, and exit code 2."""

from __future__ import annotations

import pathlib
import shutil
import subprocess

import pytest

from tests.fixtures.make_sample_repo import make_sample_repo
from wcg.audit import STATUS_PARTIAL, JsonlAuditSink, SqliteAuditSink
from wcg.cli import EXIT_PARTIAL, main
from wcg.config import WcgConfig
from wcg.engine import WorkspaceEngine
from wcg.errors import PartialRestoreWarning
from wcg.models import ContainerState, TerminalState, WorkspaceSnapshot
from wcg.restore.terminal import TerminalRestorer


class _FixedTerminalCollector:
    name = "terminal"

    def __init__(self, terms: list[TerminalState]) -> None:
        self.terms = terms

    def collect(self) -> list[TerminalState]:
        return list(self.terms)


class _EmptyContainerCollector:
    name = "containers"

    def collect(self) -> list[ContainerState]:
        return []


def test_partial_restore_on_deleted_dir_and_missing_branch(
    tmp_path: pathlib.Path,
) -> None:
    repo_ok = make_sample_repo(tmp_path / "repo_ok", branch="feat/keep", with_dirty_files=False)
    repo_branch = make_sample_repo(
        tmp_path / "repo_branch", branch="feat/gone", with_dirty_files=False
    )
    doomed_dir = tmp_path / "doomed_dir"
    doomed_dir.mkdir()

    opened: list[str] = []
    cfg = WcgConfig(
        db_path=tmp_path / "partial.db",
        audit_log_path=tmp_path / "partial_events.jsonl",
    )
    engine = WorkspaceEngine(
        cfg,
        terminal_collector=_FixedTerminalCollector(
            [
                TerminalState(pid=1, cwd=str(repo_ok), shell="bash"),
                TerminalState(pid=2, cwd=str(doomed_dir), shell="bash"),
            ]
        ),
        terminal_restorer=TerminalRestorer(launcher=lambda cwd, _cmd: opened.append(cwd) or True),
        history_paths=[tmp_path / "no_hist"],
    )

    engine.snapshot(
        "ws-partial",
        extra_cwds=[repo_ok, repo_branch],
        include_docker=False,
    )

    # Inject failures: delete doomed_dir and delete branch 'feat/gone'.
    shutil.rmtree(doomed_dir)
    subprocess.run(
        ["git", "-C", str(repo_branch), "checkout", "-b", "main"],
        check=True,
        capture_output=True,
    )
    subprocess.run(
        ["git", "-C", str(repo_branch), "branch", "-D", "feat/gone"],
        check=True,
        capture_output=True,
    )

    # Clear active terminals so repo_ok needs opening.
    engine._terminal_collector = _FixedTerminalCollector([])

    with pytest.warns(PartialRestoreWarning):
        res = engine.switch("ws-partial", include_docker=False)

    assert res.partial is True
    assert len(res.warnings) >= 2
    assert opened == [str(repo_ok)]

    events = JsonlAuditSink(cfg.audit_log_path).read_all()
    assert events[-1].status == STATUS_PARTIAL
    assert len(events[-1].warnings) >= 2


def test_partial_restore_on_vanished_container_and_cli_exit_code(
    tmp_path: pathlib.Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    db_path = tmp_path / "cli_partial.db"
    jsonl_path = tmp_path / "cli_events.jsonl"
    monkeypatch.setenv("WCG_AUDIT_LOG_PATH", str(jsonl_path))

    repo_ok = make_sample_repo(tmp_path / "repo_ok", branch="main", with_dirty_files=False)
    cfg = WcgConfig(db_path=db_path, audit_log_path=jsonl_path)
    engine = WorkspaceEngine(
        cfg,
        terminal_collector=_FixedTerminalCollector([]),
        container_collector=_EmptyContainerCollector(),
        terminal_restorer=TerminalRestorer(launcher=lambda _cwd, _cmd: True),
        history_paths=[tmp_path / "no_hist"],
    )
    engine.repo.save_snapshot(
        WorkspaceSnapshot(
            workspace="ws-vanished-container",
            terminals=[TerminalState(pid=11, cwd=str(repo_ok), shell="bash")],
            containers=[
                ContainerState(
                    container_id="deadbeef1234",
                    name="vanished-web-1",
                    image="nginx:alpine",
                    status="running",
                )
            ],
        )
    )

    with pytest.warns(PartialRestoreWarning):
        res = engine.switch("ws-vanished-container", include_docker=True)
    assert res.partial is True
    assert any("vanished-web-1" in w for w in res.warnings)

    sqlite_events = SqliteAuditSink(engine.db).query(workspace="ws-vanished-container", limit=5)
    assert sqlite_events[0].status == STATUS_PARTIAL

    # Also verify CLI exits with EXIT_PARTIAL (2) on partial restore.
    doomed = tmp_path / "cli_doomed"
    doomed.mkdir()
    engine.repo.save_snapshot(
        WorkspaceSnapshot(
            workspace="ws-cli-partial",
            terminals=[TerminalState(pid=22, cwd=str(doomed), shell="bash")],
        )
    )
    shutil.rmtree(doomed)

    with pytest.warns(PartialRestoreWarning):
        rc = main(
            ["--db", str(db_path), "switch", "ws-cli-partial", "--no-docker"]
        )
    assert rc == EXIT_PARTIAL
