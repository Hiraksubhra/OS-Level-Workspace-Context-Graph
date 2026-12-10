"""Unix domain socket IPC server with owner-only (`0600`) permissions."""

from __future__ import annotations

import os
import pathlib
import socket
import threading
from collections.abc import Callable, Mapping
from typing import Any

from wcg.errors import IpcError
from wcg.ipc.protocol import (
    ERR_BAD_REQUEST,
    ERR_INTERNAL,
    ERR_UNKNOWN_ACTION,
    MAX_MESSAGE_BYTES,
    IpcRequest,
    IpcResponse,
    read_frame,
    write_frame,
)

ActionHandler = Callable[[dict[str, Any]], dict[str, Any]]
MAX_UNIX_PATH_BYTES = 107


class IpcServer:
    """Threaded Unix domain socket server for `wcg` CLI and extension communication."""

    def __init__(
        self,
        socket_path: pathlib.Path | str,
        handlers: Mapping[str, ActionHandler] | None = None,
        *,
        max_bytes: int = MAX_MESSAGE_BYTES,
    ) -> None:
        self.socket_path = pathlib.Path(socket_path)
        self.max_bytes = max_bytes
        self._handlers: dict[str, ActionHandler] = {"ping": lambda _payload: {"pong": True}}
        if handlers:
            self._handlers.update(handlers)
        self._sock: socket.socket | None = None
        self._stop_event = threading.Event()
        self._thread: threading.Thread | None = None

    def register(self, action: str, handler: ActionHandler) -> None:
        """Register or replace an action handler."""
        self._handlers[action] = handler

    def start(self) -> None:
        """Bind the Unix socket with mode 0600 and start the accept loop thread."""
        af_unix = getattr(socket, "AF_UNIX", None)
        if af_unix is None:
            raise IpcError("Unix domain sockets (AF_UNIX) are not supported on this platform")

        path_bytes = str(self.socket_path).encode("utf-8")
        if len(path_bytes) > MAX_UNIX_PATH_BYTES:
            raise IpcError(
                f"Socket path exceeds {MAX_UNIX_PATH_BYTES} bytes ({len(path_bytes)}): "
                f"{self.socket_path}"
            )

        self.socket_path.parent.mkdir(parents=True, exist_ok=True)
        if os.name == "posix":
            os.chmod(self.socket_path.parent, 0o700)

        self._remove_stale_socket(af_unix)

        srv_sock = socket.socket(af_unix, socket.SOCK_STREAM)
        try:
            srv_sock.bind(str(self.socket_path))
            if os.name == "posix":
                os.chmod(self.socket_path, 0o600)
            srv_sock.listen(32)
            srv_sock.settimeout(0.2)
        except OSError as exc:
            srv_sock.close()
            raise IpcError(f"Failed to bind IPC socket {self.socket_path}: {exc}") from exc

        self._sock = srv_sock
        self._stop_event.clear()
        self._thread = threading.Thread(
            target=self._accept_loop,
            name="wcg-ipc-server",
            daemon=True,
        )
        self._thread.start()

    def _remove_stale_socket(self, af_unix: int) -> None:
        if not self.socket_path.exists() and not self.socket_path.is_symlink():
            return
        probe = socket.socket(af_unix, socket.SOCK_STREAM)
        probe.settimeout(0.5)
        try:
            probe.connect(str(self.socket_path))
        except OSError:
            self.socket_path.unlink(missing_ok=True)
        else:
            raise IpcError(f"Another IPC server is already listening at {self.socket_path}")
        finally:
            probe.close()

    def _accept_loop(self) -> None:
        assert self._sock is not None
        while not self._stop_event.is_set():
            try:
                conn, _addr = self._sock.accept()
            except TimeoutError:
                continue
            except OSError:
                break
            worker = threading.Thread(
                target=self._handle_connection,
                args=(conn,),
                daemon=True,
            )
            worker.start()

    def _handle_connection(self, conn: socket.socket) -> None:
        conn.settimeout(5.0)
        try:
            raw = read_frame(conn.recv, max_bytes=self.max_bytes)
            req = IpcRequest.from_dict(raw)
            response = self._dispatch(req)
        except IpcError as exc:
            code = str(exc).split(":", 1)[0] if ":" in str(exc) else ERR_BAD_REQUEST
            response = IpcResponse(ok=False, error=str(exc), error_code=code)
        except Exception as exc:
            response = IpcResponse(ok=False, error=str(exc), error_code=ERR_INTERNAL)

        try:
            write_frame(conn.sendall, response.to_dict(), max_bytes=self.max_bytes)
        except (OSError, IpcError):
            pass
        finally:
            conn.close()

    def _dispatch(self, req: IpcRequest) -> IpcResponse:
        handler = self._handlers.get(req.action)
        if handler is None:
            return IpcResponse(
                ok=False,
                error=f"Unknown action: {req.action}",
                error_code=ERR_UNKNOWN_ACTION,
                request_id=req.request_id,
            )
        try:
            result = handler(req.payload)
        except Exception as exc:
            return IpcResponse(
                ok=False,
                error=str(exc),
                error_code=ERR_INTERNAL,
                request_id=req.request_id,
            )
        return IpcResponse(ok=True, payload=result, request_id=req.request_id)

    def stop(self) -> None:
        """Stop accepting connections, close the socket, and unlink the socket file."""
        self._stop_event.set()
        if self._sock is not None:
            try:
                self._sock.close()
            except OSError:
                pass
            self._sock = None
        if self._thread is not None:
            self._thread.join(timeout=2.0)
            self._thread = None
        self.socket_path.unlink(missing_ok=True)

    def __enter__(self) -> IpcServer:
        self.start()
        return self

    def __exit__(self, *_exc: object) -> None:
        self.stop()
