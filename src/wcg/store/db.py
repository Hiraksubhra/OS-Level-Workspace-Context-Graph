"""SQLite database connection management, WAL configuration, and migrations."""

from __future__ import annotations

import importlib.resources
import pathlib
import sqlite3
import time
from collections.abc import Iterator
from contextlib import contextmanager
from datetime import UTC, datetime

from wcg.errors import StoreError


def _split_sql_statements(sql: str) -> list[str]:
    """Split a migration SQL script into individual non-empty statements."""
    lines: list[str] = []
    for line in sql.splitlines():
        stripped = line.strip()
        if stripped.startswith("--") or not stripped:
            continue
        lines.append(line)
    cleaned = "\n".join(lines)
    return [stmt.strip() for stmt in cleaned.split(";") if stmt.strip()]


def _load_migrations() -> list[tuple[str, str]]:
    """Return sorted `(filename, sql)` tuples from the migrations package."""
    pkg = importlib.resources.files("wcg.store.migrations")
    migrations: list[tuple[str, str]] = []
    for entry in pkg.iterdir():
        if entry.name.endswith(".sql"):
            migrations.append((entry.name, entry.read_text(encoding="utf-8")))
    migrations.sort(key=lambda item: item[0])
    return migrations


class Database:
    """Manages SQLite connections, pragmas, transactions, and schema migrations."""

    def __init__(self, db_path: pathlib.Path | str, busy_timeout_ms: int = 5000) -> None:
        self.db_path = pathlib.Path(db_path) if str(db_path) != ":memory:" else pathlib.Path(
            ":memory:"
        )
        self.busy_timeout_ms = busy_timeout_ms
        self._is_memory = str(db_path) == ":memory:"

    def connect(self) -> sqlite3.Connection:
        """Open a configured SQLite connection with WAL mode and foreign keys enabled."""
        if not self._is_memory:
            self.db_path.parent.mkdir(parents=True, exist_ok=True)
        timeout_s = max(5.0, self.busy_timeout_ms / 1000.0)
        conn = sqlite3.connect(
            str(self.db_path),
            timeout=timeout_s,
            isolation_level=None,
            check_same_thread=False,
        )
        conn.row_factory = sqlite3.Row
        try:
            conn.execute(f"PRAGMA busy_timeout = {int(self.busy_timeout_ms)}")
            conn.execute("PRAGMA foreign_keys = ON")
            if not self._is_memory:
                self._enable_wal_with_retry(conn)
                conn.execute("PRAGMA synchronous = NORMAL")
        except sqlite3.Error as exc:
            conn.close()
            raise StoreError(f"Failed to configure SQLite connection: {exc}") from exc
        return conn

    def _enable_wal_with_retry(self, conn: sqlite3.Connection) -> None:
        """Enable WAL mode, retrying briefly if two connections initialize concurrently."""
        deadline = time.monotonic() + max(1.0, self.busy_timeout_ms / 1000.0)
        while True:
            try:
                conn.execute("PRAGMA journal_mode = WAL")
                return
            except sqlite3.OperationalError as exc:
                if "locked" in str(exc).lower() and time.monotonic() < deadline:
                    time.sleep(0.02)
                    continue
                raise

    @contextmanager
    def read_transaction(self) -> Iterator[sqlite3.Connection]:
        """Yield a connection for read-only queries."""
        conn = self.connect()
        try:
            yield conn
        finally:
            conn.close()

    @contextmanager
    def write_transaction(self) -> Iterator[sqlite3.Connection]:
        """Yield a connection inside an explicit `BEGIN IMMEDIATE` write transaction."""
        conn = self.connect()
        try:
            deadline = time.monotonic() + max(1.0, self.busy_timeout_ms / 1000.0)
            while True:
                try:
                    conn.execute("BEGIN IMMEDIATE")
                    break
                except sqlite3.OperationalError as exc:
                    if "locked" in str(exc).lower() and time.monotonic() < deadline:
                        time.sleep(0.01)
                        continue
                    raise
            yield conn
            conn.execute("COMMIT")
        except Exception as exc:
            try:
                if conn.in_transaction:
                    conn.execute("ROLLBACK")
            except sqlite3.Error:
                pass
            if isinstance(exc, StoreError):
                raise
            if isinstance(exc, sqlite3.Error):
                raise StoreError(f"SQLite write transaction failed: {exc}") from exc
            raise
        finally:
            conn.close()

    def initialize(self) -> list[str]:
        """Apply any pending SQL migrations idempotently and return applied migration names."""
        migrations = _load_migrations()
        applied_now: list[str] = []
        with self.write_transaction() as conn:
            conn.execute(
                """
                CREATE TABLE IF NOT EXISTS schema_migrations (
                    version TEXT PRIMARY KEY,
                    applied_at TEXT NOT NULL
                )
                """
            )
            rows = conn.execute("SELECT version FROM schema_migrations").fetchall()
            already_applied = {str(row["version"]) for row in rows}

            for name, sql in migrations:
                if name in already_applied:
                    continue
                for stmt in _split_sql_statements(sql):
                    conn.execute(stmt)
                conn.execute(
                    "INSERT INTO schema_migrations (version, applied_at) VALUES (?, ?)",
                    (name, datetime.now(UTC).isoformat()),
                )
                applied_now.append(name)
        return applied_now
