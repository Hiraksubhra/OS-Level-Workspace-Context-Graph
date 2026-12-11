"""Unit and integration tests for workspace capture scoping filters."""

from __future__ import annotations

import json
import pathlib

import pytest

from tests.fixtures.make_sample_repo import make_sample_repo
from wcg.capture.scope import (
    filter_browsers,
    filter_containers,
    filter_editors,
    filter_git_repos,
    filter_terminals,
    url_matches_pattern,
)
from wcg.cli import EXIT_OK, main
from wcg.config import WcgConfig
from wcg.engine import WorkspaceEngine
from wcg.models import (
    BrowserState,
    BrowserTab,
    BrowserTabGroup,
    ContainerState,
    EditorFile,
    EditorState,
    GitState,
    TerminalState,
    WorkspaceScope,
)


class _MixedTerminalCollector:
    name = "terminal"

    def __init__(self, cwds: list[str]) -> None:
        self._cwds = cwds

    def collect(self) -> list[TerminalState]:
        return [
            TerminalState(pid=100 + i, cwd=cwd, shell="bash")
            for i, cwd in enumerate(self._cwds)
        ]


class _MixedContainerCollector:
    name = "containers"

    def __init__(self, items: list[ContainerState]) -> None:
        self._items = items

    def collect(self) -> list[ContainerState]:
        return list(self._items)


class _MixedEditorCollector:
    name = "editor"

    def __init__(self, items: list[EditorState]) -> None:
        self._items = items

    def collect(self) -> list[EditorState]:
        return list(self._items)


class _MixedBrowserCollector:
    name = "browser"

    def __init__(self, items: list[BrowserState]) -> None:
        self._items = items

    def collect(self) -> list[BrowserState]:
        return list(self._items)


def test_filter_terminals_and_git_by_root_and_home() -> None:
    scope = WorkspaceScope(roots=["/work/api"], exclude_home=True)
    terms = [
        TerminalState(pid=1, cwd="/home/dev", shell="bash"),
        TerminalState(pid=2, cwd="/work/api/services", shell="bash"),
        TerminalState(pid=3, cwd="/work/other", shell="bash"),
    ]
    kept_terms = filter_terminals(terms, scope, home_dir="/home/dev")
    assert [t.cwd for t in kept_terms] == ["/work/api/services"]

    repos = [
        GitState(repo_root="/work/api", branch="main", head_commit="111"),
        GitState(repo_root="/work/other", branch="main", head_commit="222"),
    ]
    kept_repos = filter_git_repos(repos, scope)
    assert [r.repo_root for r in kept_repos] == ["/work/api"]


def test_filter_containers_by_project_or_root() -> None:
    containers = [
        ContainerState(
            container_id="1",
            name="api-web-1",
            image="nginx:alpine",
            status="running",
            compose_project="api",
            working_dir="/work/api",
        ),
        ContainerState(
            container_id="2",
            name="unrelated-db-1",
            image="postgres:16-alpine",
            status="running",
            compose_project="other",
            working_dir="/work/other",
        ),
    ]
    by_proj = filter_containers(containers, WorkspaceScope(compose_projects=["api"]))
    assert [c.name for c in by_proj] == ["api-web-1"]

    by_root = filter_containers(containers, WorkspaceScope(roots=["/work/other"]))
    assert [c.name for c in by_root] == ["unrelated-db-1"]


def test_filter_editors_and_browsers() -> None:
    editors = [
        EditorState(
            editor="vscode",
            workspace_folders=["/work/api", "/work/other"],
            open_files=[
                EditorFile(path="/work/api/app.py", line=10, column=1),
                EditorFile(path="/work/other/secret.py", line=1, column=1),
            ],
            active_file="/work/other/secret.py",
        ),
        EditorState(
            editor="vscode",
            workspace_folders=["/work/unrelated"],
            open_files=[EditorFile(path="/work/unrelated/x.py", line=1, column=1)],
            active_file="/work/unrelated/x.py",
        ),
    ]
    kept_editors = filter_editors(editors, WorkspaceScope(roots=["/work/api"]))
    assert len(kept_editors) == 1
    assert kept_editors[0].workspace_folders == ["/work/api"]
    assert [f.path for f in kept_editors[0].open_files] == ["/work/api/app.py"]
    assert kept_editors[0].active_file == "/work/api/app.py"

    assert url_matches_pattern("http://localhost:18180/api", "localhost") is True
    assert url_matches_pattern("https://youtube.com/watch?v=1", "localhost") is False
    assert url_matches_pattern("https://docs.python.org/3.12/", "docs.python.org") is True

    browsers = [
        BrowserState(
            browser="chrome",
            tab_groups=[
                BrowserTabGroup(
                    group_id="g1",
                    tabs=[
                        BrowserTab(url="http://localhost:18180", title="API"),
                        BrowserTab(url="https://docs.python.org/3.12/", title="Docs"),
                        BrowserTab(url="https://www.youtube.com/watch?v=abc", title="Video"),
                    ],
                )
            ],
        )
    ]
    kept_browsers = filter_browsers(
        browsers,
        WorkspaceScope(url_allow=["localhost", "docs.python.org"], url_deny=["youtube.com"]),
    )
    assert [t.url for t in kept_browsers[0].tab_groups[0].tabs] == [
        "http://localhost:18180",
        "https://docs.python.org/3.12/",
    ]


