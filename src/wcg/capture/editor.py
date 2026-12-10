"""Editor state collector communicating via IPC or local extension state file."""

from __future__ import annotations

import dataclasses
import json
import pathlib
from collections.abc import Mapping
from typing import Any

from wcg.errors import CaptureError, IpcError
from wcg.ipc.client import IpcClient
from wcg.models import EditorState
from wcg.util.paths import default_socket_path, runtime_dir


def default_editor_state_path() -> pathlib.Path:
    """Return the fallback JSON file where editor state may be cached."""
    return runtime_dir() / "editor_state.json"


@dataclasses.dataclass(slots=True)
class EditorCollector:
    """Collects open editor files and cursor positions from the IPC daemon or cache."""

    socket_path: pathlib.Path = dataclasses.field(default_factory=default_socket_path)
    state_file: pathlib.Path = dataclasses.field(default_factory=default_editor_state_path)
    timeout_s: float = 0.5
    name: str = "editor"

    def collect(self) -> list[EditorState]:
        """Fetch active `EditorState` entries, returning `[]` if no editor is connected."""
        client = IpcClient(self.socket_path, timeout_s=self.timeout_s)
        try:
            resp = client.request("editor.get_state")
            if resp.ok:
                return self._parse_payload(resp.payload)
        except IpcError:
            pass

        if self.state_file.is_file():
            try:
                raw = json.loads(self.state_file.read_text(encoding="utf-8"))
            except (OSError, json.JSONDecodeError) as exc:
                raise CaptureError(self.name, f"Corrupt editor state cache: {exc}") from exc
            if isinstance(raw, Mapping):
                return self._parse_payload(raw)

        return []

    def _parse_payload(self, payload: Mapping[str, Any]) -> list[EditorState]:
        raw_editors = payload.get("editors")
        if raw_editors is None and "open_files" in payload:
            raw_editors = [payload]
        if not raw_editors:
            return []
        if not isinstance(raw_editors, list):
            raise CaptureError(self.name, "Expected 'editors' list in editor state payload")
        try:
            return [EditorState.from_dict(item) for item in raw_editors]
        except ValueError as exc:
            raise CaptureError(self.name, f"Invalid editor state entry: {exc}") from exc
