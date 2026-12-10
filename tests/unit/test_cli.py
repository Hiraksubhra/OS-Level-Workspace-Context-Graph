"""Unit tests for the `wcg` CLI commands and exit codes."""

from __future__ import annotations

import json
import pathlib

import pytest

from tests.fixtures.make_sample_repo import make_sample_repo
from wcg.cli import EXIT_ERROR, EXIT_OK, build_parser, main


def test_help_exits_zero(capsys: pytest.CaptureFixture[str]) -> None:
    parser = build_parser()
    with pytest.raises(SystemExit) as exc_info:
        parser.parse_args(["--help"])
    assert exc_info.value.code == 0
    out = capsys.readouterr().out
    assert "snapshot" in out
    assert "switch" in out
    assert "status" in out


def test_cli_snapshot_status_and_missing_switch(
    tmp_path: pathlib.Path,
    capsys: pytest.CaptureFixture[str],
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    db_path = tmp_path / "cli.db"
    monkeypatch.setenv("WCG_AUDIT_LOG_PATH", str(tmp_path / "events.jsonl"))
    repo_dir = make_sample_repo(tmp_path / "repo", branch="main", with_dirty_files=False)

    rc_snap = main(
        ["--db", str(db_path), "snapshot", "demo", "--cwd", str(repo_dir), "--no-docker"]
    )
    assert rc_snap == EXIT_OK
    assert "Saved snapshot 'demo' v1" in capsys.readouterr().out

    rc_status = main(["--db", str(db_path), "status", "--json"])
    assert rc_status == EXIT_OK
    payload = json.loads(capsys.readouterr().out)
    assert payload["active_workspace"] == "demo"
    assert len(payload["workspaces"]) == 1
    assert payload["workspaces"][0]["name"] == "demo"

    rc_logs = main(["--db", str(db_path), "logs", "--json"])
    assert rc_logs == EXIT_OK
    events = json.loads(capsys.readouterr().out)
    assert len(events) == 1
    assert events[0]["operation"] == "snapshot"

    rc_missing = main(["--db", str(db_path), "switch", "does-not-exist", "--no-docker"])
    assert rc_missing == EXIT_ERROR
    assert "Snapshot not found" in capsys.readouterr().err
