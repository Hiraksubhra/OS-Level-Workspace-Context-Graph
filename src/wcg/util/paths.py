"""XDG-compliant path resolution with safe cross-platform fallbacks."""

from __future__ import annotations

import os
import pathlib
import tempfile

APP_NAME = "wcg"


def _xdg_dir(env_var: str, fallback_rel: pathlib.Path) -> pathlib.Path:
    raw = os.environ.get(env_var, "").strip()
    if raw:
        return pathlib.Path(raw).expanduser()
    return pathlib.Path.home() / fallback_rel


def data_dir() -> pathlib.Path:
    """Return the XDG data directory for `wcg`."""
    return _xdg_dir("XDG_DATA_HOME", pathlib.Path(".local") / "share") / APP_NAME


def state_dir() -> pathlib.Path:
    """Return the XDG state directory for `wcg`."""
    return _xdg_dir("XDG_STATE_HOME", pathlib.Path(".local") / "state") / APP_NAME


def config_dir() -> pathlib.Path:
    """Return the XDG config directory for `wcg`."""
    return _xdg_dir("XDG_CONFIG_HOME", pathlib.Path(".config")) / APP_NAME


def runtime_dir() -> pathlib.Path:
    """Return the XDG runtime directory for `wcg` sockets and transient files."""
    raw = os.environ.get("XDG_RUNTIME_DIR", "").strip()
    if raw:
        return pathlib.Path(raw).expanduser() / APP_NAME
    getuid = getattr(os, "getuid", None)
    uid = str(getuid()) if callable(getuid) else "user"
    return pathlib.Path(tempfile.gettempdir()) / f"{APP_NAME}-{uid}"


def default_db_path() -> pathlib.Path:
    """Return the default SQLite database path."""
    return data_dir() / "wcg.db"


def default_socket_path() -> pathlib.Path:
    """Return the default Unix domain socket path."""
    return runtime_dir() / "wcg.sock"


def default_audit_log_path() -> pathlib.Path:
    """Return the default JSONL audit log path."""
    return state_dir() / "events.jsonl"
