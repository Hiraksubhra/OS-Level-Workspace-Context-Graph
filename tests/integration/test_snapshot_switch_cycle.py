"""Integration test for the full snapshot -> switch -> switch-back cycle."""

from __future__ import annotations

import pathlib
import subprocess

from tests.fixtures.make_sample_repo import make_sample_repo
from wcg.capture.git_state import inspect_git_repo
from wcg.config import WcgConfig
from wcg.engine import WorkspaceEngine
from wcg.models import TerminalState
from wcg.restore.terminal import TerminalRestorer


class _FakeTerminalCollector:
    name = "terminal"

    def __init__(self) -> None:
        self.terminals: list[TerminalState] = []

    def collect(self) -> list[TerminalState]:
        return list(self.terminals)


def test_snapshot_switch_and_switch_back_cycle(tmp_path: pathlib.Path) -> None:
    repo_a = make_sample_repo(
        tmp_path / "ws_a",
        branch="feat/alpha",
        with_dirty_files=True,
    )
    repo_b = make_sample_repo(
        tmp_path / "ws_b",
        branch="main",
        with_dirty_files=False,
    )
    # Create a clean repo_a_clean to test branch switching back to feat/alpha after moving away.
    repo_branch_test = make_sample_repo(
        tmp_path / "ws_branch",
        branch="feat/work",
        with_dirty_files=False,
    )

    term_collector = _FakeTerminalCollector()
    opened_terminals: list[str] = []

    def fake_launcher(cwd: str, _cmdline: list[str]) -> bool:
        opened_terminals.append(cwd)
        return True

    config = WcgConfig(
        db_path=tmp_path / "cycle.db",
        audit_log_path=tmp_path / "cycle_events.jsonl",
    )
    engine = WorkspaceEngine(
        config,
        terminal_collector=term_collector,
        terminal_restorer=TerminalRestorer(launcher=fake_launcher),
        history_paths=[tmp_path / "no_hist"],
    )

    # 1. Capture Workspace A (terminal cwd, feat/alpha + dirty files, plus branch-switch repo).
    term_collector.terminals = [
        TerminalState(pid=1001, cwd=str(repo_a), shell="bash"),
        TerminalState(pid=1002, cwd=str(repo_branch_test), shell="bash"),
    ]
    snap_a = engine.snapshot("ws-a", include_docker=False)
    assert snap_a.snapshot.version == 1
    assert len(snap_a.snapshot.terminals) == 2
    assert len(snap_a.snapshot.git_repos) == 2

    # 2. Capture Workspace B in another directory.
    term_collector.terminals = [TerminalState(pid=2001, cwd=str(repo_b), shell="bash")]
    snap_b = engine.snapshot("ws-b", include_docker=False)
    assert snap_b.snapshot.version == 1

    # Simulate developer moving repo_branch_test to 'main' while working elsewhere.
    subprocess.run(
        ["git", "-C", str(repo_branch_test), "checkout", "-b", "other-branch"],
        check=True,
        capture_output=True,
    )

    # 3. Switch to B, then switch back to A.
    res_b = engine.switch("ws-b", include_docker=False)
    assert res_b.partial is False
    assert engine.repo.get_active_workspace() == "ws-b"

    opened_terminals.clear()
    res_a = engine.switch("ws-a", include_docker=False)
    assert res_a.partial is False
    assert engine.repo.get_active_workspace() == "ws-a"
    assert set(opened_terminals) == {str(repo_a), str(repo_branch_test)}
    assert res_a.total_ms >= 0.0

    # Verify Workspace A's uncommitted files and branch state match the original snapshot.
    state_a = inspect_git_repo(repo_a)
    assert state_a is not None
    assert state_a.branch == "feat/alpha"
    assert state_a.staged == ["staged.txt"]
    assert state_a.unstaged == ["app.py"]
    assert state_a.untracked == ["untracked.log"]

    state_branch = inspect_git_repo(repo_branch_test)
    assert state_branch is not None
    assert state_branch.branch == "feat/work"
