"""Collector for Git repository state across workspace directories."""

from __future__ import annotations

import pathlib
import subprocess
from collections.abc import Sequence

from wcg.errors import CaptureError
from wcg.models import GitState


def _run_git_text(cwd: pathlib.Path, args: Sequence[str]) -> subprocess.CompletedProcess[str]:
    try:
        return subprocess.run(
            ["git", "-C", str(cwd), *args],
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            timeout=5.0,
            check=False,
        )
    except FileNotFoundError as exc:
        raise CaptureError("git", "git executable not found on PATH") from exc
    except subprocess.TimeoutExpired as exc:
        raise CaptureError("git", f"git {' '.join(args)} timed out in {cwd}") from exc


def _run_git_bytes(cwd: pathlib.Path, args: Sequence[str]) -> subprocess.CompletedProcess[bytes]:
    try:
        return subprocess.run(
            ["git", "-C", str(cwd), *args],
            capture_output=True,
            text=False,
            timeout=5.0,
            check=False,
        )
    except FileNotFoundError as exc:
        raise CaptureError("git", "git executable not found on PATH") from exc
    except subprocess.TimeoutExpired as exc:
        raise CaptureError("git", f"git {' '.join(args)} timed out in {cwd}") from exc


def _parse_porcelain_z(raw: bytes) -> tuple[list[str], list[str], list[str]]:
    """Parse `git status --porcelain=v1 -z` into `(staged, unstaged, untracked)`."""
    staged: list[str] = []
    unstaged: list[str] = []
    untracked: list[str] = []

    tokens = raw.split(b"\x00")
    idx = 0
    while idx < len(tokens):
        token = tokens[idx]
        idx += 1
        if not token:
            continue
        entry = token.decode("utf-8", errors="replace")
        if len(entry) < 4:
            continue
        x_code = entry[0]
        y_code = entry[1]
        rel_path = entry[3:]

        if x_code == "?" and y_code == "?":
            untracked.append(rel_path)
            continue

        if x_code not in (" ", "!"):
            staged.append(rel_path)
        if y_code not in (" ", "!"):
            unstaged.append(rel_path)

        # Renames ('R') and copies ('C') emit an extra NUL-terminated source path.
        if x_code in ("R", "C") or y_code in ("R", "C"):
            idx += 1

    return staged, unstaged, untracked


def inspect_git_repo(path: pathlib.Path | str) -> GitState | None:
    """Inspect the Git repository containing `path`, or return `None` if not a Git repo."""
    target = pathlib.Path(path)
    if not target.exists():
        return None
    if target.is_file():
        target = target.parent

    top = _run_git_text(target, ["rev-parse", "--show-toplevel"])
    if top.returncode != 0:
        return None
    repo_root = top.stdout.strip()
    if not repo_root:
        return None
    root_path = pathlib.Path(repo_root)

    sym = _run_git_text(root_path, ["symbolic-ref", "--quiet", "--short", "HEAD"])
    if sym.returncode == 0:
        branch: str | None = sym.stdout.strip() or None
        is_detached = False
    else:
        branch = None
        is_detached = True

    rev = _run_git_text(root_path, ["rev-parse", "HEAD"])
    head_commit = rev.stdout.strip() if rev.returncode == 0 else ""

    status_res = _run_git_bytes(root_path, ["status", "--porcelain=v1", "-z"])
    if status_res.returncode != 0:
        raise CaptureError("git", f"git status failed in {repo_root}")
    staged, unstaged, untracked = _parse_porcelain_z(status_res.stdout)

    stash_res = _run_git_text(root_path, ["stash", "list"])
    stash_count = (
        len([line for line in stash_res.stdout.splitlines() if line.strip()])
        if stash_res.returncode == 0
        else 0
    )

    return GitState(
        repo_root=repo_root,
        branch=branch,
        head_commit=head_commit,
        is_detached=is_detached,
        staged=staged,
        unstaged=unstaged,
        untracked=untracked,
        stash_count=stash_count,
    )


class GitCollector:
    """Collects deduplicated Git state across a sequence of workspace paths."""

    name = "git"

    def __init__(self, paths: Sequence[pathlib.Path | str]) -> None:
        self.paths = list(paths)

    def collect(self) -> list[GitState]:
        """Inspect all configured paths and return unique Git repositories."""
        seen: dict[str, GitState] = {}
        for path in self.paths:
            state = inspect_git_repo(path)
            if state is not None and state.repo_root not in seen:
                seen[state.repo_root] = state
        return [seen[key] for key in sorted(seen)]
