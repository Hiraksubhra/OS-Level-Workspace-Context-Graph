"""Data models and JSON/graph serialization for Workspace Context Graph."""

from __future__ import annotations

import dataclasses
import json
import pathlib
from collections.abc import Mapping
from datetime import UTC, datetime
from typing import Any

SCHEMA_VERSION = 1


def utc_now_iso() -> str:
    """Return the current UTC timestamp in ISO-8601 format."""
    return datetime.now(UTC).isoformat()


def _require_str(data: Mapping[str, Any], key: str, *, allow_empty: bool = True) -> str:
    val = data.get(key)
    if not isinstance(val, str):
        raise ValueError(f"Expected string for '{key}', got {type(val).__name__}")
    if not allow_empty and not val.strip():
        raise ValueError(f"Expected non-empty string for '{key}'")
    return val


def _optional_str(data: Mapping[str, Any], key: str) -> str | None:
    val = data.get(key)
    if val is None:
        return None
    if not isinstance(val, str):
        raise ValueError(f"Expected string or null for '{key}', got {type(val).__name__}")
    return val


def _require_int(data: Mapping[str, Any], key: str) -> int:
    val = data.get(key)
    if isinstance(val, bool) or not isinstance(val, int):
        raise ValueError(f"Expected int for '{key}', got {type(val).__name__}")
    return val


def _require_bool(data: Mapping[str, Any], key: str, default: bool = False) -> bool:
    if key not in data:
        return default
    val = data[key]
    if not isinstance(val, bool):
        raise ValueError(f"Expected bool for '{key}', got {type(val).__name__}")
    return val


def _require_str_list(data: Mapping[str, Any], key: str) -> list[str]:
    if key not in data:
        return []
    val = data[key]
    if not isinstance(val, list) or not all(isinstance(item, str) for item in val):
        raise ValueError(f"Expected list[str] for '{key}'")
    return list(val)


def _require_mapping_list(data: Mapping[str, Any], key: str) -> list[Mapping[str, Any]]:
    if key not in data:
        return []
    val = data[key]
    if not isinstance(val, list) or not all(isinstance(item, Mapping) for item in val):
        raise ValueError(f"Expected list[object] for '{key}'")
    return list(val)


def is_subpath(child: str, parent: str) -> bool:
    """Check whether `child` is equal to or nested inside `parent`."""
    if not child or not parent:
        return False
    if child.startswith("/") and parent.startswith("/"):
        c_posix = pathlib.PurePosixPath(child)
        p_posix = pathlib.PurePosixPath(parent)
        return c_posix == p_posix or c_posix.is_relative_to(p_posix)
    try:
        c_path = pathlib.PurePath(child)
        p_path = pathlib.PurePath(parent)
        return c_path == p_path or c_path.is_relative_to(p_path)
    except ValueError:
        return False


_is_subpath = is_subpath


@dataclasses.dataclass(slots=True)
class TerminalState:
    """Captured state of an interactive shell or terminal process."""

    pid: int
    cwd: str
    cmdline: list[str] = dataclasses.field(default_factory=list)
    shell: str = ""
    children: list[str] = dataclasses.field(default_factory=list)
    env_hint: dict[str, str] = dataclasses.field(default_factory=dict)

    def to_dict(self) -> dict[str, Any]:
        return {
            "pid": self.pid,
            "cwd": self.cwd,
            "cmdline": list(self.cmdline),
            "shell": self.shell,
            "children": list(self.children),
            "env_hint": dict(self.env_hint),
        }

    @classmethod
    def from_dict(cls, data: Mapping[str, Any]) -> TerminalState:
        raw_env = data.get("env_hint", {})
        if not isinstance(raw_env, Mapping) or not all(
            isinstance(k, str) and isinstance(v, str) for k, v in raw_env.items()
        ):
            raise ValueError("Expected dict[str, str] for 'env_hint'")
        return cls(
            pid=_require_int(data, "pid"),
            cwd=_require_str(data, "cwd"),
            cmdline=_require_str_list(data, "cmdline"),
            shell=_require_str(data, "shell") if "shell" in data else "",
            children=_require_str_list(data, "children"),
            env_hint=dict(raw_env),
        )


