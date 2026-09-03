"""Behavioral checks for auto-extract tenant selection."""

from __future__ import annotations

from uuid import NAMESPACE_URL, uuid5

import pytest
from contextunity.core import ContextToken
from contextunity.core.sdk.conversation import (
    ConversationRecordRef,
    conversation_source_hash,
)

from contextunity.router.cortex.memory.auto_extract import (
    AutoExtractJob,
    ConversationMessage,
    ResolvedAutoExtractPolicy,
    run_auto_extract,
)


def _conversation_ref(identity: str, *, tenant_id: str) -> ConversationRecordRef:
    return ConversationRecordRef(
        record_id=uuid5(NAMESPACE_URL, f"test:conversation:{tenant_id}:{identity}"),
        tenant_id=tenant_id,
        source_hash=conversation_source_hash(f"test:{tenant_id}:{identity}"),
        idempotency_key=f"test:{identity}",
    )


@pytest.mark.asyncio
@pytest.mark.parametrize("tenant_id", ["_doc", "_test", "_system", "_private"])
async def test_reserved_scope_is_skipped_before_model_or_storage_access(tenant_id: str) -> None:
    job = AutoExtractJob(
        tenant_id=tenant_id,
        user_id="fixture-user",
        session_id="session",
        graph_run_id=None,
        conversation_record_ref=_conversation_ref("conversation_record", tenant_id=tenant_id),
        messages=[ConversationMessage(role="user", content="fixture")],
        conversation_hash="sha256:fixture",
    )
    policy = ResolvedAutoExtractPolicy(
        enabled=True,
        graph_completion_enabled=True,
        graph_completion_hash_dedup=True,
        user_message_enabled=True,
        user_message_cooldown_seconds=0,
        min_messages=1,
        max_facts_per_extraction=1,
        max_cost_usd=0.001,
        confidence_threshold=0.5,
        extraction_model="fast",
        coordination_lease_seconds=300,
    )
    result = await run_auto_extract(
        job,
        access_token=ContextToken(token_id="fixture", allowed_tenants=(tenant_id,)),
        policy=policy,
    )
    assert result == {"accepted": 0, "skipped": True, "reason": "reserved_tenant_forbidden"}


pytestmark = pytest.mark.ordinary
