"""Ordered restore planning and pre-flight conflict detection."""

from __future__ import annotations

import dataclasses
import pathlib
from collections.abc import Callable, Sequence
from typing import Any

from wcg.hibernate.freezer import PortConflict, _can_bind_host_port, find_port_conflicts
from wcg.models import ContainerState, TerminalState, WorkspaceSnapshot

ACTION_PAUSE_CONTAINER = "pause_container"
ACTION_UNPAUSE_CONTAINER = "unpause_container"
ACTION_START_CONTAINER = "start_container"
ACTION_RESTORE_GIT = "restore_git"
ACTION_OPEN_TERMINAL = "open_terminal"
ACTION_OPEN_EDITOR = "open_editor"
ACTION_OPEN_BROWSER = "open_browser"


@dataclasses.dataclass(frozen=True, slots=True)
class RestoreAction:
    """Single planned operation in a workspace restore sequence."""

    kind: str
    target: str
    stage: str
    detail: dict[str, Any] = dataclasses.field(default_factory=dict)


@dataclasses.dataclass(slots=True)
class RestorePlan:
    """Ordered plan and pre-flight validation results for restoring a workspace."""

    workspace: str
    actions: list[RestoreAction] = dataclasses.field(default_factory=list)
    conflicts: list[PortConflict] = dataclasses.field(default_factory=list)
    warnings: list[str] = dataclasses.field(default_factory=list)

    @property
    def has_conflicts(self) -> bool:
        """Return True if any port or resource conflicts block safe restoration."""
        return bool(self.conflicts)


def _norm_path(raw: str) -> str:
    return str(pathlib.PurePosixPath(raw.replace("\\", "/")))


class RestorePlanner:
    """Compares a target `WorkspaceSnapshot` against live system state to plan restoration."""

    def __init__(
        self,
        *,
        probe_host_sockets: bool = True,
        socket_probe: Callable[[str, int, str], bool] = _can_bind_host_port,
        path_exists: Callable[[str], bool] | None = None,
    ) -> None:
        self._probe_host_sockets = probe_host_sockets
        self._socket_probe = socket_probe
        self._path_exists = path_exists or (lambda p: pathlib.Path(p).exists())

    def build_plan(
        self,
        target: WorkspaceSnapshot,
        *,
        current_containers: Sequence[ContainerState] = (),
        current_terminals: Sequence[TerminalState] = (),
        outgoing_containers: Sequence[ContainerState] = (),
    ) -> RestorePlan:
        """Build an ordered `RestorePlan` and detect conflicts before mutating anything."""
        plan = RestorePlan(workspace=target.workspace)

        by_name = {c.name: c for c in current_containers}
        by_id = {c.container_id: c for c in current_containers}
        target_names = {c.name for c in target.containers}
        target_ids = {c.container_id for c in target.containers}

        # 1. Pause running containers from the outgoing workspace that aren't in target.
        for out_c in outgoing_containers:
            if out_c.name in target_names or out_c.container_id in target_ids:
                continue
            live = by_name.get(out_c.name) or by_id.get(out_c.container_id)
            if live is not None and live.status == "running":
                plan.actions.append(
                    RestoreAction(
                        kind=ACTION_PAUSE_CONTAINER,
                        target=live.name,
                        stage="pause",
                        detail={"container_id": live.container_id},
                    )
                )

        # 2. Identify target containers to unpause or start, and check port conflicts first.
        containers_to_activate: list[ContainerState] = []
        pending_container_actions: list[RestoreAction] = []

        for desired in target.containers:
            if desired.status not in ("running", "paused"):
                continue
            live = by_name.get(desired.name) or by_id.get(desired.container_id)
            if live is None:
                plan.warnings.append(
                    f"Container '{desired.name}' from snapshot no longer exists"
                )
                continue

            if desired.status == "running":
                if live.status == "running":
                    continue
                if live.status == "paused":
                    containers_to_activate.append(live)
                    pending_container_actions.append(
                        RestoreAction(
                            kind=ACTION_UNPAUSE_CONTAINER,
                            target=live.name,
                            stage="unpause",
                            detail={"container_id": live.container_id},
                        )
                    )
                elif live.status in ("exited", "created"):
                    containers_to_activate.append(live)
                    pending_container_actions.append(
                        RestoreAction(
                            kind=ACTION_START_CONTAINER,
                            target=live.name,
                            stage="start",
                            detail={"container_id": live.container_id},
                        )
                    )
                else:
                    plan.warnings.append(
                        f"Container '{live.name}' is in state '{live.status}' and cannot start"
                    )

        if containers_to_activate:
            conflicts = find_port_conflicts(
                containers_to_activate,
                current_containers,
                probe_host_sockets=self._probe_host_sockets,
                socket_probe=self._socket_probe,
            )
            plan.conflicts.extend(conflicts)

        # Keep container actions ordered: unpause before start.
        unpauses = [a for a in pending_container_actions if a.kind == ACTION_UNPAUSE_CONTAINER]
        starts = [a for a in pending_container_actions if a.kind == ACTION_START_CONTAINER]
        plan.actions.extend(unpauses)
        plan.actions.extend(starts)

        # 3. Git repository branch restoration.
        for repo in target.git_repos:
            if not self._path_exists(repo.repo_root):
                plan.warnings.append(
                    f"Git repository directory missing: '{repo.repo_root}'"
                )
                continue
            plan.actions.append(
                RestoreAction(
                    kind=ACTION_RESTORE_GIT,
                    target=repo.repo_root,
                    stage="git",
                    detail={
                        "branch": repo.branch,
                        "head_commit": repo.head_commit,
                        "is_detached": repo.is_detached,
                    },
                )
            )

        # 4. Terminal restoration (skip directories that already have an active shell).
        open_cwds = {_norm_path(t.cwd) for t in current_terminals if t.cwd}
        for term in target.terminals:
            if not self._path_exists(term.cwd):
                plan.warnings.append(f"Terminal directory missing: '{term.cwd}'")
                continue
            if _norm_path(term.cwd) in open_cwds:
                continue
            open_cwds.add(_norm_path(term.cwd))
            plan.actions.append(
                RestoreAction(
                    kind=ACTION_OPEN_TERMINAL,
                    target=term.cwd,
                    stage="terminals",
                    detail={"shell": term.shell, "cmdline": list(term.cmdline)},
                )
            )

        # 5. Editor and browser restoration actions (executed when adapters are enabled).
        for editor in target.editors:
            plan.actions.append(
                RestoreAction(
                    kind=ACTION_OPEN_EDITOR,
                    target=editor.editor,
                    stage="editor",
                    detail={
                        "workspace_folders": list(editor.workspace_folders),
                        "open_files": [f.to_dict() for f in editor.open_files],
                        "active_file": editor.active_file,
                    },
                )
            )

        for browser in target.browsers:
            plan.actions.append(
                RestoreAction(
                    kind=ACTION_OPEN_BROWSER,
                    target=browser.browser,
                    stage="browser",
                    detail={"tab_groups": [g.to_dict() for g in browser.tab_groups]},
                )
            )

        return plan
