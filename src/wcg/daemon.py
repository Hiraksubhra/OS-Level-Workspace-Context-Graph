"""Background IPC daemon holding live editor state and restore requests."""

from __future__ import annotations

import json
import pathlib
import threading
from typing import Any

from wcg.capture.editor import default_editor_state_path
from wcg.config import WcgConfig
from wcg.ipc.server import IpcServer


class WcgDaemon:
    """Hosts the `wcg` Unix domain socket IPC server for CLI and editor integration."""

    def __init__(
        self,
        config: WcgConfig | None = None,
        *,
        editor_state_file: pathlib.Path | None = None,
    ) -> None:
        self.config = config or WcgConfig.from_env()
        self.editor_state_file = editor_state_file or default_editor_state_path()
        self._lock = threading.Lock()
        self._editor_state: dict[str, Any] = {"editors": []}
        self._pending_restore: dict[str, Any] | None = None
        self.server = IpcServer(
            self.config.socket_path,
            handlers={
                "editor.push_state": self._handle_push_state,
                "editor.get_state": self._handle_get_state,
                "editor.restore": self._handle_restore,
                "editor.poll_restore": self._handle_poll_restore,
            },
            max_bytes=self.config.max_ipc_message_bytes,
        )

    def _handle_push_state(self, payload: dict[str, Any]) -> dict[str, Any]:
        with self._lock:
            self._editor_state = dict(payload)
            self.editor_state_file.parent.mkdir(parents=True, exist_ok=True)
            self.editor_state_file.write_text(
                json.dumps(self._editor_state, sort_keys=True),
                encoding="utf-8",
            )
        return {"stored": True}

    def _handle_get_state(self, _payload: dict[str, Any]) -> dict[str, Any]:
        with self._lock:
            return dict(self._editor_state)

    def _handle_restore(self, payload: dict[str, Any]) -> dict[str, Any]:
        with self._lock:
            self._pending_restore = dict(payload)
        return {"applied": True}

    def _handle_poll_restore(self, _payload: dict[str, Any]) -> dict[str, Any]:
        with self._lock:
            pending = self._pending_restore
            self._pending_restore = None
        return dict(pending) if pending is not None else {}

    def start(self) -> None:
        """Start the IPC server."""
        self.server.start()

    def stop(self) -> None:
        """Stop the IPC server."""
        self.server.stop()

    def __enter__(self) -> WcgDaemon:
        self.start()
        return self

    def __exit__(self, *_exc: object) -> None:
        self.stop()
