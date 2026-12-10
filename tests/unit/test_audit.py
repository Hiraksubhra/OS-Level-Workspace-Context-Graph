"""Unit tests for audit event schema and dual-sink (SQLite + JSONL) logging."""

from __future__ import annotations

import pathlib

import pytest

from tests.fixtures.make_sample_repo import make_sample_repo
from wcg.audit import (
    OP_SNAPSHOT,
    OP_SWITCH,
    STATUS_ERROR,
    STATUS_OK,
    AuditEvent,
    JsonlAuditSink,
    SqliteAuditSink,
)
from wcg.config import WcgConfig
from wcg.engine import WorkspaceEngine
from wcg.errors import RestoreError
from wcg.models import TerminalState


class _StubTerminalCollector:
    name = "terminal"

    def __init__(self, cwd: str) -> None:
        self._cwd = cwd

    def collect(self) -> list[TerminalState]:
        return [TerminalState(pid=501, cwd=self._cwd, shell="bash")]


def test_every_operation_writes_one_valid_event_to_sqlite_and_jsonl(
    tmp_path: pathlib.Path,
) -> None:
    repo_dir = make_sample_repo(tmp_path / "repo", branch="main", with_dirty_files=False)
    db_path = tmp_path / "audit.db"
    jsonl_path = tmp_path / "events.jsonl"
    hist_path = tmp_path / ".bash_history"
    hist_path.write_text("pytest -q\n", encoding="utf-8")

    cfg = WcgConfig(db_path=db_path, audit_log_path=jsonl_path)
    engine = WorkspaceEngine(
        cfg,
        terminal_collector=_StubTerminalCollector(str(repo_dir)),
        history_paths=[hist_path],
    )

    # 1. Snapshot -> 1 event
    engine.snapshot("ws1", include_docker=False)
    # 2. Switch -> 1 event
    engine.switch("ws1", include_docker=False, restore_terminals=False)
    # 3. Failing switch -> 1 error event
    with pytest.raises(RestoreError):
        engine.switch("missing", include_docker=False)

    sqlite_events = SqliteAuditSink(engine.db).query(limit=20)
    jsonl_events = JsonlAuditSink(jsonl_path).read_all()

    assert len(sqlite_events) == 3
    assert len(jsonl_events) == 3

    # SQLite returns newest first; JSONL is append order.
    assert [e.operation for e in jsonl_events] == [OP_SNAPSHOT, OP_SWITCH, OP_SWITCH]
    assert [e.status for e in jsonl_events] == [STATUS_OK, STATUS_OK, STATUS_ERROR]

    for ev in jsonl_events:
        roundtrip = AuditEvent.from_json(ev.to_json())
        assert roundtrip == ev
        assert ev.latency_ms >= 0.0

    # Verify disabling audit produces zero additional events.
    quiet_engine = WorkspaceEngine(
        cfg,
        terminal_collector=_StubTerminalCollector(str(repo_dir)),
        audit_enabled=False,
    )
    quiet_engine.snapshot("ws1", include_docker=False)
    assert len(JsonlAuditSink(jsonl_path).read_all()) == 3
