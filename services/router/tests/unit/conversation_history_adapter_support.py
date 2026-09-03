"""Typed public-SDK double for Conversation History adapter tests."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Literal
from uuid import UUID

from contextunity.core.sdk.conversation import (
    ConversationAppendReceipt,
    ConversationKind,
    ConversationRole,
)
from contextunity.core.types import JsonDict

ReceiptMismatch = Literal["none", "record_id", "content_hash", "source_hash"]


@dataclass(frozen=True)
class ConversationAppendCall:
    record_id: UUID
    tenant_id: str
    user_id: str
    session_id: str | None
    role: ConversationRole
    kind: ConversationKind
    content: str
    content_hash: str
    source_hash: str
    graph_run_id: UUID | None
    idempotency_key: str
    metadata: JsonDict | None


class RecordingConversationHistoryAppender:
    """Capture the public append request and return a typed owner receipt."""

    def __init__(self, *, receipt_mismatch: ReceiptMismatch = "none") -> None:
        self.calls: list[ConversationAppendCall] = []
        self.receipt_mismatch = receipt_mismatch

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
    ) -> ConversationAppendReceipt:
        self.calls.append(
            ConversationAppendCall(
                record_id=record_id,
                tenant_id=tenant_id,
                user_id=user_id,
                session_id=session_id,
                role=role,
                kind=kind,
                content=content,
                content_hash=content_hash,
                source_hash=source_hash,
                graph_run_id=graph_run_id,
                idempotency_key=idempotency_key,
                metadata=metadata,
            )
        )
        return ConversationAppendReceipt(
            record_id=UUID(int=0) if self.receipt_mismatch == "record_id" else record_id,
            outcome="created",
            content_hash=("sha256:" + "0" * 64)
            if self.receipt_mismatch == "content_hash"
            else content_hash,
            source_hash=("sha256:" + "0" * 64)
            if self.receipt_mismatch == "source_hash"
            else source_hash,
        )
