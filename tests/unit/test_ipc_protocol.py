"""Unit tests for length-prefixed IPC protocol framing and validation."""

from __future__ import annotations

import io
import struct

import pytest

from wcg.errors import IpcError
from wcg.ipc.protocol import HEADER_STRUCT, encode_frame, read_frame


def test_encode_and_read_frame_handles_chunked_reads() -> None:
    payload = {"action": "ping", "payload": {"k": "v"}, "request_id": "req-1"}
    wire = encode_frame(payload)
    stream = io.BytesIO(wire)

    # Simulate partial socket reads returning 1 byte at a time.
    decoded = read_frame(lambda n: stream.read(1))
    assert decoded == payload


def test_rejects_malformed_json_and_non_object() -> None:
    bad_body = b"{not valid json"
    wire = HEADER_STRUCT.pack(len(bad_body)) + bad_body
    stream = io.BytesIO(wire)
    with pytest.raises(IpcError, match="INVALID_JSON"):
        read_frame(stream.read)

    list_body = b"[1, 2, 3]"
    wire_list = HEADER_STRUCT.pack(len(list_body)) + list_body
    stream_list = io.BytesIO(wire_list)
    with pytest.raises(IpcError, match="INVALID_JSON"):
        read_frame(stream_list.read)


def test_rejects_oversize_messages() -> None:
    big_payload = {"action": "echo", "payload": {"blob": "x" * 2048}}
    with pytest.raises(IpcError, match="OVERSIZE"):
        encode_frame(big_payload, max_bytes=256)

    fake_header = struct.Struct("!I").pack(1024)
    stream = io.BytesIO(fake_header + b"a" * 1024)
    with pytest.raises(IpcError, match="OVERSIZE"):
        read_frame(stream.read, max_bytes=256)


def test_rejects_zero_length_and_truncated_frames() -> None:
    zero_stream = io.BytesIO(HEADER_STRUCT.pack(0))
    with pytest.raises(IpcError, match="BAD_REQUEST"):
        read_frame(zero_stream.read)

    trunc_stream = io.BytesIO(HEADER_STRUCT.pack(10) + b"abc")
    with pytest.raises(IpcError, match="Unexpected EOF"):
        read_frame(trunc_stream.read)
