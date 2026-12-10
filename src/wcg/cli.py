"""Command-line interface for Workspace Context Graph (`wcg`)."""

from __future__ import annotations

import argparse
from collections.abc import Sequence

from wcg import __version__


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

    subparsers = parser.add_subparsers(dest="command", required=True)

    snap = subparsers.add_parser("snapshot", help="Capture the current workspace state.")
    snap.add_argument("workspace", help="Name of the workspace to snapshot.")

    switch = subparsers.add_parser("switch", help="Switch to a stored workspace snapshot.")
    switch.add_argument("workspace", help="Name of the target workspace.")

    subparsers.add_parser("status", help="Show tracked workspaces and daemon status.")

    return parser


def main(argv: Sequence[str] | None = None) -> int:
    """CLI entry point."""
    parser = build_parser()
    args = parser.parse_args(argv)
    print(f"wcg {args.command}: not yet implemented")
    return 0