@dataclasses.dataclass(slots=True)
class GitState:
    """Captured Git repository state for a workspace directory."""

    repo_root: str
    branch: str | None
    head_commit: str
    is_detached: bool = False
    staged: list[str] = dataclasses.field(default_factory=list)
    unstaged: list[str] = dataclasses.field(default_factory=list)
    untracked: list[str] = dataclasses.field(default_factory=list)
    stash_count: int = 0

    def to_dict(self) -> dict[str, Any]:
        return {
            "repo_root": self.repo_root,
            "branch": self.branch,
            "head_commit": self.head_commit,
            "is_detached": self.is_detached,
            "staged": list(self.staged),
            "unstaged": list(self.unstaged),
            "untracked": list(self.untracked),
            "stash_count": self.stash_count,
        }

    @classmethod
    def from_dict(cls, data: Mapping[str, Any]) -> GitState:
        stash_count = _require_int(data, "stash_count") if "stash_count" in data else 0
        return cls(
            repo_root=_require_str(data, "repo_root", allow_empty=False),
            branch=_optional_str(data, "branch"),
            head_commit=_require_str(data, "head_commit"),
            is_detached=_require_bool(data, "is_detached"),
            staged=_require_str_list(data, "staged"),
            unstaged=_require_str_list(data, "unstaged"),
            untracked=_require_str_list(data, "untracked"),
            stash_count=stash_count,
        )


@dataclasses.dataclass(slots=True)
class PortBinding:
    """Published container port mapping."""

    container_port: int
    protocol: str = "tcp"
    host_ip: str = "0.0.0.0"
    host_port: int = 0

    def to_dict(self) -> dict[str, Any]:
        return {
            "container_port": self.container_port,
            "protocol": self.protocol,
            "host_ip": self.host_ip,
            "host_port": self.host_port,
        }

    @classmethod
    def from_dict(cls, data: Mapping[str, Any]) -> PortBinding:
        return cls(
            container_port=_require_int(data, "container_port"),
            protocol=_require_str(data, "protocol") if "protocol" in data else "tcp",
            host_ip=_require_str(data, "host_ip") if "host_ip" in data else "0.0.0.0",
            host_port=_require_int(data, "host_port") if "host_port" in data else 0,
        )


@dataclasses.dataclass(slots=True)
class ContainerState:
    """Captured Docker container and Compose metadata."""

    container_id: str
    name: str
    image: str
    status: str
    compose_project: str | None = None
    compose_service: str | None = None
    working_dir: str | None = None
    ports: list[PortBinding] = dataclasses.field(default_factory=list)

    def to_dict(self) -> dict[str, Any]:
        return {
            "container_id": self.container_id,
            "name": self.name,
            "image": self.image,
            "status": self.status,
            "compose_project": self.compose_project,
            "compose_service": self.compose_service,
            "working_dir": self.working_dir,
            "ports": [p.to_dict() for p in self.ports],
        }

    @classmethod
    def from_dict(cls, data: Mapping[str, Any]) -> ContainerState:
        ports = [PortBinding.from_dict(p) for p in _require_mapping_list(data, "ports")]
        return cls(
            container_id=_require_str(data, "container_id", allow_empty=False),
            name=_require_str(data, "name", allow_empty=False),
            image=_require_str(data, "image"),
            status=_require_str(data, "status", allow_empty=False),
            compose_project=_optional_str(data, "compose_project"),
            compose_service=_optional_str(data, "compose_service"),
            working_dir=_optional_str(data, "working_dir"),
            ports=ports,
        )


@dataclasses.dataclass(slots=True)
class EditorFile:
    """Open file and cursor location inside an editor."""

    path: str
    line: int = 1
    column: int = 1
    is_dirty: bool = False

    def to_dict(self) -> dict[str, Any]:
        return {
            "path": self.path,
            "line": self.line,
            "column": self.column,
            "is_dirty": self.is_dirty,
        }

    @classmethod
    def from_dict(cls, data: Mapping[str, Any]) -> EditorFile:
        return cls(
            path=_require_str(data, "path", allow_empty=False),
            line=_require_int(data, "line") if "line" in data else 1,
            column=_require_int(data, "column") if "column" in data else 1,
            is_dirty=_require_bool(data, "is_dirty"),
        )


