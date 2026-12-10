"""Restore executor for terminal working directories."""

from __future__ import annotations

import dataclasses
import os
import pathlib
import shutil
import subprocess
from collections.abc import Callable, Sequence

from wcg.restore.planner import ACTION_OPEN_TERMINAL, RestoreAction

TerminalLauncher = Callable[[str, list[str]], bool]

_EMULATOR_CANDIDATES: tuple[tuple[str, tuple[str, ...]], ...] = (
    ("gnome-terminal", ("--working-directory",)),
    ("xfce4-terminal", ("--working-directory",)),
    ("konsole", ("--workdir",)),
    ("alacritty", ("--working-directory",)),
    ("kitty", ("--directory",)),
    ("x-terminal-emulator", ()),
    ("xterm", ()),
)


def detect_terminal_command(cwd: str) -> list[str] | None:
    """Return an available GUI terminal command for `cwd`, or `None` in headless sessions."""
    if not (os.environ.get("DISPLAY") or os.environ.get("WAYLAND_DISPLAY")):
        return None
    for binary, dir_flag in _EMULATOR_CANDIDATES:
        resolved = shutil.which(binary)
        if resolved is None:
            continue
        if dir_flag:
            return [resolved, *dir_flag, cwd]
        return [resolved]
    return None


def default_terminal_launcher(cwd: str, _cmdline: list[str]) -> bool:
    """Spawn a detached terminal window at `cwd` if a graphical session is active."""
    cmd = detect_terminal_command(cwd)
    if cmd is None:
        return False
    subprocess.Popen(
        cmd,
        cwd=cwd,
        stdin=subprocess.DEVNULL,
        stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL,
        start_new_session=True,
    )
    return True


@dataclasses.dataclass(slots=True)
class TerminalRestoreResult:
    """Summary of terminal restoration attempts."""

    opened: list[str] = dataclasses.field(default_factory=list)
    skipped: list[str] = dataclasses.field(default_factory=list)
    warnings: list[str] = dataclasses.field(default_factory=list)


class TerminalRestorer:
    """Opens terminal sessions at stored working directories."""

    def __init__(self, *, launcher: TerminalLauncher = default_terminal_launcher) -> None:
        self._launcher = launcher

    def apply(self, actions: Sequence[RestoreAction]) -> TerminalRestoreResult:
        """Open terminals for `ACTION_OPEN_TERMINAL` actions."""
        result = TerminalRestoreResult()
        for action in actions:
            if action.kind != ACTION_OPEN_TERMINAL:
                continue
            cwd = action.target
            if not pathlib.Path(cwd).is_dir():
                result.warnings.append(f"Terminal directory missing: '{cwd}'")
                continue
            raw_cmdline = action.detail.get("cmdline", [])
            cmdline = [str(item) for item in raw_cmdline] if isinstance(raw_cmdline, list) else []
            try:
                launched = self._launcher(cwd, cmdline)
            except OSError as exc:
                result.warnings.append(f"Failed to launch terminal at '{cwd}': {exc}")
                continue
            if launched:
                result.opened.append(cwd)
            else:
                result.warnings.append(
                    f"No graphical terminal launcher available for '{cwd}'"
                )
                result.skipped.append(cwd)
        return result
