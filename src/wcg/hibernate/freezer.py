"""Container cgroup hibernation (pause / unpause) and port-conflict checks."""

from __future__ import annotations

import contextlib
import dataclasses
import socket
from collections.abc import Callable, Sequence

from docker.errors import DockerException, NotFound

from wcg.capture.containers import (
    DockerClientLike,
    DockerContainerLike,
    container_to_state,
    default_docker_client,
)
from wcg.errors import RestoreError
from wcg.models import ContainerState


@dataclasses.dataclass(frozen=True, slots=True)
class PortConflict:
    """Represents a host-port collision preventing safe container unpause/start."""

    container_name: str
    container_id: str
    host_ip: str
    host_port: int
    protocol: str
    conflict_with: str


@dataclasses.dataclass(slots=True)
class FreezeResult:
    """Outcome of a container pause or unpause operation."""

    changed: list[str] = dataclasses.field(default_factory=list)
    skipped: list[str] = dataclasses.field(default_factory=list)
    warnings: list[str] = dataclasses.field(default_factory=list)
    conflicts: list[PortConflict] = dataclasses.field(default_factory=list)


def _ips_overlap(ip_a: str, ip_b: str) -> bool:
    wildcards = {"", "0.0.0.0", "::"}
    return ip_a in wildcards or ip_b in wildcards or ip_a == ip_b


def _can_bind_host_port(host_ip: str, host_port: int, protocol: str) -> bool:
    """Return True if `(host_ip, host_port, protocol)` can currently be bound on this host."""
    sock_type = socket.SOCK_DGRAM if protocol.lower() == "udp" else socket.SOCK_STREAM
    use_v6 = ":" in host_ip and socket.has_ipv6
    family = socket.AF_INET6 if use_v6 else socket.AF_INET
    bind_ip = host_ip or ("::" if use_v6 else "0.0.0.0")
    if not use_v6 and ":" in bind_ip:
        bind_ip = "0.0.0.0"

    sock = socket.socket(family, sock_type)
    try:
        sock.bind((bind_ip, host_port))
        return True
    except OSError:
        return False
    finally:
        with contextlib.suppress(OSError):
            sock.close()


def find_port_conflicts(
    targets: Sequence[ContainerState],
    existing_containers: Sequence[ContainerState],
    *,
    probe_host_sockets: bool = True,
    socket_probe: Callable[[str, int, str], bool] = _can_bind_host_port,
) -> list[PortConflict]:
    """Detect host-port collisions for `targets` against active containers and host listeners."""
    holders = [c for c in existing_containers if c.status in ("running", "paused")]
    conflicts: list[PortConflict] = []
    seen_keys: set[tuple[str, int, str, str]] = set()

    for target in targets:
        for binding in target.ports:
            if binding.host_port <= 0:
                continue

            matched_container = False
            for holder in holders:
                if holder.container_id == target.container_id or holder.name == target.name:
                    continue
                for h_binding in holder.ports:
                    if (
                        h_binding.host_port == binding.host_port
                        and h_binding.protocol == binding.protocol
                        and _ips_overlap(binding.host_ip, h_binding.host_ip)
                    ):
                        key = (
                            target.name,
                            binding.host_port,
                            binding.protocol,
                            f"container:{holder.name}",
                        )
                        if key not in seen_keys:
                            seen_keys.add(key)
                            conflicts.append(
                                PortConflict(
                                    container_name=target.name,
                                    container_id=target.container_id,
                                    host_ip=binding.host_ip,
                                    host_port=binding.host_port,
                                    protocol=binding.protocol,
                                    conflict_with=f"container:{holder.name}",
                                )
                            )
                        matched_container = True

            # Only probe host sockets if this container isn't already holding its own proxy port.
            if (
                not matched_container
                and probe_host_sockets
                and target.status not in ("running", "paused")
                and not socket_probe(binding.host_ip, binding.host_port, binding.protocol)
            ):
                key = (target.name, binding.host_port, binding.protocol, "host_process")
                if key not in seen_keys:
                    seen_keys.add(key)
                    conflicts.append(
                        PortConflict(
                            container_name=target.name,
                            container_id=target.container_id,
                            host_ip=binding.host_ip,
                            host_port=binding.host_port,
                            protocol=binding.protocol,
                            conflict_with="host_process",
                        )
                    )

    return conflicts