@dataclasses.dataclass(slots=True)
class EditorState:
    """Captured editor window state."""

    editor: str = "vscode"
    workspace_folders: list[str] = dataclasses.field(default_factory=list)
    open_files: list[EditorFile] = dataclasses.field(default_factory=list)
    active_file: str | None = None

    def to_dict(self) -> dict[str, Any]:
        return {
            "editor": self.editor,
            "workspace_folders": list(self.workspace_folders),
            "open_files": [f.to_dict() for f in self.open_files],
            "active_file": self.active_file,
        }

    @classmethod
    def from_dict(cls, data: Mapping[str, Any]) -> EditorState:
        files = [EditorFile.from_dict(f) for f in _require_mapping_list(data, "open_files")]
        return cls(
            editor=_require_str(data, "editor") if "editor" in data else "vscode",
            workspace_folders=_require_str_list(data, "workspace_folders"),
            open_files=files,
            active_file=_optional_str(data, "active_file"),
        )


@dataclasses.dataclass(slots=True)
class BrowserTab:
    """Single browser tab entry."""

    url: str
    title: str = ""
    pinned: bool = False

    def to_dict(self) -> dict[str, Any]:
        return {
            "url": self.url,
            "title": self.title,
            "pinned": self.pinned,
        }

    @classmethod
    def from_dict(cls, data: Mapping[str, Any]) -> BrowserTab:
        return cls(
            url=_require_str(data, "url", allow_empty=False),
            title=_require_str(data, "title") if "title" in data else "",
            pinned=_require_bool(data, "pinned"),
        )


@dataclasses.dataclass(slots=True)
class BrowserTabGroup:
    """Logical group of browser tabs."""

    group_id: str
    title: str = ""
    tabs: list[BrowserTab] = dataclasses.field(default_factory=list)

    def to_dict(self) -> dict[str, Any]:
        return {
            "group_id": self.group_id,
            "title": self.title,
            "tabs": [t.to_dict() for t in self.tabs],
        }

    @classmethod
    def from_dict(cls, data: Mapping[str, Any]) -> BrowserTabGroup:
        tabs = [BrowserTab.from_dict(t) for t in _require_mapping_list(data, "tabs")]
        return cls(
            group_id=_require_str(data, "group_id", allow_empty=False),
            title=_require_str(data, "title") if "title" in data else "",
            tabs=tabs,
        )


@dataclasses.dataclass(slots=True)
class BrowserState:
    """Captured browser tab groups."""

    browser: str = "chrome"
    tab_groups: list[BrowserTabGroup] = dataclasses.field(default_factory=list)

    def to_dict(self) -> dict[str, Any]:
        return {
            "browser": self.browser,
            "tab_groups": [g.to_dict() for g in self.tab_groups],
        }

    @classmethod
    def from_dict(cls, data: Mapping[str, Any]) -> BrowserState:
        groups = [BrowserTabGroup.from_dict(g) for g in _require_mapping_list(data, "tab_groups")]
        return cls(
            browser=_require_str(data, "browser") if "browser" in data else "chrome",
            tab_groups=groups,
        )


@dataclasses.dataclass(frozen=True, slots=True)
class GraphNode:
    """Normalized node in the workspace context graph."""

    node_key: str
    node_type: str
    label: str
    attrs: dict[str, Any] = dataclasses.field(default_factory=dict)


@dataclasses.dataclass(frozen=True, slots=True)
class GraphEdge:
    """Directed relationship between two context graph nodes."""

    src_key: str
    dst_key: str
    edge_type: str
    attrs: dict[str, Any] = dataclasses.field(default_factory=dict)


