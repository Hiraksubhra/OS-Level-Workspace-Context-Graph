"""Unit tests for the 'Where You Left Off' summary builder and secret redaction."""

from __future__ import annotations

import pathlib

from wcg.models import GitState, TerminalState, WorkspaceSnapshot
from wcg.summary.where_left_off import (
    REDACTED,
    build_where_left_off,
    read_recent_shell_history,
    redact_secrets,
)

SAMPLE_DIFF = """\
diff --git a/src/auth.py b/src/auth.py
index 1111111..2222222 100644
--- a/src/auth.py
+++ b/src/auth.py
@@ -1,2 +1,5 @@
+def verify_token(tok: str) -> bool:
+    API_KEY = "supersecretvalue12345"
+    return tok == "ghp_1234567890abcdef1234567890"
-old_line = 1
diff --git a/README.md b/README.md
--- a/README.md
+++ b/README.md
@@ -1 +1 @@
+Updated docs
"""


def test_summary_never_exceeds_three_bullets_and_redacts_secrets() -> None:
    history = [
        "export AWS_SECRET_ACCESS_KEY=wJalrXUtnFEMI/K7MDENG/bPxRfiCYEXAMPLEKEY",
        "curl -H 'Authorization: Bearer mysecrettokenvalue123' https://user:pass123@api.local/v1",
        "pytest -q",
        "git status",
    ]
    snap = WorkspaceSnapshot(
        workspace="api",
        version=2,
        terminals=[TerminalState(pid=10, cwd="/tmp/api")],
        git_repos=[GitState(repo_root="/tmp/api", branch="feat/auth", head_commit="abc1234")],
    )
    bullets = build_where_left_off(SAMPLE_DIFF, history, snapshot=snap)

    assert 1 <= len(bullets) <= 3
    joined = "\n".join(bullets)
    assert "supersecretvalue12345" not in joined
    assert "ghp_1234567890abcdef1234567890" not in joined
    assert "wJalrXUtnFEMI" not in joined
    assert "mysecrettokenvalue123" not in joined
    assert "pass123" not in joined
    assert REDACTED in joined


def test_summary_handles_empty_diff_and_empty_history() -> None:
    bullets = build_where_left_off("", [])
    assert 1 <= len(bullets) <= 3
    assert any("No uncommitted git changes" in b for b in bullets)
    assert any("No recent shell commands" in b for b in bullets)


def test_redact_secrets_masks_pem_and_sk_tokens() -> None:
    raw = (
        "OPENAI_KEY=sk-proj1234567890abcdef1234\n"
        "-----BEGIN RSA PRIVATE KEY-----\nMIIEowIBAAKCAQEA\n-----END RSA PRIVATE KEY-----"
    )
    masked = redact_secrets(raw)
    assert "sk-proj1234567890abcdef1234" not in masked
    assert "MIIEowIBAAKCAQEA" not in masked
    assert masked.count(REDACTED) >= 2


def test_read_recent_shell_history_parses_zsh_and_fish(tmp_path: pathlib.Path) -> None:
    zsh_hist = tmp_path / ".zsh_history"
    zsh_hist.write_text(
        ": 1700000001:0;git status\n: 1700000002:0;pytest -q\n",
        encoding="utf-8",
    )
    assert read_recent_shell_history(history_paths=[zsh_hist]) == ["git status", "pytest -q"]

    fish_hist = tmp_path / "fish_history"
    fish_hist.write_text(
        "- cmd: docker ps\n  when: 1700000003\n- cmd: wcg status\n  when: 1700000004\n",
        encoding="utf-8",
    )
    assert read_recent_shell_history(history_paths=[fish_hist]) == ["docker ps", "wcg status"]
