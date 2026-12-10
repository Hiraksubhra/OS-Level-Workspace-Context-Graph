"""Restore executor for Docker containers."""

from __future__ import annotations

import contextlib
import dataclasses
from collections.abc import Callable, Sequence
from typing import Protocol

from docker.errors import DockerException, NotFound

from wcg.capture.containers import (
    DockerClientLike,
    DockerContainerLike,
    default_docker_client,
)
from wcg.errors import RestoreError
from wcg.hibernate.freezer import ContainerFreezer
from wcg.restore.planner import (
    ACTION_PAUSE_CONTAINER,
    ACTION_START_CONTAINER,
    ACTION_UNPAUSE_CONTAINER,
    RestoreAction,
)


class _StartableContainer(DockerContainerLike, Protocol):
    def start(self) -> None: ...


@dataclasses.dataclass(slots=True)
class ContainerRestoreResult:
    """Summary of container pause, unpause, and start actions."""

    paused: list[str] = dataclasses.field(default_factory=list)
    unpaused: list[str] = dataclasses.field(default_factory=list)
    started: list[str] = dataclasses.field(default_factory=list)
    skipped: list[str] = dataclasses.field(default_factory=list)
    warnings: list[str] = dataclasses.field(default_factory=list)


class ContainerRestorer:
    """Executes container hibernation and restoration actions."""

    def __init__(
        self,
        *,
        client_factory: Callable[[], DockerClientLike] = default_docker_client,
        freezer: ContainerFreezer | None = None,
    ) -> None:
        self._client_factory = client_factory
        self._freezer = freezer or ContainerFreezer(client_factory=client_factory)

    def apply(self, actions: Sequence[RestoreAction]) -> ContainerRestoreResult:
        """Apply pause, unpause, and start container actions in order."""
        result = ContainerRestoreResult()
        pause_targets = [a.target for a in actions if a.kind == ACTION_PAUSE_CONTAINER]
        unpause_targets = [a.target for a in actions if a.kind == ACTION_UNPAUSE_CONTAINER]
        start_targets = [a.target for a in actions if a.kind == ACTION_START_CONTAINER]

        if pause_targets:
            p_res = self._freezer.pause(pause_targets)
            result.paused.extend(p_res.changed)
            result.skipped.extend(p_res.skipped)
            result.warnings.extend(p_res.warnings)

        if unpause_targets:
            u_res = self._freezer.unpause(unpause_targets, check_ports=True, raise_on_conflict=True)
            result.unpaused.extend(u_res.changed)
            result.skipped.extend(u_res.skipped)
            result.warnings.extend(u_res.warnings)

        if start_targets:
            try:
                client = self._client_factory()
            except DockerException as exc:
                raise RestoreError("containers", f"Docker daemon unavailable: {exc}") from exc
            try:
                for name in start_targets:
                    try:
                        container = client.containers.get(name)
                    except NotFound:
                        result.warnings.append(f"Container '{name}' not found; skipped start")
                        continue
                    except DockerException as exc:
                        raise RestoreError(
                            "containers", f"Failed to inspect container '{name}': {exc}"
                        ) from exc

                    if container.status == "running":
                        result.skipped.append(name)
                        continue
                    try:
                        startable: _StartableContainer = container  # type: ignore[assignment]
                        startable.start()
                        result.started.append(name)
                    except DockerException as exc:
                        raise RestoreError(
                            "containers", f"Failed to start container '{name}': {exc}"
                        ) from exc
            finally:
                with contextlib.suppress(Exception):
                    client.close()

        return result