@dataclasses.dataclass(slots=True)
class WorkspaceSnapshot:
    """Complete captured state of a developer workspace."""

    workspace: str
    version: int = 1
    created_at: str = dataclasses.field(default_factory=utc_now_iso)
    schema_version: int = SCHEMA_VERSION
    terminals: list[TerminalState] = dataclasses.field(default_factory=list)
    git_repos: list[GitState] = dataclasses.field(default_factory=list)
    containers: list[ContainerState] = dataclasses.field(default_factory=list)
    editors: list[EditorState] = dataclasses.field(default_factory=list)
    browsers: list[BrowserState] = dataclasses.field(default_factory=list)
    warnings: list[str] = dataclasses.field(default_factory=list)
    metadata: dict[str, Any] = dataclasses.field(default_factory=dict)

    def to_dict(self) -> dict[str, Any]:
        """Serialize snapshot to a JSON-compatible dictionary."""
        return {
            "workspace": self.workspace,
            "version": self.version,
            "created_at": self.created_at,
            "schema_version": self.schema_version,
            "terminals": [t.to_dict() for t in self.terminals],
            "git_repos": [g.to_dict() for g in self.git_repos],
            "containers": [c.to_dict() for c in self.containers],
            "editors": [e.to_dict() for e in self.editors],
            "browsers": [b.to_dict() for b in self.browsers],
            "warnings": list(self.warnings),
            "metadata": dict(self.metadata),
        }

    @classmethod
    def from_dict(cls, data: Mapping[str, Any]) -> WorkspaceSnapshot:
        """Deserialize and validate a snapshot dictionary."""
        if not isinstance(data, Mapping):
            raise ValueError("Snapshot payload must be a mapping")
        workspace = _require_str(data, "workspace", allow_empty=False)
        version = _require_int(data, "version") if "version" in data else 1
        created_at = _require_str(data, "created_at") if "created_at" in data else utc_now_iso()
        schema_version = (
            _require_int(data, "schema_version") if "schema_version" in data else SCHEMA_VERSION
        )
        metadata = data.get("metadata", {})
        if not isinstance(metadata, Mapping):
            raise ValueError("Expected object for 'metadata'")

        return cls(
            workspace=workspace,
            version=version,
            created_at=created_at,
            schema_version=schema_version,
            terminals=[
                TerminalState.from_dict(t) for t in _require_mapping_list(data, "terminals")
            ],
            git_repos=[GitState.from_dict(g) for g in _require_mapping_list(data, "git_repos")],
            containers=[
                ContainerState.from_dict(c) for c in _require_mapping_list(data, "containers")
            ],
            editors=[EditorState.from_dict(e) for e in _require_mapping_list(data, "editors")],
            browsers=[BrowserState.from_dict(b) for b in _require_mapping_list(data, "browsers")],
            warnings=_require_str_list(data, "warnings"),
            metadata=dict(metadata),
        )

    def to_json(self) -> str:
        """Serialize snapshot to JSON."""
        return json.dumps(self.to_dict(), sort_keys=True)

    @classmethod
    def from_json(cls, raw: str) -> WorkspaceSnapshot:
        """Deserialize and validate snapshot from a JSON string."""
        try:
            parsed = json.loads(raw)
        except json.JSONDecodeError as exc:
            raise ValueError(f"Invalid snapshot JSON: {exc}") from exc
        if not isinstance(parsed, Mapping):
            raise ValueError("Snapshot JSON must decode to a JSON object")
        return cls.from_dict(parsed)

    def to_graph(self) -> tuple[list[GraphNode], list[GraphEdge]]:
        """Project this snapshot into normalized context-graph nodes and edges."""
        ws_key = f"workspace:{self.workspace}"
        nodes: list[GraphNode] = [
            GraphNode(
                node_key=ws_key,
                node_type="workspace",
                label=self.workspace,
                attrs={"version": self.version, "created_at": self.created_at},
            )
        ]
        edges: list[GraphEdge] = []

        repo_keys: dict[str, str] = {}
        for idx, repo in enumerate(self.git_repos):
            key = f"git:{idx}:{repo.repo_root}"
            repo_keys[repo.repo_root] = key
            nodes.append(
                GraphNode(
                    node_key=key,
                    node_type="git_repo",
                    label=repo.repo_root,
                    attrs={
                        "branch": repo.branch,
                        "head_commit": repo.head_commit,
                        "is_detached": repo.is_detached,
                        "dirty_count": (
                            len(repo.staged) + len(repo.unstaged) + len(repo.untracked)
                        ),
                    },
                )
            )
            edges.append(GraphEdge(src_key=ws_key, dst_key=key, edge_type="owns"))

        for idx, term in enumerate(self.terminals):
            key = f"terminal:{idx}:{term.pid}"
            nodes.append(
                GraphNode(
                    node_key=key,
                    node_type="terminal",
                    label=term.cwd,
                    attrs={"pid": term.pid, "shell": term.shell, "cmdline": term.cmdline},
                )
            )
            edges.append(GraphEdge(src_key=ws_key, dst_key=key, edge_type="owns"))
            for repo_root, r_key in repo_keys.items():
                if _is_subpath(term.cwd, repo_root):
                    edges.append(GraphEdge(src_key=key, dst_key=r_key, edge_type="in_repo"))

        for idx, container in enumerate(self.containers):
            key = f"container:{idx}:{container.name}"
            nodes.append(
                GraphNode(
                    node_key=key,
                    node_type="container",
                    label=container.name,
                    attrs={
                        "container_id": container.container_id,
                        "image": container.image,
                        "status": container.status,
                        "compose_project": container.compose_project,
                    },
                )
            )
            edges.append(GraphEdge(src_key=ws_key, dst_key=key, edge_type="owns"))
            if container.working_dir:
                for repo_root, r_key in repo_keys.items():
                    if _is_subpath(container.working_dir, repo_root):
                        edges.append(GraphEdge(src_key=key, dst_key=r_key, edge_type="in_repo"))

        for idx, editor in enumerate(self.editors):
            key = f"editor:{idx}:{editor.editor}"
            nodes.append(
                GraphNode(
                    node_key=key,
                    node_type="editor",
                    label=editor.editor,
                    attrs={
                        "workspace_folders": editor.workspace_folders,
                        "open_file_count": len(editor.open_files),
                        "active_file": editor.active_file,
                    },
                )
            )
            edges.append(GraphEdge(src_key=ws_key, dst_key=key, edge_type="owns"))
            for folder in editor.workspace_folders:
                for repo_root, r_key in repo_keys.items():
                    if _is_subpath(folder, repo_root) or _is_subpath(repo_root, folder):
                        edges.append(GraphEdge(src_key=key, dst_key=r_key, edge_type="edits_repo"))

        for idx, browser in enumerate(self.browsers):
            key = f"browser:{idx}:{browser.browser}"
            nodes.append(
                GraphNode(
                    node_key=key,
                    node_type="browser",
                    label=browser.browser,
                    attrs={"tab_group_count": len(browser.tab_groups)},
                )
            )
            edges.append(GraphEdge(src_key=ws_key, dst_key=key, edge_type="owns"))

        return nodes, edges


