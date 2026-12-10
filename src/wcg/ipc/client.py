"""Unix domain socket IPC client for CLI and extension communication."""

from __future__ import annotations

import pathlib
import socket
from typing import Any

from wcg.errors import IpcError
from wcg.ipc.protocol import (
    MAX_MESSAGE_BYTES,
    IpcRequest,
    IpcResponse,
    read_frame,
    write_frame,
)


class IpcClient:
    """Synchronous Unix domain socket client."""

    def __init__(
        self,
        socket_path: pathlib.Path | str,
        *,
        timeout_s: float = 5.0,
        max_bytes: int = MAX_MESSAGE_BYTES,
    ) -> None:
        self.socket_path = pathlib.Path(socket_path)
        self.timeout_s = timeout_s
        self.max_bytes = max_bytes

    def request(
        self,
        action: str,
        payload: dict[str, Any] | None = None,
        *,
        request_id: str | None = None,
    ) -> IpcResponse:
        """Send an `IpcRequest` over the Unix socket and return the parsed `IpcResponse`."""
        af_unix = getattr(socket, "AF_UNIX", None)
        if af_unix is None:
            raise IpcError("Unix domain sockets (AF_UNIX) are not supported on this platform")

        req = IpcRequest(action=action, payload=payload or {}, request_id=request_id)
        sock = socket.socket(af_unix, socket.SOCK_STREAM)
        sock.settimeout(self.timeout_s)
        try:
            sock.connect(str(self.socket_path))
            write_frame(sock.sendall, req.to_dict(), max_bytes=self.max_bytes)
            raw = read_frame(sock.recv, max_bytes=self.max_bytes)
            return IpcResponse.from_dict(raw)
        except OSError as exc:
            raise IpcError(f"IPC connection to {self.socket_path} failed: {exc}") from exc
        finally:
            sock.close()

    def ping(self) -> bool:
        """Return True if the IPC server responds cleanly to a `ping` request."""
        try:
            resp = self.request("ping")
        except IpcError:
            return False
        return resp.ok and resp.payload.get("pong") is True
