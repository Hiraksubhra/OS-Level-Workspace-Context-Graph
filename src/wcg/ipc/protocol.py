"""Length-prefixed JSON framing and message types for `wcg` IPC."""

from __future__ import annotations

import dataclasses
import json
import struct
from collections.abc import Callable, Mapping
from typing import Any

from wcg.errors import IpcError

HEADER_STRUCT = struct.Struct("!I")
MAX_MESSAGE_BYTES = 4 * 1024 * 1024

ERR_INVALID_JSON = "INVALID_JSON"
ERR_OVERSIZE = "OVERSIZE"
ERR_BAD_REQUEST = "BAD_REQUEST"
ERR_UNKNOWN_ACTION = "UNKNOWN_ACTION"
ERR_INTERNAL = "INTERNAL"


@dataclasses.dataclass(frozen=True, slots=True)
class IpcRequest:
    """Client-to-server IPC request message."""

    action: str
    payload: dict[str, Any] = dataclasses.field(default_factory=dict)
    request_id: str | None = None

    def to_dict(self) -> dict[str, Any]:
        data: dict[str, Any] = {"action": self.action, "payload": dict(self.payload)}
        if self.request_id is not None:
            data["request_id"] = self.request_id
        return data

    @classmethod
    def from_dict(cls, data: Mapping[str, Any]) -> IpcRequest:
        action = data.get("action")
        if not isinstance(action, str) or not action.strip():
            raise IpcError(f"{ERR_BAD_REQUEST}: 'action' must be a non-empty string")
        payload = data.get("payload", {})
        if not isinstance(payload, Mapping):
            raise IpcError(f"{ERR_BAD_REQUEST}: 'payload' must be an object")
        req_id = data.get("request_id")
        if req_id is not None and not isinstance(req_id, str):
            raise IpcError(f"{ERR_BAD_REQUEST}: 'request_id' must be a string or null")
        return cls(action=action, payload=dict(payload), request_id=req_id)


@dataclasses.dataclass(frozen=True, slots=True)
class IpcResponse:
    """Server-to-client IPC response message."""

    ok: bool
    payload: dict[str, Any] = dataclasses.field(default_factory=dict)
    error: str | None = None
    error_code: str | None = None
    request_id: str | None = None

    def to_dict(self) -> dict[str, Any]:
        data: dict[str, Any] = {"ok": self.ok, "payload": dict(self.payload)}
        if self.error is not None:
            data["error"] = self.error
        if self.error_code is not None:
            data["error_code"] = self.error_code
        if self.request_id is not None:
            data["request_id"] = self.request_id
        return data

    @classmethod
    def from_dict(cls, data: Mapping[str, Any]) -> IpcResponse:
        ok = data.get("ok")
        if not isinstance(ok, bool):
            raise IpcError(f"{ERR_BAD_REQUEST}: 'ok' must be a boolean")
        payload = data.get("payload", {})
        if not isinstance(payload, Mapping):
            raise IpcError(f"{ERR_BAD_REQUEST}: 'payload' must be an object")
        error = data.get("error")
        if error is not None and not isinstance(error, str):
            raise IpcError(f"{ERR_BAD_REQUEST}: 'error' must be a string or null")
        error_code = data.get("error_code")
        if error_code is not None and not isinstance(error_code, str):
            raise IpcError(f"{ERR_BAD_REQUEST}: 'error_code' must be a string or null")
        req_id = data.get("request_id")
        if req_id is not None and not isinstance(req_id, str):
            raise IpcError(f"{ERR_BAD_REQUEST}: 'request_id' must be a string or null")
        return cls(
            ok=ok,
            payload=dict(payload),
            error=error,
            error_code=error_code,
            request_id=req_id,
        )


def encode_frame(
    payload: Mapping[str, Any], *, max_bytes: int = MAX_MESSAGE_BYTES
) -> bytes:
    """Serialize `payload` to UTF-8 JSON with a 4-byte length prefix."""
    try:
        body = json.dumps(dict(payload), separators=(",", ":")).encode("utf-8")
    except (TypeError, ValueError) as exc:
        raise IpcError(f"{ERR_INVALID_JSON}: Failed to encode IPC JSON: {exc}") from exc
    if not body:
        raise IpcError(f"{ERR_BAD_REQUEST}: Empty IPC payload")
    if len(body) > max_bytes:
        raise IpcError(
            f"{ERR_OVERSIZE}: Message size {len(body)} bytes exceeds limit of {max_bytes}"
        )
    return HEADER_STRUCT.pack(len(body)) + body


def decode_payload(
    raw_body: bytes, *, max_bytes: int = MAX_MESSAGE_BYTES
) -> dict[str, Any]:
    """Decode and validate a UTF-8 JSON object body."""
    if not raw_body:
        raise IpcError(f"{ERR_BAD_REQUEST}: Empty IPC frame body")
    if len(raw_body) > max_bytes:
        raise IpcError(
            f"{ERR_OVERSIZE}: Message size {len(raw_body)} bytes exceeds limit of {max_bytes}"
        )
    try:
        text = raw_body.decode("utf-8")
        decoded = json.loads(text)
    except (UnicodeDecodeError, json.JSONDecodeError) as exc:
        raise IpcError(f"{ERR_INVALID_JSON}: Malformed IPC JSON: {exc}") from exc
    if not isinstance(decoded, dict):
        raise IpcError(f"{ERR_INVALID_JSON}: IPC message must be a JSON object")
    return decoded


def _recv_exact(recv_fn: Callable[[int], bytes], size: int) -> bytes:
    """Read exactly `size` bytes from `recv_fn`, raising `IpcError` on EOF."""
    chunks: list[bytes] = []
    remaining = size
    while remaining > 0:
        chunk = recv_fn(remaining)
        if not chunk:
            raise IpcError(f"{ERR_BAD_REQUEST}: Unexpected EOF while reading IPC frame")
        chunks.append(chunk)
        remaining -= len(chunk)
    return b"".join(chunks)


def read_frame(
    recv_fn: Callable[[int], bytes], *, max_bytes: int = MAX_MESSAGE_BYTES
) -> dict[str, Any]:
    """Read one length-prefixed JSON frame using `recv_fn`."""
    header = _recv_exact(recv_fn, HEADER_STRUCT.size)
    (length,) = HEADER_STRUCT.unpack(header)
    if length == 0:
        raise IpcError(f"{ERR_BAD_REQUEST}: Zero-length IPC frame")
    if length > max_bytes:
        raise IpcError(
            f"{ERR_OVERSIZE}: Incoming frame length {length} exceeds limit of {max_bytes}"
        )
    body = _recv_exact(recv_fn, length)
    return decode_payload(body, max_bytes=max_bytes)


def write_frame(
    send_fn: Callable[[bytes], None],
    payload: Mapping[str, Any],
    *,
    max_bytes: int = MAX_MESSAGE_BYTES,
) -> None:
    """Encode and send a length-prefixed JSON frame via `send_fn`."""
    send_fn(encode_frame(payload, max_bytes=max_bytes))
