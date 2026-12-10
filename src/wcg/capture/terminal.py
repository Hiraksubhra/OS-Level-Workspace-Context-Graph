"""Collector for active shell / terminal processes."""

from __future__ import annotations

import os
import pathlib
from collections.abc import Callable

from wcg.errors import CaptureError
from wcg.models import TerminalState
from wcg.util.proc import ProcessInfo, iter_processes

DEFAULT_SHELLS: frozenset[str] = frozenset(
    {"bash", "zsh", "fish", "sh", "dash", "ksh", "tcsh", "csh"}
)


def _normalize_shell_name(raw: str) -> str:
    """Extract lowercase executable name, stripping leading login-shell `-`."""
    if not raw:
        return ""
    base = pathlib.PurePosixPath(raw.replace("\\", "/")).name
    if base.startswith("-"):
        base = base[1:]
    if base.endswith(".exe"):
        base = base[:-4]
    return base.lower()


def _detect_shell(info: ProcessInfo, shell_names: frozenset[str]) -> str | None:
    """Return matching shell name if `info` represents a shell process."""
    if info.cmdline:
        candidate = _normalize_shell_name(info.cmdline[0])
        if candidate in shell_names:
            return candidate
    name_candidate = _normalize_shell_name(info.name)
    if name_candidate in shell_names:
        return name_candidate
    return None


def _default_uid() -> int | None:
    getuid = getattr(os, "getuid", None)
    return int(getuid()) if callable(getuid) else None


class TerminalCollector:
    """Collects active shell processes belonging to the current user."""

    name = "terminal"

    def __init__(
        self,
        *,
        current_uid: int | None = None,
        shell_names: frozenset[str] = DEFAULT_SHELLS,
        exclude_pids: set[int] | None = None,
        process_lister: Callable[[], list[ProcessInfo]] = iter_processes,
    ) -> None:
        self.current_uid = _default_uid() if current_uid is None else current_uid
        self.shell_names = shell_names
        self.exclude_pids = set(exclude_pids) if exclude_pids is not None else {os.getpid()}
        self._process_lister = process_lister

    def collect(self) -> list[TerminalState]:
        """Discover shell processes with accessible working directories."""
        try:
            processes = self._process_lister()
        except Exception as exc:
            raise CaptureError(self.name, f"Failed to enumerate processes: {exc}") from exc

        children_by_ppid: dict[int, list[str]] = {}
        for proc in processes:
            if proc.pid in self.exclude_pids:
                continue
            label = proc.name or (
                pathlib.PurePosixPath(proc.cmdline[0]).name if proc.cmdline else str(proc.pid)
            )
            children_by_ppid.setdefault(proc.ppid, []).append(label)

        terminals: list[TerminalState] = []
        for proc in processes:
            if proc.pid in self.exclude_pids:
                continue
            if (
                self.current_uid is not None
                and proc.uid is not None
                and proc.uid != self.current_uid
            ):
                continue
            shell = _detect_shell(proc, self.shell_names)
            if shell is None or not proc.cwd:
                continue
            terminals.append(
                TerminalState(
                    pid=proc.pid,
                    cwd=proc.cwd,
                    cmdline=list(proc.cmdline),
                    shell=shell,
                    children=sorted(children_by_ppid.get(proc.pid, [])),
                )
            )

        terminals.sort(key=lambda t: (t.cwd, t.pid))
        return terminals