@dataclasses.dataclass(slots=True)
class WorkspaceScope:
    """Optional capture filters scoping a workspace to specific paths, projects, and URLs."""

    roots: list[str] = dataclasses.field(default_factory=list)
    compose_projects: list[str] = dataclasses.field(default_factory=list)
    url_allow: list[str] = dataclasses.field(default_factory=list)
    url_deny: list[str] = dataclasses.field(default_factory=list)
    exclude_home: bool = False

    @property
    def is_empty(self) -> bool:
        """Return True if no scope filters are configured."""
        return (
            not self.roots
            and not self.compose_projects
            and not self.url_allow
            and not self.url_deny
            and not self.exclude_home
        )

    def merged_with(self, override: WorkspaceScope | None) -> WorkspaceScope:
        """Return a scope combining `self` with non-empty fields from `override`."""
        if override is None:
            return WorkspaceScope(
                roots=list(self.roots),
                compose_projects=list(self.compose_projects),
                url_allow=list(self.url_allow),
                url_deny=list(self.url_deny),
                exclude_home=self.exclude_home,
            )
        return WorkspaceScope(
            roots=list(override.roots) if override.roots else list(self.roots),
            compose_projects=(
                list(override.compose_projects)
                if override.compose_projects
                else list(self.compose_projects)
            ),
            url_allow=list(override.url_allow) if override.url_allow else list(self.url_allow),
            url_deny=list(override.url_deny) if override.url_deny else list(self.url_deny),
            exclude_home=self.exclude_home or override.exclude_home,
        )

    def to_dict(self) -> dict[str, Any]:
        """Serialize scope to a JSON-compatible dictionary."""
        return {
            "roots": list(self.roots),
            "compose_projects": list(self.compose_projects),
            "url_allow": list(self.url_allow),
            "url_deny": list(self.url_deny),
            "exclude_home": self.exclude_home,
        }

    def to_json(self) -> str:
        """Serialize scope to compact JSON."""
        return json.dumps(self.to_dict(), sort_keys=True)

    @classmethod
    def from_dict(cls, data: Mapping[str, Any]) -> WorkspaceScope:
        """Deserialize and validate a `WorkspaceScope` dictionary."""
        return cls(
            roots=_require_str_list(data, "roots"),
            compose_projects=_require_str_list(data, "compose_projects"),
            url_allow=_require_str_list(data, "url_allow"),
            url_deny=_require_str_list(data, "url_deny"),
            exclude_home=_require_bool(data, "exclude_home", False),
        )

    @classmethod
    def from_json(cls, raw: str) -> WorkspaceScope:
        """Deserialize and validate a `WorkspaceScope` JSON string."""
        if not raw.strip():
            return cls()
        try:
            parsed = json.loads(raw)
        except json.JSONDecodeError as exc:
            raise ValueError(f"Invalid scope JSON: {exc}") from exc
        if not isinstance(parsed, Mapping):
            raise ValueError("Scope JSON must decode to a JSON object")
        return cls.from_dict(parsed)
