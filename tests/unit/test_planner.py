"""Unit tests for the ordered restore planner and StageTimer."""

from __future__ import annotations

from wcg.models import ContainerState, GitState, PortBinding, TerminalState, WorkspaceSnapshot
from wcg.restore.planner import (
    ACTION_OPEN_TERMINAL,
    ACTION_PAUSE_CONTAINER,
    ACTION_RESTORE_GIT,
    ACTION_START_CONTAINER,
    ACTION_UNPAUSE_CONTAINER,
    RestorePlanner,
)
from wcg.util.timing import StageTimer


def test_stage_timer_accumulates_stages_and_total() -> None:
    timer = StageTimer()
    with timer.stage("plan"):
        _ = sum(range(100))
    with timer.stage("plan"):
        _ = sum(range(100))
    with timer.stage("terminals"):
        _ = sum(range(50))

    assert set(timer.stages.keys()) == {"plan", "terminals"}
    assert timer.stages["plan"] >= 0.0
    assert timer.total_ms >= timer.stages["plan"]


def test_planner_orders_actions_and_skips_open_terminals() -> None:
    target = WorkspaceSnapshot(
        workspace="ws-a",
        terminals=[
            TerminalState(pid=10, cwd="/work/already-open"),
            TerminalState(pid=11, cwd="/work/needs-open"),
        ],
        git_repos=[GitState(repo_root="/work/needs-open", branch="feat/a", head_commit="abc")],
        containers=[
            ContainerState(
                container_id="c1",
                name="ws-a-web",
                image="nginx:alpine",
                status="running",
            ),
            ContainerState(
                container_id="c2",
                name="ws-a-db",
                image="postgres:16-alpine",
                status="running",
            ),
        ],
    )
    current_containers = [
        ContainerState(
            container_id="c1",
            name="ws-a-web",
            image="nginx:alpine",
            status="paused",
        ),
        ContainerState(
            container_id="c2",
            name="ws-a-db",
            image="postgres:16-alpine",
            status="exited",
        ),
        ContainerState(
            container_id="c9",
            name="ws-b-api",
            image="nginx:alpine",
            status="running",
        ),
    ]
    outgoing_containers = [
        ContainerState(
            container_id="c9",
            name="ws-b-api",
            image="nginx:alpine",
            status="running",
        )
    ]
    current_terminals = [TerminalState(pid=99, cwd="/work/already-open")]

    planner = RestorePlanner(
        probe_host_sockets=False,
        path_exists=lambda _p: True,
    )
    plan = planner.build_plan(
        target,
        current_containers=current_containers,
        current_terminals=current_terminals,
        outgoing_containers=outgoing_containers,
    )

    assert plan.has_conflicts is False
    assert [a.kind for a in plan.actions] == [
        ACTION_PAUSE_CONTAINER,
        ACTION_UNPAUSE_CONTAINER,
        ACTION_START_CONTAINER,
        ACTION_RESTORE_GIT,
        ACTION_OPEN_TERMINAL,
    ]
    assert plan.actions[-1].target == "/work/needs-open"


def test_planner_detects_port_conflict_before_mutating() -> None:
    target = WorkspaceSnapshot(
        workspace="ws-a",
        containers=[
            ContainerState(
                container_id="c1",
                name="ws-a-web",
                image="nginx:alpine",
                status="running",
                ports=[PortBinding(container_port=80, host_ip="0.0.0.0", host_port=8080)],
            )
        ],
    )
    current_containers = [
        ContainerState(
            container_id="c1",
            name="ws-a-web",
            image="nginx:alpine",
            status="paused",
            ports=[PortBinding(container_port=80, host_ip="0.0.0.0", host_port=8080)],
        ),
        ContainerState(
            container_id="c2",
            name="ws-b-web",
            image="nginx:alpine",
            status="running",
            ports=[PortBinding(container_port=80, host_ip="0.0.0.0", host_port=8080)],
        ),
    ]

    planner = RestorePlanner(probe_host_sockets=False)
    plan = planner.build_plan(target, current_containers=current_containers)

    assert plan.has_conflicts is True
    assert len(plan.conflicts) == 1
    assert plan.conflicts[0].host_port == 8080
    assert plan.conflicts[0].conflict_with == "container:ws-b-web"
