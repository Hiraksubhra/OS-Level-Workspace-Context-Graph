"""Integration tests for Unix domain socket IPC server and client."""

from __future__ import annotations

import os
import pathlib
import socket
import stat
import tempfile

import pytest

from wcg.errors import IpcError
from wcg.ipc import IpcClient, IpcServer

pytestmark = pytest.mark.skipif(
    not hasattr(socket, "AF_UNIX"),
    reason="AF_UNIX sockets are unavailable on this platform",
)


def test_ipc_roundtrip_and_permissions() -> None:
    # Use a short directory under /tmp (or system temp) to stay below AF_UNIX's 108-byte limit.
    with tempfile.TemporaryDirectory(prefix="wcg-") as tmp_dir:
        sock_path = pathlib.Path(tmp_dir) / "wcg.sock"

        with IpcServer(
            sock_path,
            handlers={"echo": lambda payload: {"echo": payload}},
        ):
            assert sock_path.exists()
            if os.name == "posix":
                mode = stat.S_IMODE(sock_path.stat().st_mode)
                assert mode == 0o600

            client = IpcClient(sock_path)
            assert client.ping() is True

            resp = client.request("echo", {"workspace": "typical"}, request_id="r1")
            assert resp.ok is True
            assert resp.request_id == "r1"
            assert resp.payload == {"echo": {"workspace": "typical"}}

            missing = client.request("no_such_action")
            assert missing.ok is False
            assert missing.error_code == "UNKNOWN_ACTION"

        assert not sock_path.exists()


def test_ipc_client_raises_on_missing_socket() -> None:
    with tempfile.TemporaryDirectory(prefix="wcg-") as tmp_dir:
        client = IpcClient(pathlib.Path(tmp_dir) / "missing.sock", timeout_s=0.5)
        with pytest.raises(IpcError):
            client.request("ping")
        assert client.ping() is False
