"""Capture scope filtering helpers for terminals, Git repos, containers, editors, and tabs."""

from __future__ import annotations

import fnmatch
import pathlib
import urllib.parse
from collections.abc import Sequence

from wcg.models import (
    BrowserState,
    BrowserTabGroup,
    ContainerState,
    EditorState,
    GitState,
    TerminalState,
    WorkspaceScope,
    is_subpath,
)


def _norm(raw: str) -> str:
    if raw.startswith("/"):
        return str(pathlib.PurePosixPath(raw))
    return str(pathlib.PurePath(raw))


def matches_any_root(path: str, roots: Sequence[str]) -> bool:
    """Return True if `path` is equal to or nested under any directory in `roots`."""
    return any(is_subpath(path, root) for root in roots)


def filter_terminals(
    terminals: Sequence[TerminalState],
    scope: WorkspaceScope,
    *,
    home_dir: str | None = None,
) -> list[TerminalState]:
    """Filter captured terminals according to `scope`."""
    home = _norm(home_dir or str(pathlib.Path.home()))
    kept: list[TerminalState] = []
    for term in terminals:
        if scope.exclude_home and _norm(term.cwd) == home:
            continue
        if scope.roots and not matches_any_root(term.cwd, scope.roots):
            continue
        kept.append(term)
    return kept


def filter_git_repos(
    repos: Sequence[GitState],
    scope: WorkspaceScope,
) -> list[GitState]:
    """Filter captured Git repositories according to `scope.roots`."""
    if not scope.roots:
        return list(repos)
    return [
        repo
        for repo in repos
        if any(
            is_subpath(repo.repo_root, root) or is_subpath(root, repo.repo_root)
            for root in scope.roots
        )
    ]


def filter_containers(
    containers: Sequence[ContainerState],
    scope: WorkspaceScope,
) -> list[ContainerState]:
    """Filter captured Docker containers by Compose project or working directory root."""
    if scope.compose_projects:
        allowed = set(scope.compose_projects)
        return [c for c in containers if c.compose_project in allowed]
    if scope.roots:
        return [
            c
            for c in containers
            if c.working_dir is not None and matches_any_root(c.working_dir, scope.roots)
        ]
    return list(containers)


def filter_editors(
    editors: Sequence[EditorState],
    scope: WorkspaceScope,
) -> list[EditorState]:
    """Filter editor workspace folders and open files to `scope.roots`."""
    if not scope.roots:
        return list(editors)
    filtered: list[EditorState] = []
    for editor in editors:
        folders = [f for f in editor.workspace_folders if matches_any_root(f, scope.roots)]
        files = [f for f in editor.open_files if matches_any_root(f.path, scope.roots)]
        if not folders and not files:
            continue
        active = (
            editor.active_file
            if editor.active_file and matches_any_root(editor.active_file, scope.roots)
            else (files[0].path if files else None)
        )
        filtered.append(
            EditorState(
                editor=editor.editor,
                workspace_folders=folders,
                open_files=files,
                active_file=active,
            )
        )
    return filtered


def url_matches_pattern(url: str, pattern: str) -> bool:
    """Match a tab URL against a hostname, URL prefix, or glob pattern."""
    pat = pattern.strip().lower()
    if not pat:
        return False
    url_lower = url.lower()
    parsed = urllib.parse.urlparse(url_lower)
    hostname = parsed.hostname or ""
    netloc = parsed.netloc

    if "*" in pat or "?" in pat:
        return fnmatch.fnmatch(url_lower, pat) or fnmatch.fnmatch(netloc, pat)
    if "://" in pat:
        return url_lower.startswith(pat)
    if ":" in pat:
        return netloc == pat or netloc.endswith("." + pat)
    return hostname == pat or hostname.endswith("." + pat)


def filter_browsers(
    browsers: Sequence[BrowserState],
    scope: WorkspaceScope,
) -> list[BrowserState]:
    """Filter captured browser tabs using `scope.url_allow` and `scope.url_deny`."""
    if not scope.url_allow and not scope.url_deny:
        return list(browsers)

    filtered_browsers: list[BrowserState] = []
    for browser in browsers:
        new_groups: list[BrowserTabGroup] = []
        for group in browser.tab_groups:
            kept_tabs = []
            for tab in group.tabs:
                if scope.url_allow and not any(
                    url_matches_pattern(tab.url, pat) for pat in scope.url_allow
                ):
                    continue
                if scope.url_deny and any(
                    url_matches_pattern(tab.url, pat) for pat in scope.url_deny
                ):
                    continue
                kept_tabs.append(tab)
            if kept_tabs:
                new_groups.append(
                    BrowserTabGroup(
                        group_id=group.group_id,
                        title=group.title,
                        tabs=kept_tabs,
                    )
                )
        if new_groups:
            filtered_browsers.append(
                BrowserState(browser=browser.browser, tab_groups=new_groups)
            )
    return filtered_browsers