class ContainerFreezer:
    """Pauses and unpauses Docker containers via the cgroup freezer."""

    def __init__(
        self,
        *,
        client_factory: Callable[[], DockerClientLike] = default_docker_client,
        socket_probe: Callable[[str, int, str], bool] = _can_bind_host_port,
    ) -> None:
        self._client_factory = client_factory
        self._socket_probe = socket_probe

    def _open_client(self) -> DockerClientLike:
        try:
            return self._client_factory()
        except DockerException as exc:
            raise RestoreError("hibernate", f"Docker daemon unavailable: {exc}") from exc

    def _get_container(
        self, client: DockerClientLike, ref: str
    ) -> DockerContainerLike | None:
        try:
            return client.containers.get(ref)
        except NotFound:
            return None
        except DockerException as exc:
            raise RestoreError("hibernate", f"Failed to inspect container '{ref}': {exc}") from exc

    def pause(self, containers: Sequence[str]) -> FreezeResult:
        """Pause running containers in `containers`, skipping already paused ones."""
        result = FreezeResult()
        if not containers:
            return result

        client = self._open_client()
        try:
            for ref in containers:
                container = self._get_container(client, ref)
                if container is None:
                    result.warnings.append(f"Container '{ref}' not found; skipped pause")
                    continue
                label = (container.name or ref).lstrip("/")
                if container.status == "paused":
                    result.skipped.append(label)
                    continue
                if container.status != "running":
                    result.warnings.append(
                        f"Container '{label}' is '{container.status}', cannot pause"
                    )
                    result.skipped.append(label)
                    continue
                try:
                    container.pause()
                    result.changed.append(label)
                except DockerException as exc:
                    raise RestoreError(
                        "hibernate", f"Failed to pause container '{label}': {exc}"
                    ) from exc
        finally:
            with contextlib.suppress(Exception):
                client.close()
        return result

    def unpause(
        self,
        containers: Sequence[str],
        *,
        check_ports: bool = True,
        raise_on_conflict: bool = True,
        probe_host_sockets: bool = True,
    ) -> FreezeResult:
        """Unpause paused containers after verifying no published-port conflicts exist."""
        result = FreezeResult()
        if not containers:
            return result

        client = self._open_client()
        try:
            resolved: list[tuple[str, DockerContainerLike, ContainerState]] = []
            for ref in containers:
                container = self._get_container(client, ref)
                if container is None:
                    result.warnings.append(f"Container '{ref}' not found; skipped unpause")
                    continue
                state = container_to_state(container)
                resolved.append((ref, container, state))

            if check_ports and resolved:
                try:
                    all_existing = [
                        container_to_state(c) for c in client.containers.list(all=True)
                    ]
                except DockerException as exc:
                    raise RestoreError(
                        "hibernate", f"Failed to list containers for port check: {exc}"
                    ) from exc
                targets = [state for _, _, state in resolved if state.status == "paused"]
                conflicts = find_port_conflicts(
                    targets,
                    all_existing,
                    probe_host_sockets=probe_host_sockets,
                    socket_probe=self._socket_probe,
                )
                if conflicts:
                    result.conflicts.extend(conflicts)
                    if raise_on_conflict:
                        summary = "; ".join(
                            f"{c.container_name} port {c.host_port}/{c.protocol} "
                            f"conflicts with {c.conflict_with}"
                            for c in conflicts
                        )
                        raise RestoreError("hibernate", f"Port conflict detected: {summary}")

            conflicting_names = {c.container_name for c in result.conflicts}
            for _ref, container, state in resolved:
                if state.name in conflicting_names:
                    result.skipped.append(state.name)
                    continue
                if state.status == "running":
                    result.skipped.append(state.name)
                    continue
                if state.status != "paused":
                    result.warnings.append(
                        f"Container '{state.name}' is '{state.status}', cannot unpause"
                    )
                    result.skipped.append(state.name)
                    continue
                try:
                    container.unpause()
                    result.changed.append(state.name)
                except DockerException as exc:
                    raise RestoreError(
                        "hibernate", f"Failed to unpause container '{state.name}': {exc}"
                    ) from exc
        finally:
            with contextlib.suppress(Exception):
                client.close()
        return result

    def _project_container_names(self, project: str) -> list[str]:
        client = self._open_client()
        try:
            states = [container_to_state(c) for c in client.containers.list(all=True)]
        except DockerException as exc:
            raise RestoreError(
                "hibernate", f"Failed to list containers for project '{project}': {exc}"
            ) from exc
        finally:
            with contextlib.suppress(Exception):
                client.close()
        return [s.name for s in states if s.compose_project == project]

    def freeze_project(self, project: str) -> FreezeResult:
        """Pause all running containers belonging to Compose project `project`."""
        return self.pause(self._project_container_names(project))

    def unfreeze_project(
        self,
        project: str,
        *,
        check_ports: bool = True,
        raise_on_conflict: bool = True,
    ) -> FreezeResult:
        """Unpause all paused containers belonging to Compose project `project`."""
        return self.unpause(
            self._project_container_names(project),
            check_ports=check_ports,
            raise_on_conflict=raise_on_conflict,
        )
