"""Shared pytest fixtures for `wcg` tests."""

from __future__ import annotations

import pathlib

import pytest

from wcg.store.db import Database
from wcg.store.repository import SnapshotRepository


@pytest.fixture()
def tmp_db(tmp_path: pathlib.Path) -> Database:
    """Create and initialize a temporary file-backed SQLite database."""
    db = Database(tmp_path / "wcg.db")
    db.initialize()
    return db


@pytest.fixture()
def repo(tmp_db: Database) -> SnapshotRepository:
    """Return a SnapshotRepository backed by a temporary initialized database."""
    return SnapshotRepository(tmp_db)
