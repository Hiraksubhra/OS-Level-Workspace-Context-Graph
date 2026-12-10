"""Audit event sinks writing to SQLite and JSONL files."""

from __future__ import annotations

import json
import pathlib
import threading
from collections.abc import Sequence
from typing import Protocol

from wcg.audit.events import AuditEvent
from wcg.store.db import Database


class AuditSink(Protocol):
    """Destination for structured `AuditEvent` records."""

    def write(self, event: AuditEvent) -> None:
        """Persist a single audit event."""
        ...


class SqliteAuditSink:
    """Writes audit events into the SQLite `events` table."""

    def __init__(self, db: Database) -> None:
        self.db = db

    def write(self, event: AuditEvent) -> None:
        """Insert `event` into SQLite."""
        with self.db.write_transaction() as conn:
            conn.execute(
                """
                INSERT INTO events (
                    ts, workspace_name, operation, status, latency_ms,
                    stages_json, warnings_json, detail_json
                )
                VALUES (?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    event.ts,
                    event.workspace,
                    event.operation,
                    event.status,
                    event.latency_ms,
                    json.dumps(event.stages_ms, sort_keys=True),
                    json.dumps(event.warnings),
                    json.dumps(event.detail, sort_keys=True),
                ),
            )

    def query(
        self, *, workspace: str | None = None, limit: int = 50
    ) -> list[AuditEvent]:
        """Return recent audit events, newest first."""
        with self.db.read_transaction() as conn:
            if workspace is None:
                rows = conn.execute(
                    """
                    SELECT ts, workspace_name, operation, status, latency_ms,
                           stages_json, warnings_json, detail_json
                    FROM events
                    ORDER BY id DESC
                    LIMIT ?
                    """,
                    (limit,),
                ).fetchall()
            else:
                rows = conn.execute(
                    """
                    SELECT ts, workspace_name, operation, status, latency_ms,
                           stages_json, warnings_json, detail_json
                    FROM events
                    WHERE workspace_name = ?
                    ORDER BY id DESC
                    LIMIT ?
                    """,
                    (workspace, limit),
                ).fetchall()

        events: list[AuditEvent] = []
        for row in rows:
            events.append(
                AuditEvent(
                    ts=str(row["ts"]),
                    workspace=(
                        str(row["workspace_name"]) if row["workspace_name"] is not None else None
                    ),
                    operation=str(row["operation"]),
                    status=str(row["status"]),
                    latency_ms=float(row["latency_ms"]),
                    stages_ms={
                        str(k): float(v)
                        for k, v in json.loads(str(row["stages_json"])).items()
                    },
                    warnings=[str(w) for w in json.loads(str(row["warnings_json"]))],
                    detail=dict(json.loads(str(row["detail_json"]))),
                )
            )
        return events


class JsonlAuditSink:
    """Appends audit events as JSON lines to a local log file."""

    def __init__(self, path: pathlib.Path | str) -> None:
        self.path = pathlib.Path(path)
        self._lock = threading.Lock()

    def write(self, event: AuditEvent) -> None:
        """Append `event` atomically under an in-process thread lock."""
        line = event.to_json() + "\n"
        with self._lock:
            self.path.parent.mkdir(parents=True, exist_ok=True)
            with self.path.open("a", encoding="utf-8") as fh:
                fh.write(line)

    def read_all(self) -> list[AuditEvent]:
        """Read and validate all events from the JSONL file."""
        if not self.path.is_file():
            return []
        events: list[AuditEvent] = []
        for line in self.path.read_text(encoding="utf-8").splitlines():
            if line.strip():
                events.append(AuditEvent.from_json(line))
        return events


class AuditLogger:
    """Fan-out logger that records each operation once across all configured sinks."""

    def __init__(self, sinks: Sequence[AuditSink] = (), *, enabled: bool = True) -> None:
        self.sinks = list(sinks)
        self.enabled = enabled

    @classmethod
    def default(
        cls, db: Database, jsonl_path: pathlib.Path | str, *, enabled: bool = True
    ) -> AuditLogger:
        """Build the standard dual-sink logger (SQLite + JSONL)."""
        return cls([SqliteAuditSink(db), JsonlAuditSink(jsonl_path)], enabled=enabled)

    def emit(self, event: AuditEvent) -> None:
        """Write `event` to all sinks if logging is enabled."""
        if not self.enabled:
            return
        for sink in self.sinks:
            sink.write(event)
