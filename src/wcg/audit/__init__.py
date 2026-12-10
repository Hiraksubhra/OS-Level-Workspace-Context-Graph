"""Structured audit events and dual-sink logging."""

from wcg.audit.events import (
    OP_HIBERNATE,
    OP_RESTORE,
    OP_SNAPSHOT,
    OP_STORE,
    OP_SWITCH,
    STATUS_ERROR,
    STATUS_OK,
    STATUS_PARTIAL,
    VALID_OPERATIONS,
    VALID_STATUSES,
    AuditEvent,
)
from wcg.audit.sinks import (
    AuditLogger,
    AuditSink,
    JsonlAuditSink,
    SqliteAuditSink,
)

__all__ = [
    "AuditEvent",
    "AuditLogger",
    "AuditSink",
    "JsonlAuditSink",
    "OP_HIBERNATE",
    "OP_RESTORE",
    "OP_SNAPSHOT",
    "OP_STORE",
    "OP_SWITCH",
    "STATUS_ERROR",
    "STATUS_OK",
    "STATUS_PARTIAL",
    "SqliteAuditSink",
    "VALID_OPERATIONS",
    "VALID_STATUSES",
]
