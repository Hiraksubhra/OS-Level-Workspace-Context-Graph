"""Unit tests for Git repository state capture."""

from __future__ import annotations

import pathlib
import subprocess

from tests.fixtures.make_sample_repo import make_sample_repo
from wcg.capture.git_state import GitCollector, inspect_git_repo


def test_git_state_branch_dirty_and_stash(tmp_path: pathlib.Path) -> None:
    repo_dir = make_sample_repo(
        tmp_path / "repo",
        branch="feature/test",
        with_dirty_files=True,
        with_stash=True,
    )
    state = inspect_git_repo(repo_dir)
    assert state is not None
    assert pathlib.Path(state.repo_root).resolve() == repo_dir.resolve()
    assert state.branch == "feature/test"
    assert state.is_detached is False
    assert len(state.head_commit) == 40
    assert state.staged == ["staged.txt"]
    assert state.unstaged == ["app.py"]
    assert state.untracked == ["untracked.log"]
    assert state.stash_count == 1


def test_git_state_detached_head(tmp_path: pathlib.Path) -> None:
    repo_dir = make_sample_repo(tmp_path / "detached", with_dirty_files=False)
    subprocess.run(
        ["git", "-C", str(repo_dir), "checkout", "--detach", "HEAD"],
        check=True,
        capture_output=True,
    )
    state = inspect_git_repo(repo_dir)
    assert state is not None
    assert state.is_detached is True
    assert state.branch is None
    assert len(state.head_commit) == 40


def test_git_state_unborn_repo(tmp_path: pathlib.Path) -> None:
    repo_dir = tmp_path / "unborn"
    repo_dir.mkdir()
    subprocess.run(["git", "init", "-b", "main", str(repo_dir)], check=True, capture_output=True)
    state = inspect_git_repo(repo_dir)
    assert state is not None
    assert state.branch == "main"
    assert state.is_detached is False
    assert state.head_commit == ""


def test_non_repo_returns_none(tmp_path: pathlib.Path) -> None:
    plain_dir = tmp_path / "not_a_repo"
    plain_dir.mkdir()
    assert inspect_git_repo(plain_dir) is None
    assert inspect_git_repo(tmp_path / "does_not_exist") is None


def test_git_collector_deduplicates_subdirectories(tmp_path: pathlib.Path) -> None:
    repo_dir = make_sample_repo(tmp_path / "mono", with_dirty_files=False)
    sub_a = repo_dir / "services" / "a"
    sub_b = repo_dir / "services" / "b"
    sub_a.mkdir(parents=True)
    sub_b.mkdir(parents=True)
    plain = tmp_path / "scratch"
    plain.mkdir()

    states = GitCollector([sub_a, sub_b, plain]).collect()
    assert len(states) == 1
    assert pathlib.Path(states[0].repo_root).resolve() == repo_dir.resolve()
