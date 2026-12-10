"""Builds a concise 3-bullet 'Where You Left Off' summary with secret redaction."""

from __future__ import annotations

import pathlib
import re
import subprocess
from collections.abc import Sequence

from wcg.models import WorkspaceSnapshot

REDACTED = "[REDACTED]"

_PEM_BLOCK_RE = re.compile(
    r"-----BEGIN [A-Z0-9 ]*PRIVATE KEY-----[\s\S]*?-----END [A-Z0-9 ]*PRIVATE KEY-----",
    re.MULTILINE,
)
_URL_CREDS_RE = re.compile(r"(https?://)([^/\s:@]+):([^/\s@]+)@")
_BEARER_RE = re.compile(r"(?i)\b(Bearer|Basic)\s+[A-Za-z0-9._~+/=-]{8,}")
_KNOWN_TOKEN_RE = re.compile(
    r"\b("
    r"ghp_[A-Za-z0-9]{16,}"
    r"|gho_[A-Za-z0-9]{16,}"
    r"|github_pat_[A-Za-z0-9_]{16,}"
    r"|AKIA[0-9A-Z]{16}"
    r"|sk-[A-Za-z0-9_-]{16,}"
    r"|xox[baprs]-[A-Za-z0-9-]{12,}"
    r")\b"
)
_KV_SECRET_RE = re.compile(
    r"(?i)\b("
    r"[A-Z0-9_]*(?:SECRET|TOKEN|PASSWORD|PASSWD|API_KEY|AUTH_KEY|ACCESS_KEY|PRIVATE_KEY"
    r"|DATABASE_URL|DSN|CREDENTIAL)[A-Z0-9_]*"
    r")\s*([:=])\s*(['\"]?)([^\s'\";&]+)\3"
)
_CLI_FLAG_SECRET_RE = re.compile(
    r"(?i)(--(?:token|password|passwd|secret|api-key|auth)[=\s]+)(['\"]?)([^\s'\"]+)\2"
)


def redact_secrets(text: str) -> str:
    """Mask likely API keys, passwords, tokens, URL credentials, and private keys."""
    if not text:
        return text
    cleaned = _PEM_BLOCK_RE.sub(REDACTED, text)
    cleaned = _URL_CREDS_RE.sub(rf"\1{REDACTED}@", cleaned)
    cleaned = _BEARER_RE.sub(rf"\1 {REDACTED}", cleaned)
    cleaned = _KNOWN_TOKEN_RE.sub(REDACTED, cleaned)
    cleaned = _KV_SECRET_RE.sub(rf"\1\2\3{REDACTED}\3", cleaned)
    cleaned = _CLI_FLAG_SECRET_RE.sub(rf"\1\2{REDACTED}\2", cleaned)
    return cleaned


def collect_git_diff(repo_root: pathlib.Path | str, *, max_bytes: int = 65536) -> str:
    """Safely collect uncommitted diff (`git diff HEAD`) for `repo_root`."""
    root = pathlib.Path(repo_root)
    if not root.is_dir():
        return ""
    try:
        res = subprocess.run(
            ["git", "-C", str(root), "diff", "HEAD"],
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            timeout=3.0,
            check=False,
        )
    except (FileNotFoundError, subprocess.TimeoutExpired):
        return ""
    if res.returncode != 0:
        return ""
    return res.stdout[:max_bytes]


def read_recent_shell_history(
    *,
    history_paths: Sequence[pathlib.Path] | None = None,
    limit: int = 20,
) -> list[str]:
    """Read up to `limit` recent shell commands from bash, zsh, or fish history files."""
    if history_paths is None:
        home = pathlib.Path.home()
        candidates = [
            home / ".bash_history",
            home / ".zsh_history",
            home / ".local" / "share" / "fish" / "fish_history",
        ]
    else:
        candidates = list(history_paths)

    commands: list[str] = []
    for path in candidates:
        if not path.is_file():
            continue
        try:
            lines = path.read_text(encoding="utf-8", errors="replace").splitlines()
        except OSError:
            continue
        for line in lines[-limit * 2 :]:
            stripped = line.strip()
            if not stripped or stripped.startswith("#"):
                continue
            if path.name == ".zsh_history" and stripped.startswith(":") and ";" in stripped:
                stripped = stripped.split(";", 1)[1].strip()
            elif path.name == "fish_history":
                if stripped.startswith("- cmd:"):
                    stripped = stripped.removeprefix("- cmd:").strip()
                else:
                    continue
            if stripped:
                commands.append(stripped)
        if commands:
            break

    return commands[-limit:]


