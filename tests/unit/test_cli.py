"""Basic CLI tests for Step 0 verification."""

from __future__ import annotations

import pytest

from wcg.cli import build_parser, main


def test_help_exits_zero(capsys: pytest.CaptureFixture[str]) -> None:
    parser = build_parser()
    with pytest.raises(SystemExit) as exc_info:
        parser.parse_args(["--help"])
    assert exc_info.value.code == 0
    out = capsys.readouterr().out
    assert "snapshot" in out
    assert "switch" in out
    assert "status" in out


def test_status_stub_returns_zero() -> None:
    assert main(["status"]) == 0
