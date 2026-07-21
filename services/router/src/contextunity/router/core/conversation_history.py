"""Router-owned projection into Brain Conversation History append contracts."""

from __future__ import annotations

from typing import Protocol
from uuid import UUID

from contextunity.core.sdk.conversation import (
    ConversationAppendReceipt,
    ConversationKind,
    ConversationRecordRef,
    ConversationRole,
    conversation_content_hash,
    conversation_record_id,
    conversation_source_hash,
)
from contextunity.core.types import JsonDict


class ConversationHistoryAppender(Protocol):
    """Narrow SDK capability required by the Router projection."""

    async def append_conversation_record(
        self,
        *,
        record_id: UUID,
        tenant_id: str,
        user_id: str,
        session_id: str | None,
        role: ConversationRole,
        kind: ConversationKind,
        content: str,
        content_hash: str,
        source_hash: str,
        graph_run_id: UUID | None,
        idempotency_key: str,
        metadata: JsonDict | None = None,
    ) -> ConversationAppendReceipt: ...


async def append_router_conversation_record(
    client: ConversationHistoryAppender,
    *,
    tenant_id: str,
    user_id: str,
    session_id: str | None,
    content: str,
    role: ConversationRole = "assistant",
    kind: ConversationKind = "turn_summary",
    graph_run_id: str | UUID | None = None,
    idempotency_key: str | None = None,
    metadata: JsonDict | None = None,
) -> ConversationRecordRef:
    """Derive immutable Router provenance and append through the typed SDK."""
    content_hash = conversation_content_hash(content)
    durable_key = idempotency_key or f"router:{session_id or 'none'}:{content_hash}"
    source_identity = f"router:{tenant_id}:{user_id}:{session_id or 'none'}:{durable_key}"
    parsed_run_id: UUID | None
    if isinstance(graph_run_id, UUID):
        parsed_run_id = graph_run_id
    elif isinstance(graph_run_id, str) and graph_run_id:
        parsed_run_id = UUID(graph_run_id)
    else:
        parsed_run_id = None
    record_id = conversation_record_id(tenant_id=tenant_id, idempotency_key=durable_key)
    source_hash = conversation_source_hash(source_identity)
    receipt = await client.append_conversation_record(
        record_id=record_id,
        tenant_id=tenant_id,
        user_id=user_id,
        session_id=session_id,
        role=role,
        kind=kind,
        content=content,
        content_hash=content_hash,
        source_hash=source_hash,
        graph_run_id=parsed_run_id,
        idempotency_key=durable_key,
        metadata=metadata,
    )
    if (
        receipt.record_id != record_id
        or receipt.content_hash != content_hash
        or receipt.source_hash != source_hash
    ):
        raise ValueError("Brain returned mismatched Conversation History append evidence")
    return ConversationRecordRef(
        record_id=receipt.record_id,
        tenant_id=tenant_id,
        source_hash=receipt.source_hash,
        graph_run_id=parsed_run_id,
        idempotency_key=durable_key,
    )


__all__ = ["append_router_conversation_record"]
