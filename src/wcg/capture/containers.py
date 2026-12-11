"""Collector for Docker containers, Compose projects, and published ports."""

from __future__ import annotations

import contextlib
import dataclasses
from collections.abc import Callable, Mapping, Sequence
from typing import Any, Protocol

import docker
from docker.errors import DockerException

from wcg.errors import CaptureError
from wcg.models import ContainerState, PortBinding


class DockerContainerLike(Protocol):
    """Minimal Docker SDK container interface used by `wcg`."""

    @property
    def id(self) -> str | None: ...

    @property
    def name(self) -> str | None: ...

    @property
    def status(self) -> str: ...

    @property
    def attrs(self) -> dict[str, Any]: ...

    def pause(self) -> None: ...

    def unpause(self) -> None: ...


class DockerContainersApiLike(Protocol):
    """Minimal Docker SDK `client.containers` interface."""

    def list(self, *, all: bool = False) -> Sequence[DockerContainerLike]: ...

    def get(self, container_id: str) -> DockerContainerLike: ...


class DockerClientLike(Protocol):
    """Minimal Docker SDK client interface."""

    @property
    def containers(self) -> DockerContainersApiLike: ...

    def close(self) -> None: ...


def default_docker_client() -> DockerClientLike:
    """Create a Docker SDK client from the local environment."""
    client: DockerClientLike = docker.from_env()
    return client


def _parse_ports(raw_ports: object) -> list[PortBinding]:
    """Parse Docker `NetworkSettings.Ports` mapping into sorted `PortBinding` entries."""
    if not isinstance(raw_ports, Mapping):
        return []
    bindings: list[PortBinding] = []
    seen: set[tuple[int, str, str, int]] = set()
    for port_proto, host_entries in raw_ports.items():
        if not isinstance(port_proto, str) or not isinstance(host_entries, list):
            continue
        if "/" in port_proto:
            port_str, protocol = port_proto.split("/", 1)
        else:
            port_str, protocol = port_proto, "tcp"
        try:
            container_port = int(port_str)
        except ValueError:
            continue
        for entry in host_entries:
            if not isinstance(entry, Mapping):
                continue
            host_ip = str(entry.get("HostIp") or "0.0.0.0")
            try:
                host_port = int(entry.get("HostPort", 0))
            except (TypeError, ValueError):
                continue
            key = (container_port, protocol, host_ip, host_port)
            if key in seen:
                continue
            seen.add(key)
            bindings.append(
                PortBinding(
                    container_port=container_port,
                    protocol=protocol,
                    host_ip=host_ip,
                    host_port=host_port,
                )
            )
    bindings.sort(key=lambda b: (b.host_port, b.container_port, b.protocol, b.host_ip))
    return bindings


def container_to_state(container: DockerContainerLike) -> ContainerState:
    """Convert a Docker SDK container object into a `ContainerState`."""
    attrs = container.attrs if isinstance(container.attrs, Mapping) else {}
    config = attrs.get("Config")
    labels = config.get("Labels") if isinstance(config, Mapping) else None
    labels_map = labels if isinstance(labels, Mapping) else {}

    image_name = ""
    if isinstance(config, Mapping) and isinstance(config.get("Image"), str):
        image_name = str(config["Image"])
    elif isinstance(attrs.get("Image"), str):
        image_name = str(attrs["Image"])

    net_settings = attrs.get("NetworkSettings")
    raw_ports = net_settings.get("Ports") if isinstance(net_settings, Mapping) else None

    raw_id = container.id or str(attrs.get("Id") or "")
    short_id = raw_id[:12] if len(raw_id) >= 12 else raw_id
    name = (container.name or str(attrs.get("Name") or short_id)).lstrip("/")

    compose_project = labels_map.get("com.docker.compose.project")
    compose_service = labels_map.get("com.docker.compose.service")
    working_dir = labels_map.get("com.docker.compose.project.working_dir")

    return ContainerState(
        container_id=short_id or name,
        name=name,
        image=image_name,
        status=str(container.status),
        compose_project=str(compose_project) if isinstance(compose_project, str) else None,
        compose_service=str(compose_service) if isinstance(compose_service, str) else None,
        working_dir=str(working_dir) if isinstance(working_dir, str) else None,
        ports=_parse_ports(raw_ports),
    )


def list_compose_projects(
    containers: Sequence[ContainerState],
) -> dict[str, list[ContainerState]]:
    """Group captured containers by Docker Compose project name."""
    projects: dict[str, list[ContainerState]] = {}
    for container in containers:
        if container.compose_project:
            projects.setdefault(container.compose_project, []).append(container)
    return projects


@dataclasses.dataclass(slots=True)
class ContainerCollector:
    """Collects Docker containers and Compose metadata through the Docker SDK."""

    project_filter: str | None = None
    include_exited: bool = True
    client_factory: Callable[[], DockerClientLike] = default_docker_client
    name: str = "containers"

    def collect(self) -> list[ContainerState]:
        """List containers from Docker Engine or raise `CaptureError` if unavailable."""
        client: DockerClientLike | None = None
        try:
            client = self.client_factory()
            raw_containers = client.containers.list(all=self.include_exited)
            states = []
            for raw in raw_containers:
                attrs = raw.attrs if isinstance(raw.attrs, Mapping) else {}
                cfg = attrs.get("Config")
                labels = cfg.get("Labels") if isinstance(cfg, Mapping) else None
                if isinstance(labels, Mapping) and str(labels.get("wcg.ignore", "")).lower() == (
                    "true"
                ):
                    continue
                states.append(container_to_state(raw))
        except DockerException as exc:
            raise CaptureError(self.name, f"Docker error: {exc}") from exc
        except Exception as exc:
            raise CaptureError(self.name, f"Failed to collect containers: {exc}") from exc
        finally:
            if client is not None:
                with contextlib.suppress(Exception):
                    client.close()

        if self.project_filter is not None:
            states = [s for s in states if s.compose_project == self.project_filter]

        states.sort(key=lambda c: (c.compose_project or "", c.name, c.container_id))
        return states
