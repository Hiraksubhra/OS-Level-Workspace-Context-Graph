"""Integration tests for Docker container cgroup pause/unpause lifecycle."""

from __future__ import annotations

import contextlib
import uuid

import docker
import pytest

from wcg.capture.containers import ContainerCollector
from wcg.hibernate.freezer import ContainerFreezer

pytestmark = pytest.mark.docker


def test_container_running_paused_running_cycle() -> None:
    client = docker.from_env()
    name = f"wcg-freeze-test-{uuid.uuid4().hex[:8]}"
    container = client.containers.run(
        "nginx:alpine",
        name=name,
        detach=True,
        ports={"80/tcp": ("127.0.0.1", 0)},
    )
    try:
        collector = ContainerCollector()
        freezer = ContainerFreezer()

        initial = next(c for c in collector.collect() if c.name == name)
        assert initial.status == "running"
        assert len(initial.ports) >= 1

        pause_res = freezer.pause([name])
        assert pause_res.changed == [name]

        paused = next(c for c in collector.collect() if c.name == name)
        assert paused.status == "paused"

        unpause_res = freezer.unpause([name])
        assert unpause_res.changed == [name]

        resumed = next(c for c in collector.collect() if c.name == name)
        assert resumed.status == "running"
    finally:
        with contextlib.suppress(Exception):
            container.unpause()
        with contextlib.suppress(Exception):
            container.remove(force=True)
        with contextlib.suppress(Exception):
            client.close()
