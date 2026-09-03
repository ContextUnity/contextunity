"""Strict Conversation History domain-contract tests."""

from __future__ import annotations

from datetime import UTC, datetime, timedelta
from uuid import UUID, uuid4

import pytest
from contextunity.core.sdk.conversation import (
    ConversationRecord,
    ConversationRecordRef,
    conversation_content_hash,
    conversation_record_id,
    conversation_record_matches_append,
    conversation_record_ref_to_wire,
    conversation_record_to_wire,
    conversation_retention_evidence_hash,
    conversation_source_hash,
)
from contextunity.core.types import JsonDict
from pydantic import ValidationError

_CREATED_AT = datetime(2026, 1, 2, 3, 4, 5, tzinfo=UTC)


def _record(
    *,
    tenant_id: str = "tenant-a",
    idempotency_key: str = "router:key",
    content: str = "hello",
    session_id: str | None = "session-a",
    graph_run_id: UUID | None = None,
    created_at: datetime = _CREATED_AT,
    metadata: JsonDict | None = None,
) -> ConversationRecord:
    return ConversationRecord(
        record_id=conversation_record_id(tenant_id=tenant_id, idempotency_key=idempotency_key),
        tenant_id=tenant_id,
        user_id="user-a",
        session_id=session_id,
        role="user",
        kind="message",
        content=content,
        content_hash=conversation_content_hash(content),
        source_hash=conversation_source_hash("router:source"),
        graph_run_id=graph_run_id,
        created_at=created_at,
        metadata_version=1,
        idempotency_key=idempotency_key,
        metadata={} if metadata is None else metadata,
    )


def _matches_append(
    existing: ConversationRecord,
    *,
    content: str | None = None,
    created_at: datetime | None = None,
) -> bool:
    return conversation_record_matches_append(
        existing,
        record_id=existing.record_id,
        tenant_id=existing.tenant_id,
        user_id=existing.user_id,
        session_id=existing.session_id,
        role=existing.role,
        kind=existing.kind,
        content=existing.content if content is None else content,
        content_hash=existing.content_hash,
        source_hash=existing.source_hash,
        graph_run_id=existing.graph_run_id,
        metadata_version=existing.metadata_version,
        idempotency_key=existing.idempotency_key,
        metadata=existing.metadata,
        created_at=created_at,
    )


def test_conversation_record_ref_rejects_unknown_or_malformed_evidence() -> None:
    record_id = uuid4()
    graph_run_id = uuid4()
    source_hash = conversation_source_hash("router:source")
    ref = ConversationRecordRef(
        record_id=record_id,
        tenant_id="tenant-a",
        source_hash=source_hash,
        graph_run_id=graph_run_id,
        idempotency_key="router:key",
    )

    wire = conversation_record_ref_to_wire(ref)

    assert wire == {
        "record_id": str(record_id),
        "tenant_id": "tenant-a",
        "source_hash": source_hash,
        "graph_run_id": str(graph_run_id),
        "idempotency_key": "router:key",
    }
    assert "content" not in wire
    assert (
        conversation_record_ref_to_wire(
            ConversationRecordRef(
                record_id=record_id,
                tenant_id="tenant-a",
                source_hash=source_hash,
                graph_run_id=None,
                idempotency_key="router:key",
            )
        )["graph_run_id"]
        is None
    )

    with pytest.raises(ValidationError):
        ConversationRecordRef.model_validate(
            {
                "record_id": str(uuid4()),
                "tenant_id": "tenant-a",
                "source_hash": source_hash,
                "graph_run_id": None,
                "idempotency_key": "router:key",
                "content": "must never be copied into a ref",
            }
        )

    with pytest.raises(ValidationError):
        ConversationRecordRef.model_validate(
            {
                "record_id": str(uuid4()),
                "tenant_id": "tenant-a",
                "source_hash": "not-a-digest",
                "graph_run_id": None,
                "idempotency_key": "router:key",
            }
        )


def test_conversation_record_matches_append_retry_is_exact_and_created_at_optional() -> None:
    record = _record()

    assert _matches_append(record, created_at=None) is True
    assert _matches_append(record, created_at=record.created_at) is True
    assert _matches_append(record, content="mutated", created_at=None) is False
    assert _matches_append(record, created_at=record.created_at + timedelta(seconds=1)) is False


def test_conversation_record_to_wire_preserves_content_and_tenant_scoped_identity() -> None:
    graph_run_id = uuid4()
    record = _record(graph_run_id=graph_run_id)
    wire = conversation_record_to_wire(record)

    assert wire["content"] == "hello"
    assert wire["content_hash"] == conversation_content_hash("hello")
    assert wire["record_id"] == str(record.record_id)
    assert wire["graph_run_id"] == str(graph_run_id)
    assert wire["created_at"] == record.created_at.isoformat()
    assert conversation_record_to_wire(_record(graph_run_id=None))["graph_run_id"] is None
    assert conversation_record_id(tenant_id="tenant-a", idempotency_key="router:key") == record.record_id
    assert conversation_record_id(tenant_id="tenant-b", idempotency_key="router:key") != record.record_id

    with pytest.raises(ValidationError):
        ConversationRecord.model_validate(
            {
                "record_id": str(record.record_id),
                "tenant_id": record.tenant_id,
                "user_id": record.user_id,
                "session_id": record.session_id,
                "role": record.role,
                "kind": record.kind,
                "content": record.content,
                "content_hash": record.content_hash,
                "source_hash": record.source_hash,
                "graph_run_id": str(graph_run_id),
                "created_at": record.created_at.isoformat(),
                "metadata_version": record.metadata_version,
                "idempotency_key": record.idempotency_key,
                "metadata": record.metadata,
                "extra": "forbidden",
            }
        )


def test_conversation_retention_evidence_hash_is_order_independent_and_tenant_scoped() -> None:
    cutoff = datetime(2026, 2, 1, tzinfo=UTC)
    first = uuid4()
    second = uuid4()
    left = conversation_retention_evidence_hash(
        tenant_id="tenant-a",
        cutoff=cutoff,
        record_ids=[first, second],
    )
    right = conversation_retention_evidence_hash(
        tenant_id="tenant-a",
        cutoff=cutoff,
        record_ids=[second, first],
    )
    other_tenant = conversation_retention_evidence_hash(
        tenant_id="tenant-b",
        cutoff=cutoff,
        record_ids=[first, second],
    )

    assert left == right
    assert left.startswith("sha256:")
    assert other_tenant != left
