"""Router projection tests for strict Conversation History append evidence."""

from __future__ import annotations

from uuid import UUID

import pytest
from contextunity.core.sdk.conversation import (
    ConversationKind,
    ConversationRole,
    conversation_content_hash,
    conversation_record_id,
    conversation_source_hash,
)
from contextunity.core.types import JsonDict

from contextunity.router.core.conversation_history import (
    append_router_conversation_record,
)

from .conversation_history_adapter_support import (
    ReceiptMismatch,
    RecordingConversationHistoryAppender,
)


@pytest.mark.asyncio
@pytest.mark.parametrize(
    ("run_id_input", "expected_run_id", "idempotency_key", "role", "kind"),
    (
        (
            "12345678-1234-5678-9234-567812345678",
            UUID("12345678-1234-5678-9234-567812345678"),
            None,
            "assistant",
            "turn_summary",
        ),
        (
            UUID("87654321-4321-8765-4321-876543218765"),
            UUID("87654321-4321-8765-4321-876543218765"),
            None,
            "assistant",
            "turn_summary",
        ),
        (None, None, None, "assistant", "turn_summary"),
        (None, None, "router:explicit", "user", "message"),
    ),
)
async def test_append_forwards_typed_sdk_request_and_returns_content_free_ref(
    run_id_input: str | UUID | None,
    expected_run_id: UUID | None,
    idempotency_key: str | None,
    role: ConversationRole,
    kind: ConversationKind,
) -> None:
    appender = RecordingConversationHistoryAppender()
    metadata: JsonDict = {"origin": "router", "attempt": 2}
    content = "hello"
    expected_content_hash = conversation_content_hash(content)
    expected_key = idempotency_key or f"router:session-a:{expected_content_hash}"
    expected_source_hash = conversation_source_hash(
        f"router:tenant-a:user-a:session-a:{expected_key}"
    )
    expected_record_id = conversation_record_id(tenant_id="tenant-a", idempotency_key=expected_key)

    ref = await append_router_conversation_record(
        appender,
        tenant_id="tenant-a",
        user_id="user-a",
        session_id="session-a",
        content=content,
        role=role,
        kind=kind,
        graph_run_id=run_id_input,
        idempotency_key=idempotency_key,
        metadata=metadata,
    )
    (call,) = appender.calls
    assert call.record_id == expected_record_id
    assert call.tenant_id == "tenant-a"
    assert call.user_id == "user-a"
    assert call.session_id == "session-a"
    assert call.role == role
    assert call.kind == kind
    assert call.content == content
    assert call.content_hash == expected_content_hash
    assert call.source_hash == expected_source_hash
    assert call.graph_run_id == expected_run_id
    assert call.idempotency_key == expected_key
    assert call.metadata is metadata
    assert not hasattr(ref, "content")


@pytest.mark.asyncio
@pytest.mark.parametrize("receipt_mismatch", ("record_id", "content_hash", "source_hash"))
async def test_append_fails_closed_for_mismatched_owner_receipt(
    receipt_mismatch: ReceiptMismatch,
) -> None:
    with pytest.raises(ValueError, match="mismatched Conversation History"):
        await append_router_conversation_record(
            RecordingConversationHistoryAppender(receipt_mismatch=receipt_mismatch),
            tenant_id="tenant-a",
            user_id="user-a",
            session_id=None,
            content="hello",
        )


pytestmark = pytest.mark.ordinary