def test_engine_and_cli_persist_and_apply_workspace_scope(
    tmp_path: pathlib.Path,
    capsys: pytest.CaptureFixture[str],
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    repo_target = make_sample_repo(tmp_path / "project_a", branch="feat/a", with_dirty_files=False)
    repo_noise = make_sample_repo(tmp_path / "noise_repo", branch="main", with_dirty_files=False)

    db_path = tmp_path / "scoped.db"
    log_path = tmp_path / "scoped_events.jsonl"
    monkeypatch.setenv("WCG_AUDIT_LOG_PATH", str(log_path))

    # Configure scope via CLI `wcg scope`.
    rc_scope = main(
        [
            "--db",
            str(db_path),
            "scope",
            "proj-a",
            "--root",
            str(repo_target),
            "--project",
            "stack-a",
            "--url-allow",
            "localhost",
        ]
    )
    assert rc_scope == EXIT_OK
    assert "Saved capture scope for 'proj-a'" in capsys.readouterr().out

    rc_show = main(["--db", str(db_path), "scope", "proj-a", "--show"])
    assert rc_show == EXIT_OK
    shown = json.loads(capsys.readouterr().out)
    assert shown["compose_projects"] == ["stack-a"]

    cfg = WcgConfig(db_path=db_path, audit_log_path=log_path)
    engine = WorkspaceEngine(
        cfg,
        terminal_collector=_MixedTerminalCollector([str(repo_target), str(repo_noise)]),
        container_collector=_MixedContainerCollector(
            [
                ContainerState(
                    container_id="1",
                    name="stack-a-web-1",
                    image="nginx:alpine",
                    status="running",
                    compose_project="stack-a",
                ),
                ContainerState(
                    container_id="2",
                    name="unrelated-1",
                    image="redis:alpine",
                    status="running",
                    compose_project="other-stack",
                ),
            ]
        ),
        editor_collector=_MixedEditorCollector(
            [
                EditorState(
                    editor="vscode",
                    workspace_folders=[str(repo_target), str(repo_noise)],
                    open_files=[
                        EditorFile(path=str(repo_target / "app.py"), line=2, column=1),
                        EditorFile(path=str(repo_noise / "app.py"), line=1, column=1),
                    ],
                )
            ]
        ),
        browser_collector=_MixedBrowserCollector(
            [
                BrowserState(
                    browser="chrome",
                    tab_groups=[
                        BrowserTabGroup(
                            group_id="g1",
                            tabs=[
                                BrowserTab(url="http://localhost:8080"),
                                BrowserTab(url="https://news.ycombinator.com/"),
                            ],
                        )
                    ],
                )
            ]
        ),
    )

    res = engine.snapshot("proj-a")
    snap = res.snapshot
    assert [t.cwd for t in snap.terminals] == [str(repo_target)]
    assert [pathlib.Path(g.repo_root).resolve() for g in snap.git_repos] == [
        repo_target.resolve()
    ]
    assert [c.name for c in snap.containers] == ["stack-a-web-1"]
    assert [f.path for f in snap.editors[0].open_files] == [str(repo_target / "app.py")]
    assert [t.url for t in snap.browsers[0].tab_groups[0].tabs] == ["http://localhost:8080"]

    rc_clear = main(["--db", str(db_path), "scope", "proj-a", "--clear"])
    assert rc_clear == EXIT_OK
    cleared = engine.get_scope("proj-a")
    assert cleared is not None and cleared.is_empty is True
