"""Core orchestration engine for capturing and switching workspaces."""

from __future__ import annotations

import dataclasses
import pathlib
import time
import warnings as py_warnings
from collections.abc import Sequence

from wcg.audit.events import (
    OP_SNAPSHOT,
    OP_SWITCH,
    STATUS_ERROR,
    STATUS_OK,
    STATUS_PARTIAL,
    AuditEvent,
)
from wcg.audit.sinks import AuditLogger, SqliteAuditSink
from wcg.capture.base import Collector, run_collector
from wcg.capture.browser import BrowserCollector
from wcg.capture.containers import ContainerCollector
from wcg.capture.editor import EditorCollector
from wcg.capture.git_state import GitCollector
from wcg.capture.scope import (
    filter_browsers,
    filter_containers,
    filter_editors,
    filter_git_repos,
    filter_terminals,
)
from wcg.capture.terminal import TerminalCollector
from wcg.config import WcgConfig
from wcg.errors import PartialRestoreWarning, RestoreError, WcgError
from wcg.ipc.client import IpcClient
from wcg.models import (
    BrowserState,
    ContainerState,
    EditorState,
    TerminalState,
    WorkspaceScope,
    WorkspaceSnapshot,
)
from wcg.restore.browser import BrowserRestorer
from wcg.restore.containers import ContainerRestorer
from wcg.restore.editor import EditorRestorer
from wcg.restore.git_state import GitRestorer
from wcg.restore.planner import RestorePlan, RestorePlanner
from wcg.restore.terminal import TerminalRestorer
from wcg.store.db import Database
from wcg.store.repository import SnapshotRepository, WorkspaceSummary
from wcg.summary.where_left_off import (
    build_where_left_off,
    collect_git_diff,
    read_recent_shell_history,
)
from wcg.util.timing import StageTimer


@dataclasses.dataclass(slots=True)
class SnapshotResult:
    """Outcome of capturing and storing a workspace snapshot."""

    snapshot: WorkspaceSnapshot
    stages_ms: dict[str, float]
    total_ms: float


@dataclasses.dataclass(slots=True)
class SwitchResult:
    """Outcome of switching to a stored workspace snapshot."""

    workspace: str
    version: int
    plan: RestorePlan
    stages_ms: dict[str, float]
    total_ms: float
    warnings: list[str]
    partial: bool
    summary: list[str] = dataclasses.field(default_factory=list)


@dataclasses.dataclass(slots=True)
class StatusResult:
    """Current workspace store and IPC daemon status."""

    workspaces: list[WorkspaceSummary]
    active_workspace: str | None
    ipc_running: bool


