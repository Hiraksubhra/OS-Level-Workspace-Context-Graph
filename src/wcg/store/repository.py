"""Repository operations for versioned workspace snapshots and graph data."""

from __future__ import annotations

import dataclasses
import json

from wcg.errors import StoreError
from wcg.models import WorkspaceScope, WorkspaceSnapshot, utc_now_iso
from wcg.store.db import Database


@dataclasses.dataclass(frozen=True, slots=True)
class WorkspaceSummary:
    """Summary metadata for a stored workspace."""

    name: str
    latest_version: int
    snapshot_count: int
    created_at: str
    updated_at: str
    active: bool


@dataclasses.dataclass(frozen=True, slots=True)
class SnapshotMeta:
    """Version metadata for a stored snapshot."""

    workspace: str
    version: int
    created_at: str
    schema_version: int
    size_bytes: int


class SnapshotRepository:
    """High-level CRUD and versioning operations over the SQLite context store."""

    def __init__(self, db: Database) -> None:
        self.db = db

    def save_snapshot(
        self, snapshot: WorkspaceSnapshot, *, set_active: bool = True
    ) -> WorkspaceSnapshot:
        """Persist `snapshot` as the next sequential version for its workspace."""
        if not snapshot.workspace.strip():
            raise StoreError("Workspace name must not be empty")

        now = utc_now_iso()
        with self.db.write_transaction() as conn:
            existing_ws = conn.execute(
                "SELECT name FROM workspaces WHERE name = ?",
                (snapshot.workspace,),
            ).fetchone()
            if existing_ws is None:
                conn.execute(
                    """
                    INSERT INTO workspaces (name, created_at, updated_at, active)
                    VALUES (?, ?, ?, 0)
                    """,
                    (snapshot.workspace, now, now),
                )
            else:
                conn.execute(
                    "UPDATE workspaces SET updated_at = ? WHERE name = ?",
                    (now, snapshot.workspace),
                )

            if set_active:
                conn.execute("UPDATE workspaces SET active = 0")
                conn.execute(
                    "UPDATE workspaces SET active = 1 WHERE name = ?",
                    (snapshot.workspace,),
                )

            row = conn.execute(
                """
                SELECT COALESCE(MAX(version), 0) AS max_ver
                FROM snapshots
                WHERE workspace_name = ?
                """,
                (snapshot.workspace,),
            ).fetchone()
            next_version = int(row["max_ver"]) + 1 if row is not None else 1

            persisted = WorkspaceSnapshot(
                workspace=snapshot.workspace,
                version=next_version,
                created_at=snapshot.created_at,
                schema_version=snapshot.schema_version,
                terminals=list(snapshot.terminals),
                git_repos=list(snapshot.git_repos),
                containers=list(snapshot.containers),
                editors=list(snapshot.editors),
                browsers=list(snapshot.browsers),
                warnings=list(snapshot.warnings),
                metadata=dict(snapshot.metadata),
            )
            payload_json = persisted.to_json()
            size_bytes = len(payload_json.encode("utf-8"))

            cursor = conn.execute(
                """
                INSERT INTO snapshots (
                    workspace_name, version, created_at, schema_version, payload_json, size_bytes
                )
                VALUES (?, ?, ?, ?, ?, ?)
                """,
                (
                    persisted.workspace,
                    persisted.version,
                    persisted.created_at,
                    persisted.schema_version,
                    payload_json,
                    size_bytes,
                ),
            )
            snapshot_id = int(cursor.lastrowid or 0)

            nodes, edges = persisted.to_graph()
            conn.executemany(
                """
                INSERT INTO nodes (snapshot_id, node_key, node_type, label, attrs_json)
                VALUES (?, ?, ?, ?, ?)
                """,
                [
                    (
                        snapshot_id,
                        n.node_key,
                        n.node_type,
                        n.label,
                        json.dumps(n.attrs, sort_keys=True),
                    )
                    for n in nodes
                ],
            )
            conn.executemany(
                """
                INSERT INTO edges (snapshot_id, src_key, dst_key, edge_type, attrs_json)
                VALUES (?, ?, ?, ?, ?)
                """,
                [
                    (
                        snapshot_id,
                        e.src_key,
                        e.dst_key,
                        e.edge_type,
                        json.dumps(e.attrs, sort_keys=True),
                    )
                    for e in edges
                ],
            )
        return persisted

    def load_snapshot(
        self, workspace: str, version: int | None = None
    ) -> WorkspaceSnapshot | None:
        """Load the latest snapshot (or a specific `version`) for `workspace`."""
        with self.db.read_transaction() as conn:
            if version is None:
                row = conn.execute(
                    """
                    SELECT payload_json
                    FROM snapshots
                    WHERE workspace_name = ?
                    ORDER BY version DESC
                    LIMIT 1
                    """,
                    (workspace,),
                ).fetchone()
            else:
                row = conn.execute(
                    """
                    SELECT payload_json
                    FROM snapshots
                    WHERE workspace_name = ? AND version = ?
                    """,
                    (workspace, version),
                ).fetchone()
        if row is None:
            return None
        try:
            return WorkspaceSnapshot.from_json(str(row["payload_json"]))
        except ValueError as exc:
            raise StoreError(f"Corrupt snapshot payload for '{workspace}': {exc}") from exc

    def list_workspaces(self) -> list[WorkspaceSummary]:
        """Return all workspaces ordered by most recently updated."""
        with self.db.read_transaction() as conn:
            rows = conn.execute(
                """
                SELECT
                    w.name,
                    w.created_at,
                    w.updated_at,
                    w.active,
                    COALESCE(MAX(s.version), 0) AS latest_version,
                    COUNT(s.id) AS snapshot_count
                FROM workspaces w
                LEFT JOIN snapshots s ON s.workspace_name = w.name
                GROUP BY w.name, w.created_at, w.updated_at, w.active
                ORDER BY w.updated_at DESC, w.name ASC
                """
            ).fetchall()
        return [
            WorkspaceSummary(
                name=str(r["name"]),
                latest_version=int(r["latest_version"]),
                snapshot_count=int(r["snapshot_count"]),
                created_at=str(r["created_at"]),
                updated_at=str(r["updated_at"]),
                active=bool(r["active"]),
            )
            for r in rows
        ]

    def list_versions(self, workspace: str) -> list[SnapshotMeta]:
        """List stored snapshot versions for `workspace`, newest first."""
        with self.db.read_transaction() as conn:
            rows = conn.execute(
                """
                SELECT workspace_name, version, created_at, schema_version, size_bytes
                FROM snapshots
                WHERE workspace_name = ?
                ORDER BY version DESC
                """,
                (workspace,),
            ).fetchall()
        return [
            SnapshotMeta(
                workspace=str(r["workspace_name"]),
                version=int(r["version"]),
                created_at=str(r["created_at"]),
                schema_version=int(r["schema_version"]),
                size_bytes=int(r["size_bytes"]),
            )
            for r in rows
        ]

    def get_active_workspace(self) -> str | None:
        """Return the name of the currently active workspace, if any."""
        with self.db.read_transaction() as conn:
            row = conn.execute(
                "SELECT name FROM workspaces WHERE active = 1 LIMIT 1"
            ).fetchone()
        return str(row["name"]) if row is not None else None

    def set_active_workspace(self, workspace: str) -> None:
        """Mark `workspace` as the active workspace."""
        with self.db.write_transaction() as conn:
            row = conn.execute(
                "SELECT name FROM workspaces WHERE name = ?",
                (workspace,),
            ).fetchone()
            if row is None:
                raise StoreError(f"Workspace '{workspace}' does not exist")
            conn.execute("UPDATE workspaces SET active = 0")
            conn.execute(
                "UPDATE workspaces SET active = 1, updated_at = ? WHERE name = ?",
                (utc_now_iso(), workspace),
            )

    def prune_versions(self, workspace: str, keep: int) -> int:
        """Delete older snapshot versions for `workspace`, retaining the newest `keep`."""
        if keep < 0:
            raise ValueError("`keep` must be non-negative")
        with self.db.write_transaction() as conn:
            rows = conn.execute(
                """
                SELECT id
                FROM snapshots
                WHERE workspace_name = ?
                ORDER BY version DESC
                """,
                (workspace,),
            ).fetchall()
            to_delete = [int(r["id"]) for r in rows[keep:]]
            if not to_delete:
                return 0
            placeholders = ",".join("?" for _ in to_delete)
            conn.execute(
                f"DELETE FROM snapshots WHERE id IN ({placeholders})",
                tuple(to_delete),
            )
            return len(to_delete)

    def delete_workspace(self, workspace: str) -> bool:
        """Delete `workspace` and all its snapshots/graph records."""
        with self.db.write_transaction() as conn:
            cursor = conn.execute(
                "DELETE FROM workspaces WHERE name = ?",
                (workspace,),
            )
            return cursor.rowcount > 0

    def get_scope(self, workspace: str) -> WorkspaceScope | None:
        """Load the saved capture scope for `workspace`, or `None` if unknown."""
        with self.db.read_transaction() as conn:
            row = conn.execute(
                "SELECT scope_json FROM workspaces WHERE name = ?",
                (workspace,),
            ).fetchone()
        if row is None:
            return None
        try:
            return WorkspaceScope.from_json(str(row["scope_json"]))
        except ValueError as exc:
            raise StoreError(f"Corrupt scope payload for '{workspace}': {exc}") from exc

    def set_scope(self, workspace: str, scope: WorkspaceScope) -> None:
        """Save capture scope for `workspace`, creating the workspace row if needed."""
        if not workspace.strip():
            raise StoreError("Workspace name must not be empty")
        now = utc_now_iso()
        scope_json = scope.to_json()
        with self.db.write_transaction() as conn:
            existing = conn.execute(
                "SELECT name FROM workspaces WHERE name = ?",
                (workspace,),
            ).fetchone()
            if existing is None:
                conn.execute(
                    """
                    INSERT INTO workspaces (name, created_at, updated_at, active, scope_json)
                    VALUES (?, ?, ?, 0, ?)
                    """,
                    (workspace, now, now, scope_json),
                )
            else:
                conn.execute(
                    "UPDATE workspaces SET scope_json = ?, updated_at = ? WHERE name = ?",
                    (scope_json, now, workspace),
                )
