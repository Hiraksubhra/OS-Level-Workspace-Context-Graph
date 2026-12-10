"""Audit event schema for store, snapshot, restore, and hibernation operations."""

from __future__ import annotations

import dataclasses
import json
from collections.abc import Mapping
from typing import Any

from wcg.models import utc_now_iso

OP_SNAPSHOT = "snapshot"
OP_SWITCH = "switch"
OP_STORE = "store"
OP_HIBERNATE = "hibernate"
OP_RESTORE = "restore"

STATUS_OK = "ok"
STATUS_PARTIAL = "partial"
STATUS_ERROR = "error"

VALID_OPERATIONS = frozenset({OP_SNAPSHOT, OP_SWITCH, OP_STORE, OP_HIBERNATE, OP_RESTORE})
VALID_STATUSES = frozenset({STATUS_OK, STATUS_PARTIAL, STATUS_ERROR})
AUDIT_SCHEMA_VERSION = 1


@dataclasses.dataclass(frozen=True, slots=True)
class AuditEvent:
    """Structured telemetry and audit record for a single `wcg` operation."""

    operation: str
    status: str
    latency_ms: float
    workspace: str | None = None
    ts: str = dataclasses.field(default_factory=utc_now_iso)
    stages_ms: dict[str, float] = dataclasses.field(default_factory=dict)
    warnings: list[str] = dataclasses.field(default_factory=list)
    detail: dict[str, Any] = dataclasses.field(default_factory=dict)
    schema_version: int = AUDIT_SCHEMA_VERSION

    def __post_init__(self) -> None:
        if self.operation not in VALID_OPERATIONS:
            raise ValueError(f"Unsupported audit operation: '{self.operation}'")
        if self.status not in VALID_STATUSES:
            raise ValueError(f"Unsupported audit status: '{self.status}'")
        if self.latency_ms < 0:
            raise ValueError("`latency_ms` must be non-negative")

    def to_dict(self) -> dict[str, Any]:
        """Serialize event to a JSON-compatible dictionary."""
        return {
            "schema_version": self.schema_version,
            "ts": self.ts,
            "workspace": self.workspace,
            "operation": self.operation,
            "status": self.status,
            "latency_ms": self.latency_ms,
            "stages_ms": dict(self.stages_ms),
            "warnings": list(self.warnings),
            "detail": dict(self.detail),
        }

    def to_json(self) -> str:
        """Serialize event to a compact JSON line."""
        return json.dumps(self.to_dict(), sort_keys=True)

    @classmethod
    def from_dict(cls, data: Mapping[str, Any]) -> AuditEvent:
        """Validate and deserialize an `AuditEvent` dictionary."""
        op = data.get("operation")
        status = data.get("status")
        ts = data.get("ts")
        latency = data.get("latency_ms")
        ws = data.get("workspace")
        stages_raw = data.get("stages_ms", {})
        warnings_raw = data.get("warnings", [])
        detail_raw = data.get("detail", {})
        schema_ver = data.get("schema_version", AUDIT_SCHEMA_VERSION)

        if not isinstance(op, str):
            raise ValueError("Expected string for 'operation'")
        if not isinstance(status, str):
            raise ValueError("Expected string for 'status'")
        if not isinstance(ts, str) or not ts:
            raise ValueError("Expected non-empty string for 'ts'")
        if isinstance(latency, bool) or not isinstance(latency, int | float):
            raise ValueError("Expected numeric 'latency_ms'")
        if ws is not None and not isinstance(ws, str):
            raise ValueError("Expected string or null for 'workspace'")
        if not isinstance(stages_raw, Mapping):
            raise ValueError("Expected object for 'stages_ms'")
        stages_ms: dict[str, float] = {}
        for k, v in stages_raw.items():
            if not isinstance(k, str) or isinstance(v, bool) or not isinstance(v, int | float):
                raise ValueError("Expected dict[str, float] for 'stages_ms'")
            stages_ms[k] = float(v)
        if not isinstance(warnings_raw, list) or not all(
            isinstance(w, str) for w in warnings_raw
        ):
            raise ValueError("Expected list[str] for 'warnings'")
        if not isinstance(detail_raw, Mapping):
            raise ValueError("Expected object for 'detail'")
        if isinstance(schema_ver, bool) or not isinstance(schema_ver, int):
            raise ValueError("Expected int for 'schema_version'")

        return cls(
            operation=op,
            status=status,
            latency_ms=float(latency),
            workspace=ws,
            ts=ts,
            stages_ms=stages_ms,
            warnings=list(warnings_raw),
            detail=dict(detail_raw),
            schema_version=schema_ver,
        )

    @classmethod
    def from_json(cls, raw: str) -> AuditEvent:
        """Parse and validate an `AuditEvent` from a JSON string."""
        try:
            parsed = json.loads(raw)
        except json.JSONDecodeError as exc:
            raise ValueError(f"Invalid audit event JSON: {exc}") from exc
        if not isinstance(parsed, Mapping):
            raise ValueError("Audit event JSON must be an object")
        return cls.from_dict(parsed)
