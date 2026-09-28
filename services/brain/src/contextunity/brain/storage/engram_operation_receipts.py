"""Shared validation and row codecs for durable service Engram receipts."""

from __future__ import annotations

import hashlib
from datetime import datetime, timezone
from typing import Protocol, cast
from uuid import UUID

from contextunity.core.engram_audience import EngramAudience
from contextunity.core.engram_operations import (
    EngramOperationActorAudit,
    EngramOperationFailureCode,
    EngramOperationReceipt,
    EngramOperationStatus,
    EngramServiceSelection,
    ServiceEngramOperationActorAudit,
    UserEngramOperationActorAudit,
)
from contextunity.core.engrams import EngramRecord
from contextunity.core.parsing import json_dumps

from contextunity.brain.engrams.owner import EngramOwner

SERVICE_OPERATION_KIND = "service_consolidation"
# Router permits a 120-second model call. Keep a 5-minute lease so selection,
# model completion, receipt finalization, and transport cleanup can all finish.
MAX_SERVICE_OPERATION_SECONDS = 300


class OperationReceiptRow(Protocol):
    """Minimal keyed row contract shared by sqlite3.Row and psycopg.Record."""

    def __getitem__(self, key: str) -> object: ...


def selection_digest(selection: EngramServiceSelection) -> str:
    """Hash the exact immutable selection, preserving its source order."""
    serialized = json_dumps(selection.model_dump(mode="json"), sort_keys=True, ensure_ascii=False)
    return hashlib.sha256(serialized.encode("utf-8")).hexdigest()


def operation_output_digest(record: EngramRecord) -> str:
    """Hash the canonical returned record for a committed receipt."""
    serialized = json_dumps(record.model_dump(mode="json"), sort_keys=True, ensure_ascii=False)
    return hashlib.sha256(serialized.encode("utf-8")).hexdigest()


def actor_audit_for_attempt(
    audience: EngramAudience, initiator_user_id: str | None
) -> EngramOperationActorAudit:
    """Bind receipt audit metadata to a verified initiator or Router service."""
    if audience.kind == "user":
        if initiator_user_id != audience.user_id:
            raise ValueError("User operation audit identity must match its audience")
        return UserEngramOperationActorAudit(kind="user", id=audience.user_id)
    if initiator_user_id is not None:
        return UserEngramOperationActorAudit(kind="user", id=initiator_user_id)
    return ServiceEngramOperationActorAudit(kind="service", id="contextunity.router")


def actor_audit_from_row(kind: object, actor_id: object) -> EngramOperationActorAudit:
    """Decode the closed audit identity persisted on one receipt row."""
    if kind == "user" and isinstance(actor_id, str):
        return UserEngramOperationActorAudit(kind="user", id=actor_id)
    if kind == "service" and actor_id == "contextunity.router":
        return ServiceEngramOperationActorAudit(kind="service", id="contextunity.router")
    raise ValueError("Engram operation receipt has invalid actor audit metadata")


def parse_datetime(value: object) -> datetime:
    """Normalize SQLite text and PostgreSQL timestamps to UTC-aware values."""
    if isinstance(value, datetime):
        parsed = value
    elif isinstance(value, str):
        parsed = datetime.fromisoformat(value.replace("Z", "+00:00"))
    else:
        raise ValueError("Engram operation receipt timestamp is invalid")
    if parsed.tzinfo is None:
        parsed = parsed.replace(tzinfo=timezone.utc)
    return parsed.astimezone(timezone.utc)


def timestamp_text(value: datetime) -> str:
    """Serialize one database timestamp as canonical UTC text for SQLite."""
    return value.astimezone(timezone.utc).isoformat(timespec="microseconds")


def receipt_from_row(
    row: OperationReceiptRow, *, audience: EngramAudience
) -> EngramOperationReceipt:
    """Build the strict public receipt from a scoped service-operation row."""
    actor = actor_audit_from_row(row["actor_audit_kind"], row["actor_audit_id"])
    owner = EngramOwner.from_audience(audience, producer_project_id=str(row["producer_project_id"]))
    tenant_id = _required_text(row, "tenant_id")
    owner_kind = _required_text(row, "owner_kind")
    owner_id = _required_text(row, "owner_id")
    operation_kind = _required_text(row, "operation_kind")
    if (tenant_id, owner_kind, owner_id, operation_kind) != (
        owner.tenant_id,
        owner.kind,
        owner.id,
        SERVICE_OPERATION_KIND,
    ):
        raise ValueError("Engram operation receipt is outside the exact owner scope")
    operation_id = _required_text(row, "operation_id")
    input_digest_version = _required_int(row, "input_digest_version")
    if input_digest_version != 2:
        raise ValueError("Engram operation receipt has an unsupported input digest version")
    failure_code = _optional_text(row, "failure_code")
    output_digest = _optional_text(row, "output_digest")
    engram_id = _optional_text(row, "engram_id")
    outcome_revision = _optional_int(row, "outcome_revision")
    status = cast(EngramOperationStatus, _required_text(row, "status"))
    return EngramOperationReceipt(
        operation_id=UUID(str(operation_id)),
        audience=audience,
        actor_audit=actor,
        input_digest_version=2,
        input_digest=_required_text(row, "request_digest"),
        attempt_count=_required_int(row, "attempt_count"),
        first_attempt_at=parse_datetime(row["first_attempt_at"]),
        last_attempt_at=parse_datetime(row["last_attempt_at"]),
        status=status,
        failure_code=cast(EngramOperationFailureCode | None, failure_code),
        engram_id=UUID(engram_id) if engram_id is not None else None,
        outcome_revision=outcome_revision,
        output_digest=output_digest,
    )


def _required_text(row: OperationReceiptRow, field: str) -> str:
    """Require one concrete text column from the persisted receipt."""
    value = row[field]
    if not isinstance(value, str) or not value:
        raise ValueError(f"Engram operation receipt {field} is invalid")
    return value


def _required_int(row: OperationReceiptRow, field: str) -> int:
    """Require one integral receipt field while rejecting booleans."""
    value = row[field]
    if isinstance(value, bool) or not isinstance(value, int):
        raise ValueError(f"Engram operation receipt {field} is invalid")
    return value


def _optional_int(row: OperationReceiptRow, field: str) -> int | None:
    """Decode one nullable integral receipt field."""
    value = row[field]
    if value is None:
        return None
    if isinstance(value, bool) or not isinstance(value, int):
        raise ValueError(f"Engram operation receipt {field} is invalid")
    return value


def _optional_text(row: OperationReceiptRow, field: str) -> str | None:
    """Decode one nullable text receipt field."""
    value = row[field]
    if value is None:
        return None
    if not isinstance(value, str):
        raise ValueError(f"Engram operation receipt {field} is invalid")
    return value


def owner_values(owner: EngramOwner, operation_id: UUID) -> tuple[str, str, str, str]:
    """Return the closed operation key in SQL parameter order."""
    return (owner.tenant_id, owner.kind, owner.id, str(operation_id))


__all__ = [
    "MAX_SERVICE_OPERATION_SECONDS",
    "SERVICE_OPERATION_KIND",
    "actor_audit_for_attempt",
    "operation_output_digest",
    "owner_values",
    "parse_datetime",
    "receipt_from_row",
    "selection_digest",
    "timestamp_text",
]
