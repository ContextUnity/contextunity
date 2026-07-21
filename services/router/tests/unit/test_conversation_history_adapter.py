"""Router projection tests for strict Conversation History append evidence."""

from __future__ import annotations

from uuid import UUID

import pytest
from contextunity.core.sdk.conversation import (
    ConversationAppendReceipt,
    ConversationKind,
    ConversationRole,
)
from contextunity.core.types import JsonDict

from contextunity.router.core.conversation_history import (
    append_router_conversation_record,
)


class _Appender:
    def __init__(self, *, mismatch: bool = False) -> None:
        self.mismatch = mismatch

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
        del (
            tenant_id,
            user_id,
            session_id,
            role,
            kind,
            content,
            graph_run_id,
            idempotency_key,
            metadata,
        )
        return ConversationAppendReceipt(
            record_id=record_id,
            outcome="created",
            content_hash=("sha256:" + "0" * 64) if self.mismatch else content_hash,
            source_hash=source_hash,
        )


@pytest.mark.asyncio
async def test_append_returns_typed_content_free_provenance() -> None:
    graph_run_id = UUID("12345678-1234-5678-9234-567812345678")
    ref = await append_router_conversation_record(
        _Appender(),
        tenant_id="tenant-a",
        user_id="user-a",
        session_id="session-a",
        content="hello",
        graph_run_id=graph_run_id,
        idempotency_key="router:key",
    )

    assert ref.tenant_id == "tenant-a"
    assert ref.graph_run_id == graph_run_id
    assert ref.idempotency_key == "router:key"
    assert not hasattr(ref, "content")


@pytest.mark.asyncio
async def test_append_rejects_mismatched_owner_receipt() -> None:
    with pytest.raises(ValueError, match="mismatched Conversation History"):
        await append_router_conversation_record(
            _Appender(mismatch=True),
            tenant_id="tenant-a",
            user_id="user-a",
            session_id=None,
            content="hello",
        )
