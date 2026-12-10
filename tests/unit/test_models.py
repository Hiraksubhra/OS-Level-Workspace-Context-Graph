"""Unit tests for workspace graph models and JSON serialization."""

from __future__ import annotations

import pytest

from wcg.models import (
    BrowserState,
    BrowserTab,
    BrowserTabGroup,
    ContainerState,
    EditorFile,
    EditorState,
    GitState,
    PortBinding,
    TerminalState,
    WorkspaceSnapshot,
)


def _sample_snapshot() -> WorkspaceSnapshot:
    return WorkspaceSnapshot(
        workspace="backend-api",
        version=3,
        created_at="2026-12-10T12:00:00+00:00",
        terminals=[
            TerminalState(
                pid=4123,
                cwd="/home/dev/projects/api/services",
                cmdline=["bash", "-l"],
                shell="bash",
                children=["pytest"],
                env_hint={"VIRTUAL_ENV": "/home/dev/projects/api/.venv"},
            )
        ],
        git_repos=[
            GitState(
                repo_root="/home/dev/projects/api",
                branch="feat/context-graph",
                head_commit="abcdef1234567890",
                is_detached=False,
                staged=["src/app.py"],
                unstaged=["README.md"],
                untracked=["notes.txt"],
                stash_count=1,
            )
        ],
        containers=[
            ContainerState(
                container_id="c1234567890ab",
                name="api-postgres-1",
                image="postgres:16-alpine",
                status="running",
                compose_project="api",
                compose_service="db",
                working_dir="/home/dev/projects/api",
                ports=[PortBinding(container_port=5432, protocol="tcp", host_port=5432)],
            )
        ],
        editors=[
            EditorState(
                editor="vscode",
                workspace_folders=["/home/dev/projects/api"],
                open_files=[
                    EditorFile(
                        path="/home/dev/projects/api/src/app.py",
                        line=42,
                        column=9,
                        is_dirty=True,
                    )
                ],
                active_file="/home/dev/projects/api/src/app.py",
            )
        ],
        browsers=[
            BrowserState(
                browser="chrome",
                tab_groups=[
                    BrowserTabGroup(
                        group_id="g1",
                        title="Docs",
                        tabs=[
                            BrowserTab(
                                url="https://docs.python.org/3.12/",
                                title="Python 3.12 Documentation",
                                pinned=True,
                            )
                        ],
                    )
                ],
            )
        ],
        warnings=["browser tab 2 omitted"],
        metadata={"session_type": "x11"},
    )


def test_snapshot_json_roundtrip() -> None:
    original = _sample_snapshot()
    raw = original.to_json()
    restored = WorkspaceSnapshot.from_json(raw)
    assert restored == original


def test_snapshot_to_graph_links_entities() -> None:
    snap = _sample_snapshot()
    nodes, edges = snap.to_graph()

    node_types = {n.node_type for n in nodes}
    assert node_types == {"workspace", "terminal", "git_repo", "container", "editor", "browser"}

    edge_types = {e.edge_type for e in edges}
    assert {"owns", "in_repo", "edits_repo"}.issubset(edge_types)


@pytest.mark.parametrize(
    "bad_json",
    [
        "not json",
        "[]",
        "{}",
        '{"workspace": ""}',
        '{"workspace": "ok", "version": "not-an-int"}',
        '{"workspace": "ok", "terminals": "not-a-list"}',
        '{"workspace": "ok", "terminals": [{"pid": true, "cwd": "/tmp"}]}',
    ],
)
def test_from_json_rejects_malformed_input(bad_json: str) -> None:
    with pytest.raises(ValueError):
        WorkspaceSnapshot.from_json(bad_json)
