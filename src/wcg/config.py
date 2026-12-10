"""Runtime configuration for Workspace Context Graph."""

from __future__ import annotations

import dataclasses
import os
import pathlib

from wcg.util.paths import default_audit_log_path, default_db_path, default_socket_path


@dataclasses.dataclass(frozen=True, slots=True)
class WcgConfig:
    """Resolved runtime configuration for `wcg`."""

    db_path: pathlib.Path = dataclasses.field(default_factory=default_db_path)
    socket_path: pathlib.Path = dataclasses.field(default_factory=default_socket_path)
    audit_log_path: pathlib.Path = dataclasses.field(default_factory=default_audit_log_path)
    default_workspace: str = "default"
    ipc_timeout_s: float = 5.0
    docker_timeout_s: float = 10.0
    db_busy_timeout_ms: int = 5000
    max_ipc_message_bytes: int = 4 * 1024 * 1024

    @classmethod
    def from_env(cls) -> WcgConfig:
        """Build configuration from environment variables with XDG defaults."""
        db_env = os.environ.get("WCG_DB_PATH", "").strip()
        sock_env = os.environ.get("WCG_SOCKET_PATH", "").strip()
        log_env = os.environ.get("WCG_AUDIT_LOG_PATH", "").strip()
        ws_env = os.environ.get("WCG_DEFAULT_WORKSPACE", "").strip()
        ipc_timeout = float(os.environ.get("WCG_IPC_TIMEOUT_S", "5.0"))
        docker_timeout = float(os.environ.get("WCG_DOCKER_TIMEOUT_S", "10.0"))
        busy_ms = int(os.environ.get("WCG_DB_BUSY_TIMEOUT_MS", "5000"))

        return cls(
            db_path=pathlib.Path(db_env).expanduser() if db_env else default_db_path(),
            socket_path=pathlib.Path(sock_env).expanduser() if sock_env else default_socket_path(),
            audit_log_path=(
                pathlib.Path(log_env).expanduser() if log_env else default_audit_log_path()
            ),
            default_workspace=ws_env or "default",
            ipc_timeout_s=ipc_timeout,
            docker_timeout_s=docker_timeout,
            db_busy_timeout_ms=busy_ms,
        )
