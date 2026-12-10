"""Command-line interface for Workspace Context Graph (`wcg`)."""

from __future__ import annotations

import argparse
import dataclasses
import json
import pathlib
import signal
import sys
import threading
from collections.abc import Sequence

from wcg import __version__
from wcg.config import WcgConfig
from wcg.daemon import WcgDaemon
from wcg.engine import WorkspaceEngine
from wcg.errors import WcgError

EXIT_OK = 0
EXIT_ERROR = 1
EXIT_PARTIAL = 2


def build_parser() -> argparse.ArgumentParser:
    """Create the top-level argument parser for `wcg`."""
    parser = argparse.ArgumentParser(
        prog="wcg",
        description="Snapshot, switch and hibernate developer workspaces on Linux.",
    )
    parser.add_argument(
        "--version",
        action="version",
        version=f"%(prog)s {__version__}",
    )
    parser.add_argument(
        "--db",
        type=pathlib.Path,
        default=None,
        help="Override SQLite database path.",
    )
    parser.add_argument(
        "--no-audit",
        action="store_true",
        help="Disable audit event logging for this invocation.",
    )

    subparsers = parser.add_subparsers(dest="command", required=True)

    snap = subparsers.add_parser("snapshot", help="Capture the current workspace state.")
    snap.add_argument("workspace", help="Name of the workspace to snapshot.")
    snap.add_argument(
        "--cwd",
        action="append",
        default=[],
        help="Additional directory to inspect for Git state (repeatable).",
    )
    snap.add_argument(
        "--no-docker",
        action="store_true",
        help="Skip Docker container capture.",
    )

    switch = subparsers.add_parser("switch", help="Switch to a stored workspace snapshot.")
    switch.add_argument("workspace", help="Name of the target workspace.")
    switch.add_argument(
        "--version",
        dest="snapshot_version",
        type=int,
        default=None,
        help="Restore a specific snapshot version instead of the latest.",
    )
    switch.add_argument(
        "--no-docker",
        action="store_true",
        help="Skip Docker container pause/unpause/start actions.",
    )
    switch.add_argument(
        "--no-terminals",
        action="store_true",
        help="Skip launching terminal windows.",
    )

    status = subparsers.add_parser("status", help="Show tracked workspaces and daemon status.")
    status.add_argument(
        "--json",
        action="store_true",
        dest="as_json",
        help="Output status as JSON.",
    )

    logs = subparsers.add_parser("logs", help="Inspect recorded audit events.")
    logs.add_argument("--workspace", default=None, help="Filter events by workspace name.")
    logs.add_argument("--limit", type=int, default=20, help="Maximum events to display.")
    logs.add_argument(
        "--json",
        action="store_true",
        dest="as_json",
        help="Output events as JSON.",
    )

    subparsers.add_parser("daemon", help="Run the background IPC server for editor adapters.")

    return parser


def _make_config(db_override: pathlib.Path | None) -> WcgConfig:
    cfg = WcgConfig.from_env()
    if db_override is not None:
        return dataclasses.replace(cfg, db_path=db_override)
    return cfg


def main(argv: Sequence[str] | None = None) -> int:
    """CLI entry point."""
    parser = build_parser()
    args = parser.parse_args(argv)
    config = _make_config(args.db)
    engine = WorkspaceEngine(config, audit_enabled=not args.no_audit)

    try:
        if args.command == "snapshot":
            res = engine.snapshot(
                args.workspace,
                extra_cwds=args.cwd,
                include_docker=not args.no_docker,
            )
            snap = res.snapshot
            print(
                f"Saved snapshot '{snap.workspace}' v{snap.version} "
                f"(terminals={len(snap.terminals)}, git={len(snap.git_repos)}, "
                f"containers={len(snap.containers)}) in {res.total_ms:.1f} ms"
            )
            for warn in snap.warnings:
                print(f"warning: {warn}", file=sys.stderr)
            return EXIT_OK

        if args.command == "switch":
            sw_res = engine.switch(
                args.workspace,
                version=args.snapshot_version,
                include_docker=not args.no_docker,
                restore_terminals=not args.no_terminals,
            )
            print(
                f"Switched to '{sw_res.workspace}' v{sw_res.version} "
                f"({len(sw_res.plan.actions)} actions) in {sw_res.total_ms:.1f} ms"
            )
            if sw_res.summary:
                print("Where You Left Off:")
                for bullet in sw_res.summary:
                    print(f"  - {bullet}")
            for warn in sw_res.warnings:
                print(f"warning: {warn}", file=sys.stderr)
            return EXIT_PARTIAL if sw_res.partial else EXIT_OK

        if args.command == "status":
            st = engine.status()
            if args.as_json:
                payload = {
                    "active_workspace": st.active_workspace,
                    "ipc_running": st.ipc_running,
                    "workspaces": [dataclasses.asdict(w) for w in st.workspaces],
                }
                print(json.dumps(payload, indent=2))
            else:
                daemon_state = "running" if st.ipc_running else "stopped"
                print(f"IPC daemon: {daemon_state}")
                if not st.workspaces:
                    print("No workspaces captured yet.")
                for ws in st.workspaces:
                    marker = "*" if ws.active else " "
                    print(
                        f"{marker} {ws.name} (v{ws.latest_version}, "
                        f"snapshots={ws.snapshot_count}, updated={ws.updated_at})"
                    )
            return EXIT_OK

        if args.command == "logs":
            events = engine.events(workspace=args.workspace, limit=args.limit)
            if args.as_json:
                print(json.dumps([e.to_dict() for e in events], indent=2))
            else:
                if not events:
                    print("No audit events recorded.")
                for ev in events:
                    ws_label = ev.workspace or "-"
                    print(
                        f"{ev.ts} [{ev.status}] {ev.operation} ws={ws_label} "
                        f"{ev.latency_ms:.1f}ms warnings={len(ev.warnings)}"
                    )
            return EXIT_OK

        if args.command == "daemon":
            stop_ev = threading.Event()

            def _handle_sig(_signum: int, _frame: object) -> None:
                stop_ev.set()

            signal.signal(signal.SIGINT, _handle_sig)
            if hasattr(signal, "SIGTERM"):
                signal.signal(signal.SIGTERM, _handle_sig)

            with WcgDaemon(config):
                print(f"wcg daemon listening on {config.socket_path}", flush=True)
                stop_ev.wait()
            return EXIT_OK
    except WcgError as exc:
        print(f"error: {exc}", file=sys.stderr)
        return EXIT_ERROR

    return EXIT_OK