def _summarize_diff(git_diff: str, snapshot: WorkspaceSnapshot | None) -> str:
    files: list[str] = []
    added = 0
    removed = 0
    symbols: list[str] = []

    for line in git_diff.splitlines():
        if line.startswith("diff --git "):
            parts = line.split()
            if len(parts) >= 4:
                fname = parts[3].removeprefix("b/")
                if fname not in files:
                    files.append(fname)
        elif line.startswith("+") and not line.startswith("+++"):
            added += 1
            body = line[1:].strip()
            if body.startswith(("def ", "class ", "async def ")):
                sig = body.split("(", 1)[0].split(":", 1)[0].strip()
                if sig and sig not in symbols:
                    symbols.append(sig)
        elif line.startswith("-") and not line.startswith("---"):
            removed += 1

    if files:
        preview = ", ".join(files[:3])
        if len(files) > 3:
            preview += f" (+{len(files) - 3} more)"
        sym_note = f" [{', '.join(symbols[:2])}]" if symbols else ""
        return (
            f"Code changes in {len(files)} file(s): "
            f"{preview} (+{added}/-{removed} lines){sym_note}."
        )

    if snapshot is not None and snapshot.git_repos:
        dirty_repos = [
            r for r in snapshot.git_repos if r.staged or r.unstaged or r.untracked
        ]
        if dirty_repos:
            first = dirty_repos[0]
            total = len(first.staged) + len(first.unstaged) + len(first.untracked)
            branch = first.branch or (first.head_commit[:7] if first.head_commit else "HEAD")
            return f"Working tree on '{branch}' has {total} pending file change(s)."
        branches = [r.branch or "detached" for r in snapshot.git_repos[:2]]
        return f"Git clean across {len(snapshot.git_repos)} repo(s) ({', '.join(branches)})."

    return "No uncommitted git changes recorded (clean working tree)."


def _summarize_history(shell_history: Sequence[str]) -> str:
    deduped: list[str] = []
    for raw in shell_history:
        cmd = " ".join(raw.strip().split())
        if not cmd:
            continue
        if not deduped or deduped[-1] != cmd:
            deduped.append(cmd)

    if not deduped:
        return "No recent shell commands captured."

    recent = [redact_secrets(c) for c in deduped[-3:]]
    joined = " -> ".join(c if len(c) <= 60 else c[:57] + "..." for c in recent)
    return f"Recent commands: {joined}."


def _summarize_context(snapshot: WorkspaceSnapshot | None) -> str:
    if snapshot is None:
        return "Ready to resume from the last recorded workspace state."

    parts: list[str] = []
    if snapshot.git_repos:
        repo = snapshot.git_repos[0]
        label = repo.branch or (repo.head_commit[:7] if repo.head_commit else "detached")
        parts.append(f"branch '{label}'")
    if snapshot.terminals:
        parts.append(f"{len(snapshot.terminals)} terminal(s)")
    if snapshot.containers:
        running = sum(1 for c in snapshot.containers if c.status == "running")
        parts.append(f"{running}/{len(snapshot.containers)} container(s) active")
    if snapshot.editors:
        open_count = sum(len(e.open_files) for e in snapshot.editors)
        parts.append(f"{open_count} editor file(s)")

    if not parts:
        return f"Workspace '{snapshot.workspace}' v{snapshot.version} restored."
    return f"Workspace '{snapshot.workspace}' v{snapshot.version}: {', '.join(parts)}."


def build_where_left_off(
    git_diff: str = "",
    shell_history: Sequence[str] = (),
    *,
    snapshot: WorkspaceSnapshot | None = None,
) -> list[str]:
    """Generate at most 3 redacted 'Where You Left Off' summary bullets."""
    bullets = [
        redact_secrets(_summarize_diff(git_diff, snapshot)),
        redact_secrets(_summarize_history(shell_history)),
        redact_secrets(_summarize_context(snapshot)),
    ]
    return bullets[:3]
