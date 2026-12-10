"""Safe `/proc` and process inspection readers that handle races and permission errors."""

from __future__ import annotations

import dataclasses
import os
import pathlib

import psutil


@dataclasses.dataclass(frozen=True, slots=True)
class ProcessInfo:
    """Snapshot of a single OS process."""

    pid: int
    ppid: int
    name: str
    cwd: str | None
    cmdline: list[str]
    uid: int | None


def _parse_proc_stat(stat_text: str) -> tuple[str, int] | None:
    """Extract `(comm, ppid)` from `/proc/<pid>/stat`, safely handling spaces/parens in `comm`."""
    lparen = stat_text.find("(")
    rparen = stat_text.rfind(")")
    if lparen == -1 or rparen == -1 or rparen <= lparen:
        return None
    comm = stat_text[lparen + 1 : rparen]
    rest = stat_text[rparen + 2 :].split()
    if len(rest) < 2:
        return None
    try:
        ppid = int(rest[1])
    except ValueError:
        return None
    return comm, ppid


def read_proc_cwd(
    pid: int, *, proc_root: pathlib.Path = pathlib.Path("/proc")
) -> str | None:
    """Safely read a process's current working directory, returning `None` if inaccessible."""
    if proc_root.exists():
        cwd_link = proc_root / str(pid) / "cwd"
        try:
            return os.readlink(cwd_link)
        except (FileNotFoundError, ProcessLookupError, PermissionError, OSError):
            return None

    try:
        raw_cwd = psutil.Process(pid).cwd()
        return raw_cwd if isinstance(raw_cwd, str) else None
    except (psutil.NoSuchProcess, psutil.AccessDenied, psutil.ZombieProcess, OSError):
        return None


def read_proc_cmdline(
    pid: int, *, proc_root: pathlib.Path = pathlib.Path("/proc")
) -> list[str]:
    """Safely read a process's command-line arguments, returning `[]` if inaccessible."""
    if proc_root.exists():
        cmdline_path = proc_root / str(pid) / "cmdline"
        try:
            raw = cmdline_path.read_bytes()
        except (FileNotFoundError, ProcessLookupError, PermissionError, OSError):
            return []
        if not raw:
            return []
        parts = [arg.decode("utf-8", errors="replace") for arg in raw.split(b"\x00")]
        if parts and parts[-1] == "":
            parts.pop()
        return parts

    try:
        return list(psutil.Process(pid).cmdline())
    except (psutil.NoSuchProcess, psutil.AccessDenied, psutil.ZombieProcess, OSError):
        return []


def read_process_info(
    pid: int, *, proc_root: pathlib.Path = pathlib.Path("/proc")
) -> ProcessInfo | None:
    """Safely read basic metadata, cwd, and cmdline for `pid`."""
    if proc_root.exists():
        pid_dir = proc_root / str(pid)
        try:
            stat_info = pid_dir.stat()
            stat_text = (pid_dir / "stat").read_text(encoding="utf-8", errors="replace")
        except (FileNotFoundError, ProcessLookupError, PermissionError, OSError):
            return None

        parsed = _parse_proc_stat(stat_text)
        if parsed is None:
            return None
        name, ppid = parsed
        uid = int(stat_info.st_uid)
        cwd = read_proc_cwd(pid, proc_root=proc_root)
        cmdline = read_proc_cmdline(pid, proc_root=proc_root)
        return ProcessInfo(
            pid=pid,
            ppid=ppid,
            name=name,
            cwd=cwd,
            cmdline=cmdline,
            uid=uid,
        )

    try:
        proc = psutil.Process(pid)
        with proc.oneshot():
            name = proc.name()
            ppid = proc.ppid()
            try:
                cwd_val: str | None = proc.cwd()
            except (psutil.AccessDenied, psutil.NoSuchProcess, psutil.ZombieProcess, OSError):
                cwd_val = None
            try:
                cmdline = list(proc.cmdline())
            except (psutil.AccessDenied, psutil.NoSuchProcess, psutil.ZombieProcess, OSError):
                cmdline = []
            uid_val: int | None = None
            uids_fn = getattr(proc, "uids", None)
            if callable(uids_fn):
                try:
                    uid_val = int(uids_fn().real)
                except (psutil.AccessDenied, psutil.NoSuchProcess, OSError):
                    uid_val = None
        return ProcessInfo(
            pid=pid,
            ppid=ppid,
            name=name,
            cwd=cwd_val,
            cmdline=cmdline,
            uid=uid_val,
        )
    except (psutil.NoSuchProcess, psutil.AccessDenied, psutil.ZombieProcess, OSError):
        return None


def iter_processes(*, proc_root: pathlib.Path = pathlib.Path("/proc")) -> list[ProcessInfo]:
    """Return snapshots of all currently readable processes without failing on races."""
    results: list[ProcessInfo] = []
    if proc_root.exists():
        try:
            entries = list(proc_root.iterdir())
        except OSError:
            return results
        for entry in entries:
            if not entry.name.isdigit():
                continue
            info = read_process_info(int(entry.name), proc_root=proc_root)
            if info is not None:
                results.append(info)
        return results

    for proc in psutil.process_iter(attrs=["pid"]):
        pid = proc.info.get("pid")
        if isinstance(pid, int):
            info = read_process_info(pid, proc_root=proc_root)
            if info is not None:
                results.append(info)
    return results
