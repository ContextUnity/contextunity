"""Centralized schemas for contextunity.shield telemetry and audit."""

from typing import Any, NotRequired, TypedDict


class AuditEventDict(TypedDict):
    """Dictionary representation of a security audit event."""

    event_type: str
    timestamp: str
    request_id: str
    actor: str
    tenant: str
    severity: str
    source: str
    duration_ms: float
    details: NotRequired[dict[str, Any]]
