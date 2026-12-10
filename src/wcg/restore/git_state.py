"""Restore executor for Git repository branches and detached HEAD state."""

from __future__ import annotations

import dataclasses
import pathlib
import subprocess
from collections.abc import Sequence

from wcg.capture.git_state import inspect_git_repo
from wcg.restore.planner import ACTION_RESTORE_GIT, RestoreAction


@dataclasses.dataclass(slots=True)
class GitRestoreResult:
    """Summary of Git branch/commit restoration actions."""

    restored: list[str] = dataclasses.field(default_factory=list)
    skipped: list[str] = dataclasses.field(default_factory=list)
    warnings: list[str] = dataclasses.field(default_factory=list)


def _git_checkout(repo_root: str, args: Sequence[str]) -> tuple[bool, str]:
    try:
        proc = subprocess.run(
            ["git", "-C", repo_root, "checkout", *args],
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            timeout=5.0,
            check=False,
        )
    except (FileNotFoundError, subprocess.TimeoutExpired) as exc:
        return False, str(exc)
    if proc.returncode != 0:
        return False, proc.stderr.strip() or f"git checkout exited with {proc.returncode}"
    return True, ""


class GitRestorer:
    """Safely restores Git branches without clobbering uncommitted changes."""

    def apply(self, actions: Sequence[RestoreAction]) -> GitRestoreResult:
        """Restore branches or detached HEAD commits for `ACTION_RESTORE_GIT` actions."""
        result = GitRestoreResult()
        for action in actions:
            if action.kind != ACTION_RESTORE_GIT:
                continue
            repo_root = action.target
            if not pathlib.Path(repo_root).is_dir():
                result.warnings.append(f"Git repository directory missing: '{repo_root}'")
                continue

            current = inspect_git_repo(repo_root)
            if current is None:
                result.warnings.append(f"Directory is no longer a Git repository: '{repo_root}'")
                continue

            desired_branch = action.detail.get("branch")
            desired_commit = action.detail.get("head_commit")
            is_detached = bool(action.detail.get("is_detached", False))

            if isinstance(desired_branch, str) and desired_branch:
                if not current.is_detached and current.branch == desired_branch:
                    result.skipped.append(repo_root)
                    continue
                if current.staged or current.unstaged:
                    result.warnings.append(
                        f"Skipped checkout of '{desired_branch}' in '{repo_root}': "
                        "working tree has uncommitted changes"
                    )
                    continue
                ok, err = _git_checkout(repo_root, [desired_branch])
                if ok:
                    result.restored.append(repo_root)
                else:
                    result.warnings.append(
                        f"Could not checkout branch '{desired_branch}' in '{repo_root}': {err}"
                    )
            elif is_detached and isinstance(desired_commit, str) and desired_commit:
                if current.is_detached and current.head_commit == desired_commit:
                    result.skipped.append(repo_root)
                    continue
                if current.staged or current.unstaged:
                    result.warnings.append(
                        f"Skipped detached checkout in '{repo_root}': "
                        "working tree has uncommitted changes"
                    )
                    continue
                ok, err = _git_checkout(repo_root, ["--detach", desired_commit])
                if ok:
                    result.restored.append(repo_root)
                else:
                    result.warnings.append(
                        f"Could not checkout commit '{desired_commit[:8]}' in '{repo_root}': {err}"
                    )
            else:
                result.skipped.append(repo_root)

        return result
