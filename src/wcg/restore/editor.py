"""Restore executor for editor workspace folders, open files, and cursor positions."""

from __future__ import annotations

import dataclasses
import os
import pathlib
import shutil
import subprocess
from collections.abc import Callable, Sequence
from typing import Any

from wcg.errors import IpcError
from wcg.ipc.client import IpcClient
from wcg.restore.planner import ACTION_OPEN_EDITOR, RestoreAction
from wcg.util.paths import default_socket_path

EditorOpener = Callable[[list[str], list[dict[str, Any]]], bool]


def _default_code_opener(folders: list[str], open_files: list[dict[str, Any]]) -> bool:
    if not (os.environ.get("DISPLAY") or os.environ.get("WAYLAND_DISPLAY")):
        return False
    code_bin = shutil.which("code")
    if code_bin is None:
        return False

    launched_any = False
    for folder in folders:
        if pathlib.Path(folder).is_dir():
            subprocess.Popen(
                [code_bin, folder],
                stdin=subprocess.DEVNULL,
                stdout=subprocess.DEVNULL,
                stderr=subprocess.DEVNULL,
                start_new_session=True,
            )
            launched_any = True

    for entry in open_files:
        fpath = str(entry.get("path", ""))
        if not fpath or not pathlib.Path(fpath).is_file():
            continue
        line = int(entry.get("line", 1))
        col = int(entry.get("column", 1))
        subprocess.Popen(
            [code_bin, "--goto", f"{fpath}:{line}:{col}"],
            stdin=subprocess.DEVNULL,
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
            start_new_session=True,
        )
        launched_any = True
    return launched_any


@dataclasses.dataclass(slots=True)
class EditorRestoreResult:
    """Summary of editor restoration actions."""

    restored: list[str] = dataclasses.field(default_factory=list)
    warnings: list[str] = dataclasses.field(default_factory=list)


class EditorRestorer:
    """Restores open editor folders and files via IPC extension or `code --goto`."""

    def __init__(
        self,
        *,
        socket_path: pathlib.Path | None = None,
        opener: EditorOpener = _default_code_opener,
    ) -> None:
        self._socket_path = socket_path or default_socket_path()
        self._opener = opener

    def apply(self, actions: Sequence[RestoreAction]) -> EditorRestoreResult:
        """Execute `ACTION_OPEN_EDITOR` actions."""
        result = EditorRestoreResult()
        for action in actions:
            if action.kind != ACTION_OPEN_EDITOR:
                continue
            raw_folders = action.detail.get("workspace_folders", [])
            folders = [str(f) for f in raw_folders] if isinstance(raw_folders, list) else []
            raw_files = action.detail.get("open_files", [])
            files = [dict(f) for f in raw_files if isinstance(f, dict)]

            existing_folders = [f for f in folders if pathlib.Path(f).is_dir()]
            for missing_folder in folders:
                if missing_folder not in existing_folders:
                    result.warnings.append(
                        f"Editor workspace folder missing: '{missing_folder}'"
                    )

            existing_files: list[dict[str, Any]] = []
            for entry in files:
                fpath = str(entry.get("path", ""))
                if fpath and pathlib.Path(fpath).is_file():
                    existing_files.append(entry)
                elif fpath:
                    result.warnings.append(f"Editor file missing: '{fpath}'")

            if not existing_folders and not existing_files:
                continue

            # Try live IPC daemon first if an editor extension is actively polling.
            try:
                resp = IpcClient(self._socket_path, timeout_s=0.5).request(
                    "editor.restore",
                    {
                        "workspace_folders": existing_folders,
                        "open_files": existing_files,
                        "active_file": action.detail.get("active_file"),
                    },
                )
                if resp.ok and resp.payload.get("applied") is True:
                    result.restored.append(action.target)
                    continue
            except IpcError:
                pass

            try:
                if self._opener(existing_folders, existing_files):
                    result.restored.append(action.target)
                else:
                    result.warnings.append(
                        f"No graphical VS Code launcher available for '{action.target}'"
                    )
            except OSError as exc:
                result.warnings.append(f"Failed to restore editor '{action.target}': {exc}")
        return result
