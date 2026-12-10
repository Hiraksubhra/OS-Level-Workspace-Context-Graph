"""Unit tests for safe `/proc` readers and terminal shell collector."""

from __future__ import annotations

import pathlib
import subprocess
import sys
from unittest.mock import patch

import psutil

from wcg.capture.terminal import TerminalCollector
from wcg.util.proc import (
    ProcessInfo,
    _parse_proc_stat,
    read_proc_cmdline,
    read_proc_cwd,
    read_process_info,
)


def test_read_spawned_subprocess_cwd_and_cmdline(tmp_path: pathlib.Path) -> None:
    workdir = tmp_path / "spawn_dir"
    workdir.mkdir()
    python_exe = getattr(sys, "_base_executable", sys.executable)
    proc = subprocess.Popen(
        [python_exe, "-c", "import time; print('ready', flush=True); time.sleep(10)"],
        cwd=str(workdir),
        stdout=subprocess.PIPE,
        text=True,
    )
    try:
        assert proc.stdout is not None
        assert proc.stdout.readline().strip() == "ready"
        cwd = read_proc_cwd(proc.pid)
        cmdline = read_proc_cmdline(proc.pid)
        assert cwd is not None
        assert pathlib.Path(cwd).resolve() == workdir.resolve()
        assert len(cmdline) >= 2
        assert "time.sleep" in " ".join(cmdline)
    finally:
        if proc.stdout is not None:
            proc.stdout.close()
        proc.terminate()
        proc.wait(timeout=5)


def test_disappeared_pid_returns_none_and_empty() -> None:
    proc = subprocess.Popen([sys.executable, "-c", "pass"])
    pid = proc.pid
    proc.wait(timeout=5)

    assert read_proc_cwd(pid) is None
    assert read_proc_cmdline(pid) == []
    assert read_process_info(pid) is None


def test_permission_denied_is_handled_gracefully(tmp_path: pathlib.Path) -> None:
    fake_proc = tmp_path / "proc"
    pid_dir = fake_proc / "1234"
    pid_dir.mkdir(parents=True)
    (pid_dir / "stat").write_text("1234 (bash) S 1000 1234 1234 0 -1\n", encoding="utf-8")

    with (
        patch("wcg.util.proc.os.readlink", side_effect=PermissionError("denied")),
        patch("pathlib.Path.read_bytes", side_effect=PermissionError("denied")),
    ):
        assert read_proc_cwd(1234, proc_root=fake_proc) is None
        assert read_proc_cmdline(1234, proc_root=fake_proc) == []

    with patch("wcg.util.proc.psutil.Process", side_effect=psutil.AccessDenied(pid=1234)):
        missing_proc = tmp_path / "no_proc"
        assert read_proc_cwd(1234, proc_root=missing_proc) is None
        assert read_proc_cmdline(1234, proc_root=missing_proc) == []


def test_parse_proc_stat_handles_spaces_and_parens() -> None:
    parsed = _parse_proc_stat("4242 (Web Content (1)) S 999 4242 4242 0 -1")
    assert parsed == ("Web Content (1)", 999)


def test_terminal_collector_filters_uid_and_captures_children() -> None:
    processes = [
        ProcessInfo(
            pid=100,
            ppid=1,
            name="bash",
            cwd="/home/dev/project",
            cmdline=["-bash"],
            uid=1000,
        ),
        ProcessInfo(
            pid=101,
            ppid=100,
            name="pytest",
            cwd="/home/dev/project",
            cmdline=["pytest", "-q"],
            uid=1000,
        ),
        ProcessInfo(
            pid=200,
            ppid=1,
            name="bash",
            cwd="/root",
            cmdline=["bash"],
            uid=0,
        ),
        ProcessInfo(
            pid=300,
            ppid=1,
            name="zsh",
            cwd=None,
            cmdline=["zsh"],
            uid=1000,
        ),
    ]
    collector = TerminalCollector(
        current_uid=1000,
        exclude_pids=set(),
        process_lister=lambda: processes,
    )
    terminals = collector.collect()
    assert len(terminals) == 1
    assert terminals[0].pid == 100
    assert terminals[0].shell == "bash"
    assert terminals[0].cwd == "/home/dev/project"
    assert terminals[0].children == ["pytest"]
