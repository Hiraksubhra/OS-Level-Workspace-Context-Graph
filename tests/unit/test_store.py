"""Unit tests for SQLite database migrations and snapshot repository."""

from __future__ import annotations

import pathlib
from concurrent.futures import ThreadPoolExecutor

import pytest

from wcg.errors import StoreError
from wcg.models import GitState, TerminalState, WorkspaceSnapshot
from wcg.store.db import Database
from wcg.store.repository import SnapshotRepository


def test_migrations_create_schema_and_are_idempotent(tmp_path: pathlib.Path) -> None:
    db = Database(tmp_path / "test.db")
    first = db.initialize()
    assert "0001_init.sql" in first

    second = db.initialize()
    assert second == []

    with db.read_transaction() as conn:
        mode_row = conn.execute("PRAGMA journal_mode").fetchone()
        assert mode_row is not None
        assert str(mode_row[0]).lower() == "wal"

        tables = {
            str(r["name"])
            for r in conn.execute(
                "SELECT name FROM sqlite_master WHERE type = 'table'"
            ).fetchall()
        }
        expected_tables = {
            "workspaces",
            "snapshots",
            "nodes",
            "edges",
            "events",
            "schema_migrations",
        }
        assert expected_tables <= tables


def test_versioning_and_loading(repo: SnapshotRepository) -> None:
    s1 = repo.save_snapshot(
        WorkspaceSnapshot(
            workspace="alpha",
            terminals=[TerminalState(pid=101, cwd="/tmp/a1")],
            git_repos=[GitState(repo_root="/tmp/a1", branch="main", head_commit="111")],
        )
    )
    assert s1.version == 1

    s2 = repo.save_snapshot(
        WorkspaceSnapshot(
            workspace="alpha",
            terminals=[TerminalState(pid=102, cwd="/tmp/a2")],
            git_repos=[GitState(repo_root="/tmp/a2", branch="dev", head_commit="222")],
        )
    )
    assert s2.version == 2

    latest = repo.load_snapshot("alpha")
    assert latest == s2

    older = repo.load_snapshot("alpha", version=1)
    assert older == s1

    assert repo.load_snapshot("alpha", version=99) is None
    assert repo.load_snapshot("missing") is None

    versions = repo.list_versions("alpha")
    assert [v.version for v in versions] == [2, 1]


def test_graph_nodes_and_edges_persisted_and_pruned(
    tmp_db: Database, repo: SnapshotRepository
) -> None:
    for idx in range(4):
        repo.save_snapshot(
            WorkspaceSnapshot(
                workspace="beta",
                terminals=[TerminalState(pid=200 + idx, cwd="/work/repo")],
                git_repos=[GitState(repo_root="/work/repo", branch="main", head_commit=f"c{idx}")],
            )
        )

    with tmp_db.read_transaction() as conn:
        node_count = conn.execute("SELECT COUNT(*) FROM nodes").fetchone()[0]
        edge_count = conn.execute("SELECT COUNT(*) FROM edges").fetchone()[0]
        assert node_count == 4 * 3  # workspace + terminal + git_repo per snapshot
        assert edge_count == 4 * 3  # 2 owns + 1 in_repo per snapshot

    deleted = repo.prune_versions("beta", keep=2)
    assert deleted == 2
    assert [v.version for v in repo.list_versions("beta")] == [4, 3]

    with tmp_db.read_transaction() as conn:
        snap_count = conn.execute("SELECT COUNT(*) FROM snapshots").fetchone()[0]
        node_count = conn.execute("SELECT COUNT(*) FROM nodes").fetchone()[0]
        assert snap_count == 2
        assert node_count == 2 * 3


def test_active_workspace_and_delete(repo: SnapshotRepository) -> None:
    repo.save_snapshot(WorkspaceSnapshot(workspace="ws-a"))
    repo.save_snapshot(WorkspaceSnapshot(workspace="ws-b"))
    assert repo.get_active_workspace() == "ws-b"

    repo.set_active_workspace("ws-a")
    assert repo.get_active_workspace() == "ws-a"

    summaries = {w.name: w for w in repo.list_workspaces()}
    assert summaries["ws-a"].active is True
    assert summaries["ws-b"].active is False

    with pytest.raises(StoreError):
        repo.set_active_workspace("nonexistent")

    assert repo.delete_workspace("ws-b") is True
    assert repo.delete_workspace("ws-b") is False


def test_two_concurrent_writers(tmp_path: pathlib.Path) -> None:
    db_path = tmp_path / "concurrent.db"
    Database(db_path).initialize()

    def write_batch(worker_id: int) -> list[int]:
        local_repo = SnapshotRepository(Database(db_path, busy_timeout_ms=5000))
        versions: list[int] = []
        for i in range(15):
            snap = local_repo.save_snapshot(
                WorkspaceSnapshot(
                    workspace="shared",
                    terminals=[
                        TerminalState(
                            pid=worker_id * 1000 + i,
                            cwd=f"/tmp/{worker_id}/{i}",
                        )
                    ],
                )
            )
            versions.append(snap.version)
        return versions

    with ThreadPoolExecutor(max_workers=2) as pool:
        f1 = pool.submit(write_batch, 1)
        f2 = pool.submit(write_batch, 2)
        v1 = f1.result()
        v2 = f2.result()

    all_versions = sorted(v1 + v2)
    assert all_versions == list(range(1, 31))
