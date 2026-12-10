"""Unit tests for container capture, port conflict detection, and freezer logic."""

from __future__ import annotations

from typing import Any

import pytest
from docker.errors import DockerException, NotFound

from wcg.capture.containers import (
    ContainerCollector,
    DockerClientLike,
    DockerContainerLike,
    list_compose_projects,
)
from wcg.errors import CaptureError, RestoreError
from wcg.hibernate.freezer import ContainerFreezer, find_port_conflicts
from wcg.models import ContainerState, PortBinding


class _FakeContainer:
    def __init__(
        self,
        *,
        cid: str,
        name: str,
        image: str,
        status: str,
        project: str | None = None,
        service: str | None = None,
        working_dir: str | None = None,
        ports: dict[str, Any] | None = None,
    ) -> None:
        self.id = cid
        self.name = name
        self.status = status
        labels: dict[str, str] = {}
        if project is not None:
            labels["com.docker.compose.project"] = project
        if service is not None:
            labels["com.docker.compose.service"] = service
        if working_dir is not None:
            labels["com.docker.compose.project.working_dir"] = working_dir
        self.attrs: dict[str, Any] = {
            "Id": cid,
            "Name": f"/{name}",
            "Config": {"Image": image, "Labels": labels},
            "NetworkSettings": {"Ports": ports or {}},
        }
        self.pause_calls = 0
        self.unpause_calls = 0

    def pause(self) -> None:
        self.pause_calls += 1
        self.status = "paused"

    def unpause(self) -> None:
        self.unpause_calls += 1
        self.status = "running"


class _FakeContainersApi:
    def __init__(self, items: list[_FakeContainer]) -> None:
        self._items = items

    def list(self, *, all: bool = False) -> list[DockerContainerLike]:
        if all:
            return list(self._items)
        return [c for c in self._items if c.status in ("running", "paused")]

    def get(self, container_id: str) -> DockerContainerLike:
        for item in self._items:
            if item.id == container_id or item.name == container_id:
                return item
        raise NotFound(f"No such container: {container_id}")


class _FakeDockerClient:
    def __init__(self, items: list[_FakeContainer]) -> None:
        self._containers = _FakeContainersApi(items)
        self.closed = False

    @property
    def containers(self) -> _FakeContainersApi:
        return self._containers

    def close(self) -> None:
        self.closed = True


def test_container_collector_extracts_compose_and_ports() -> None:
    fake_items = [
        _FakeContainer(
            cid="111111111111aaaa",
            name="typical-web-1",
            image="nginx:alpine",
            status="running",
            project="typical",
            service="web",
            working_dir="/home/dev/typical",
            ports={
                "80/tcp": [{"HostIp": "0.0.0.0", "HostPort": "8080"}],
                "443/tcp": None,
            },
        ),
        _FakeContainer(
            cid="222222222222bbbb",
            name="typical-db-1",
            image="postgres:16-alpine",
            status="paused",
            project="typical",
            service="db",
            working_dir="/home/dev/typical",
        ),
        _FakeContainer(
            cid="333333333333cccc",
            name="other-cache-1",
            image="redis:alpine",
            status="exited",
            project="other",
            service="cache",
        ),
    ]

    client = _FakeDockerClient(fake_items)
    collector = ContainerCollector(client_factory=lambda: client)
    states = collector.collect()

    assert client.closed is True
    assert [s.name for s in states] == ["other-cache-1", "typical-db-1", "typical-web-1"]

    web = next(s for s in states if s.name == "typical-web-1")
    assert web.container_id == "111111111111"
    assert web.compose_project == "typical"
    assert web.compose_service == "web"
    assert web.working_dir == "/home/dev/typical"
    assert web.ports == [
        PortBinding(container_port=80, protocol="tcp", host_ip="0.0.0.0", host_port=8080)
    ]

    projects = list_compose_projects(states)
    assert set(projects.keys()) == {"other", "typical"}
    assert len(projects["typical"]) == 2

    filtered = ContainerCollector(
        project_filter="typical",
        client_factory=lambda: _FakeDockerClient(fake_items),
    ).collect()
    assert len(filtered) == 2


