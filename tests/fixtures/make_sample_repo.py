"""Helper to construct sample Git repositories for unit and integration tests."""

from __future__ import annotations

import pathlib
import subprocess


def _git(repo: pathlib.Path, *args: str) -> str:
    res = subprocess.run(
        ["git", "-C", str(repo), *args],
        capture_output=True,
        text=True,
        check=True,
    )
    return res.stdout.strip()


def make_sample_repo(
    repo_dir: pathlib.Path,
    *,
    branch: str = "main",
    with_dirty_files: bool = True,
    with_stash: bool = False,
) -> pathlib.Path:
    """Create a Git repository at `repo_dir` with deterministic commits and state."""
    repo_dir.mkdir(parents=True, exist_ok=True)
    subprocess.run(["git", "init", "-b", branch, str(repo_dir)], check=True, capture_output=True)
    _git(repo_dir, "config", "user.name", "WCG Test")
    _git(repo_dir, "config", "user.email", "wcg-test@example.com")

    tracked = repo_dir / "app.py"
    tracked.write_text("print('v1')\n", encoding="utf-8")
    staged_file = repo_dir / "staged.txt"
    staged_file.write_text("base\n", encoding="utf-8")

    _git(repo_dir, "add", "app.py", "staged.txt")
    _git(repo_dir, "commit", "-m", "initial commit")

    if with_stash:
        tracked.write_text("print('stashed')\n", encoding="utf-8")
        _git(repo_dir, "stash", "push", "-m", "wip")

    if with_dirty_files:
        staged_file.write_text("staged change\n", encoding="utf-8")
        _git(repo_dir, "add", "staged.txt")
        tracked.write_text("print('unstaged change')\n", encoding="utf-8")
        (repo_dir / "untracked.log").write_text("scratch\n", encoding="utf-8")

    return repo_dir