class WorkspaceEngine:
    """Coordinates capture, planning, hibernation, restoration, and persistence."""

    def __init__(
        self,
        config: WcgConfig | None = None,
        *,
        terminal_collector: Collector[list[TerminalState]] | None = None,
        container_collector: Collector[list[ContainerState]] | None = None,
        editor_collector: Collector[list[EditorState]] | None = None,
        browser_collector: Collector[list[BrowserState]] | None = None,
        planner: RestorePlanner | None = None,
        container_restorer: ContainerRestorer | None = None,
        git_restorer: GitRestorer | None = None,
        terminal_restorer: TerminalRestorer | None = None,
        editor_restorer: EditorRestorer | None = None,
        browser_restorer: BrowserRestorer | None = None,
        audit_enabled: bool = True,
        audit_logger: AuditLogger | None = None,
        history_paths: Sequence[pathlib.Path] | None = None,
    ) -> None:
        self.config = config or WcgConfig.from_env()
        self.db = Database(self.config.db_path, busy_timeout_ms=self.config.db_busy_timeout_ms)
        self.db.initialize()
        self.repo = SnapshotRepository(self.db)
        self.audit = audit_logger or AuditLogger.default(
            self.db, self.config.audit_log_path, enabled=audit_enabled
        )

        self._terminal_collector: Collector[list[TerminalState]] = (
            terminal_collector or TerminalCollector()
        )
        self._container_collector: Collector[list[ContainerState]] = (
            container_collector or ContainerCollector()
        )
        self._editor_collector: Collector[list[EditorState]] = (
            editor_collector
            or EditorCollector(
                socket_path=self.config.socket_path,
                state_file=self.config.socket_path.parent / "editor_state.json",
            )
        )
        self._browser_collector: Collector[list[BrowserState]] = (
            browser_collector or BrowserCollector()
        )
        self._planner = planner or RestorePlanner()
        self._container_restorer = container_restorer or ContainerRestorer()
        self._git_restorer = git_restorer or GitRestorer()
        self._terminal_restorer = terminal_restorer or TerminalRestorer()
        self._editor_restorer = editor_restorer or EditorRestorer(
            socket_path=self.config.socket_path
        )
        self._browser_restorer = browser_restorer or BrowserRestorer()
        self._history_paths = list(history_paths) if history_paths is not None else None

    def snapshot(
        self,
        workspace: str,
        *,
        extra_cwds: Sequence[pathlib.Path | str] = (),
        include_docker: bool = True,
        include_adapters: bool = True,
        include_cwd_fallback: bool = True,
        set_active: bool = True,
        scope: WorkspaceScope | None = None,
        save_scope: bool = False,
    ) -> SnapshotResult:
        """Capture current workspace state and persist a new snapshot version."""
        timer = StageTimer()
        collected_warnings: list[str] = []
        t0 = time.perf_counter_ns()
        stored_scope = self.repo.get_scope(workspace) or WorkspaceScope()
        effective_scope = stored_scope.merged_with(scope)

        try:
            with timer.stage("terminals"):
                terminals = run_collector(self._terminal_collector, collected_warnings) or []
                terminals = filter_terminals(terminals, effective_scope)

            with timer.stage("git"):
                git_paths: list[pathlib.Path | str] = [t.cwd for t in terminals if t.cwd]
                git_paths.extend(extra_cwds)
                git_paths.extend(effective_scope.roots)
                if not git_paths and include_cwd_fallback:
                    git_paths.append(pathlib.Path.cwd())
                git_repos = run_collector(GitCollector(git_paths), collected_warnings) or []
                git_repos = filter_git_repos(git_repos, effective_scope)

            containers: list[ContainerState] = []
            if include_docker:
                with timer.stage("containers"):
                    containers = run_collector(self._container_collector, collected_warnings) or []
                    containers = filter_containers(containers, effective_scope)

            editors: list[EditorState] = []
            browsers: list[BrowserState] = []
            if include_adapters:
                with timer.stage("editor"):
                    editors = run_collector(self._editor_collector, collected_warnings) or []
                    editors = filter_editors(editors, effective_scope)
                with timer.stage("browser"):
                    browsers = run_collector(self._browser_collector, collected_warnings) or []
                    browsers = filter_browsers(browsers, effective_scope)

            snap = WorkspaceSnapshot(
                workspace=workspace,
                terminals=terminals,
                git_repos=git_repos,
                containers=containers,
                editors=editors,
                browsers=browsers,
                warnings=collected_warnings,
            )
            with timer.stage("store"):
                persisted = self.repo.save_snapshot(snap, set_active=set_active)
                if save_scope:
                    self.repo.set_scope(workspace, effective_scope)
        except WcgError as exc:
            elapsed_ms = (time.perf_counter_ns() - t0) / 1e6
            self.audit.emit(
                AuditEvent(
                    operation=OP_SNAPSHOT,
                    status=STATUS_ERROR,
                    latency_ms=elapsed_ms,
                    workspace=workspace,
                    stages_ms=dict(timer.stages),
                    warnings=collected_warnings,
                    detail={"error": str(exc)},
                )
            )
            raise

        status = STATUS_PARTIAL if collected_warnings else STATUS_OK
        self.audit.emit(
            AuditEvent(
                operation=OP_SNAPSHOT,
                status=status,
                latency_ms=timer.total_ms,
                workspace=workspace,
                stages_ms=dict(timer.stages),
                warnings=collected_warnings,
                detail={
                    "version": persisted.version,
                    "terminals": len(persisted.terminals),
                    "git_repos": len(persisted.git_repos),
                    "containers": len(persisted.containers),
                },
            )
        )
        return SnapshotResult(
            snapshot=persisted,
            stages_ms=dict(timer.stages),
            total_ms=timer.total_ms,
        )

    def switch(
        self,
        workspace: str,
        *,
        version: int | None = None,
        include_docker: bool = True,
        restore_terminals: bool = True,
        restore_adapters: bool = True,
    ) -> SwitchResult:
        """Restore a stored workspace snapshot, hibernating outgoing containers first."""
        timer = StageTimer()
        all_warnings: list[str] = []
        t0 = time.perf_counter_ns()

        try:
            target = self.repo.load_snapshot(workspace, version=version)
            if target is None:
                ver_msg = f" version {version}" if version is not None else ""
                raise RestoreError(
                    "store", f"Snapshot not found for workspace '{workspace}'{ver_msg}"
                )

            with timer.stage("inspect"):
                current_terminals = run_collector(self._terminal_collector, all_warnings) or []
                outgoing_containers: list[ContainerState] = []
                active_ws = self.repo.get_active_workspace()
                if include_docker and active_ws and active_ws != workspace:
                    outgoing_snap = self.repo.load_snapshot(active_ws)
                    if outgoing_snap is not None:
                        outgoing_containers = list(outgoing_snap.containers)

                current_containers: list[ContainerState] = []
                if include_docker:
                    docker_warnings: list[str] = []
                    current_containers = (
                        run_collector(self._container_collector, docker_warnings) or []
                    )
                    if target.containers or outgoing_containers:
                        all_warnings.extend(docker_warnings)

            with timer.stage("plan"):
                plan = self._planner.build_plan(
                    target,
                    current_containers=current_containers,
                    current_terminals=current_terminals,
                    outgoing_containers=outgoing_containers,
                )

            if plan.has_conflicts:
                summary = "; ".join(
                    f"{c.container_name} port {c.host_port}/{c.protocol} "
                    f"conflicts with {c.conflict_with}"
                    for c in plan.conflicts
                )
                raise RestoreError(
                    "planner", f"Restore aborted due to port conflict(s): {summary}"
                )

            all_warnings.extend(plan.warnings)

            if include_docker:
                with timer.stage("containers"):
                    c_res = self._container_restorer.apply(plan.actions)
                    all_warnings.extend(c_res.warnings)

            with timer.stage("git"):
                g_res = self._git_restorer.apply(plan.actions)
                all_warnings.extend(g_res.warnings)

            if restore_terminals:
                with timer.stage("terminals"):
                    t_res = self._terminal_restorer.apply(plan.actions)
                    all_warnings.extend(t_res.warnings)

            if restore_adapters:
                if target.editors:
                    with timer.stage("editor"):
                        e_res = self._editor_restorer.apply(plan.actions)
                        all_warnings.extend(e_res.warnings)
                if target.browsers:
                    with timer.stage("browser"):
                        b_res = self._browser_restorer.apply(plan.actions)
                        all_warnings.extend(b_res.warnings)

            with timer.stage("store"):
                self.repo.set_active_workspace(workspace)

            with timer.stage("summary"):
                git_diff = ""
                for gr in target.git_repos:
                    diff_chunk = collect_git_diff(gr.repo_root)
                    if diff_chunk:
                        git_diff = diff_chunk
                        break
                shell_hist = read_recent_shell_history(history_paths=self._history_paths)
                summary_bullets = build_where_left_off(
                    git_diff, shell_hist, snapshot=target
                )
        except WcgError as exc:
            elapsed_ms = (time.perf_counter_ns() - t0) / 1e6
            self.audit.emit(
                AuditEvent(
                    operation=OP_SWITCH,
                    status=STATUS_ERROR,
                    latency_ms=elapsed_ms,
                    workspace=workspace,
                    stages_ms=dict(timer.stages),
                    warnings=all_warnings,
                    detail={"error": str(exc)},
                )
            )
            raise

        partial = bool(all_warnings)
        for msg in all_warnings:
            py_warnings.warn(msg, PartialRestoreWarning, stacklevel=2)

        self.audit.emit(
            AuditEvent(
                operation=OP_SWITCH,
                status=STATUS_PARTIAL if partial else STATUS_OK,
                latency_ms=timer.total_ms,
                workspace=workspace,
                stages_ms=dict(timer.stages),
                warnings=all_warnings,
                detail={"version": target.version, "actions": len(plan.actions)},
            )
        )
        return SwitchResult(
            workspace=workspace,
            version=target.version,
            plan=plan,
            stages_ms=dict(timer.stages),
            total_ms=timer.total_ms,
            warnings=all_warnings,
            partial=partial,
            summary=summary_bullets,
        )

    def status(self) -> StatusResult:
        """Return stored workspace summaries and IPC daemon reachability."""
        workspaces = self.repo.list_workspaces()
        active = self.repo.get_active_workspace()
        ipc_running = IpcClient(self.config.socket_path, timeout_s=0.3).ping()
        return StatusResult(
            workspaces=workspaces,
            active_workspace=active,
            ipc_running=ipc_running,
        )

    def events(
        self, *, workspace: str | None = None, limit: int = 50
    ) -> list[AuditEvent]:
        """Query stored audit events from SQLite."""
        return SqliteAuditSink(self.db).query(workspace=workspace, limit=limit)

    def get_scope(self, workspace: str) -> WorkspaceScope | None:
        """Return stored capture scope for `workspace`."""
        return self.repo.get_scope(workspace)

    def set_scope(self, workspace: str, scope: WorkspaceScope) -> None:
        """Persist capture scope for `workspace`."""
        self.repo.set_scope(workspace, scope)