def test_container_collector_raises_capture_error_on_docker_failure() -> None:
    def broken_factory() -> DockerClientLike:
        raise DockerException("daemon not running")

    collector = ContainerCollector(client_factory=broken_factory)
    with pytest.raises(CaptureError, match="Docker error"):
        collector.collect()


def test_find_port_conflicts_distinguishes_self_vs_other_and_host() -> None:
    paused_web = ContainerState(
        container_id="aaa",
        name="ws-a-web",
        image="nginx:alpine",
        status="paused",
        ports=[PortBinding(container_port=80, protocol="tcp", host_ip="0.0.0.0", host_port=8080)],
    )
    # Paused container must not conflict with itself.
    assert find_port_conflicts([paused_web], [paused_web], probe_host_sockets=False) == []

    # Another active container holding :8080 triggers a container conflict.
    other_web = ContainerState(
        container_id="bbb",
        name="ws-b-web",
        image="nginx:alpine",
        status="running",
        ports=[PortBinding(container_port=80, protocol="tcp", host_ip="127.0.0.1", host_port=8080)],
    )
    conflicts = find_port_conflicts(
        [paused_web], [paused_web, other_web], probe_host_sockets=False
    )
    assert len(conflicts) == 1
    assert conflicts[0].conflict_with == "container:ws-b-web"

    # Exited container wanting a port held by a host process triggers host_process conflict.
    exited_web = ContainerState(
        container_id="ccc",
        name="ws-c-web",
        image="nginx:alpine",
        status="exited",
        ports=[PortBinding(container_port=80, protocol="tcp", host_ip="0.0.0.0", host_port=8080)],
    )
    host_conflicts = find_port_conflicts(
        [exited_web],
        [exited_web],
        probe_host_sockets=True,
        socket_probe=lambda _ip, _port, _proto: False,
    )
    assert len(host_conflicts) == 1
    assert host_conflicts[0].conflict_with == "host_process"


def test_freezer_pause_unpause_and_conflict_guard() -> None:
    c_running = _FakeContainer(
        cid="1111",
        name="app-web",
        image="nginx:alpine",
        status="running",
        project="app",
        ports={"80/tcp": [{"HostIp": "0.0.0.0", "HostPort": "18080"}]},
    )
    c_paused = _FakeContainer(
        cid="2222",
        name="app-db",
        image="postgres:16-alpine",
        status="paused",
        project="app",
    )
    c_exited = _FakeContainer(
        cid="3333",
        name="app-old",
        image="redis:alpine",
        status="exited",
        project="app",
    )
    c_conflict = _FakeContainer(
        cid="4444",
        name="other-web",
        image="nginx:alpine",
        status="running",
        project="other",
        ports={"80/tcp": [{"HostIp": "0.0.0.0", "HostPort": "18080"}]},
    )

    items = [c_running, c_paused, c_exited]
    freezer = ContainerFreezer(client_factory=lambda: _FakeDockerClient(items))

    pause_res = freezer.freeze_project("app")
    assert pause_res.changed == ["app-web"]
    assert set(pause_res.skipped) == {"app-db", "app-old"}
    assert c_running.pause_calls == 1
    assert len(pause_res.warnings) == 1

    # Add a conflicting running container on port 18080 before attempting unpause.
    items.append(c_conflict)
    with pytest.raises(RestoreError, match="Port conflict detected"):
        freezer.unpause(["app-web"])
    assert c_running.unpause_calls == 0

    # Remove conflict and unpause project.
    items.remove(c_conflict)
    unpause_res = freezer.unfreeze_project("app")
    assert set(unpause_res.changed) == {"app-web", "app-db"}
    assert c_running.unpause_calls == 1
    assert c_paused.unpause_calls == 1
