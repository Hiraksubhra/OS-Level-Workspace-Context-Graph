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
from wcg.models import WorkspaceScope

EXIT_OK = 0
EXIT_ERROR = 1
EXIT_PARTIAL = 2


def _add_scope_arguments(parser: argparse.ArgumentParser) -> None:
    parser.add_argument(
        "--root",
        dest="roots",
        action="append",
        default=[],
        help="Include only terminals, repos, and editors under this directory (repeatable).",
    )
    parser.add_argument(
        "--project",
        dest="projects",
        action="append",
        default=[],
        help="Include only Docker containers from this Compose project (repeatable).",
    )
    parser.add_argument(
        "--url-allow",
        dest="url_allow",
        action="append",
        default=[],
        help="Include only browser tabs matching this host/URL/glob (repeatable).",
    )
    parser.add_argument(
        "--url-deny",
        dest="url_deny",
        action="append",
        default=[],
        help="Exclude browser tabs matching this host/URL/glob (repeatable).",
    )
    parser.add_argument(
        "--exclude-home",
        action="store_true",
        help="Ignore shells whose working directory is directly at $HOME.",
    )


def _scope_from_args(args: argparse.Namespace) -> WorkspaceScope:
    resolved_roots = [str(pathlib.Path(r).expanduser().resolve()) for r in args.roots]
    return WorkspaceScope(
        roots=resolved_roots,
        compose_projects=list(args.projects),
        url_allow=list(args.url_allow),
        url_deny=list(args.url_deny),
        exclude_home=bool(args.exclude_home),
    )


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
    snap.add_argument(
        "--save-scope",
        action="store_true",
        help="Persist any passed scope filters for future snapshots of this workspace.",
    )
    _add_scope_arguments(snap)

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

    scope_cmd = subparsers.add_parser(
        "scope", help="Configure or inspect capture filters for a workspace."
    )
    scope_cmd.add_argument("workspace", help="Name of the workspace.")
    scope_cmd.add_argument(
        "--clear",
        action="store_true",
        help="Clear all saved capture filters for this workspace.",
    )
    scope_cmd.add_argument(
        "--show",
        action="store_true",
        help="Display the saved capture filters for this workspace.",
    )
    _add_scope_arguments(scope_cmd)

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
            scope_override = _scope_from_args(args)
            res = engine.snapshot(
                args.workspace,
                extra_cwds=args.cwd,
                include_docker=not args.no_docker,
                scope=None if scope_override.is_empty else scope_override,
                save_scope=bool(args.save_scope),
            )
            snap = res.snapshot
            tab_count = sum(
                len(g.tabs) for b in snap.browsers for g in b.tab_groups
            )
            print(
                f"Saved snapshot '{snap.workspace}' v{snap.version} "
                f"(terminals={len(snap.terminals)}, git={len(snap.git_repos)}, "
                f"containers={len(snap.containers)}, editors={len(snap.editors)}, "
                f"tabs={tab_count}) in {res.total_ms:.1f} ms"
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

        if args.command == "scope":
            if args.clear:
                engine.set_scope(args.workspace, WorkspaceScope())
                print(f"Cleared capture scope for '{args.workspace}'.")
                return EXIT_OK

            incoming = _scope_from_args(args)
            if args.show or incoming.is_empty:
                current = engine.get_scope(args.workspace) or WorkspaceScope()
                print(json.dumps(current.to_dict(), indent=2))
                return EXIT_OK

            engine.set_scope(args.workspace, incoming)
            print(f"Saved capture scope for '{args.workspace}':")
            print(json.dumps(incoming.to_dict(), indent=2))
            return EXIT_OK
    except WcgError as exc:
        print(f"error: {exc}", file=sys.stderr)
        return EXIT_ERROR

    return EXIT_OK
