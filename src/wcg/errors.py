"""Classified exception and warning types for Workspace Context Graph."""

from __future__ import annotations


class WcgError(Exception):
    """Base exception for all `wcg` failures."""


class CaptureError(WcgError):
    """Raised when a collector fails to capture workspace state."""

    def __init__(self, collector: str, message: str) -> None:
        self.collector = collector
        super().__init__(f"[{collector}] {message}")


class RestoreError(WcgError):
    """Raised when restoring a workspace state fails unrecoverably."""

    def __init__(self, stage: str, message: str) -> None:
        self.stage = stage
        super().__init__(f"[{stage}] {message}")


class StoreError(WcgError):
    """Raised when reading or writing the SQLite context store fails."""


class IpcError(WcgError):
    """Raised when IPC framing, transport, or server execution fails."""


class PartialRestoreWarning(UserWarning):
    """Warning emitted when a workspace can only be partially restored."""
