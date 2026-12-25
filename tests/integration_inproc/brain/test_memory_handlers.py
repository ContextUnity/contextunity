"""Conversation History contracts through the authenticated Brain RPC seam."""

from __future__ import annotations

from collections.abc import AsyncIterator
from datetime import datetime, timedelta, timezone
from uuid import UUID

import pytest
from contextunity.core.exceptions import PlatformServiceError
from contextunity.core.permissions import Permissions
from contextunity.core.sdk.clients.brain import BrainClient
from contextunity.core.sdk.conversation import (
    ConversationAppendReceipt,
    conversation_content_hash,
    conversation_retention_evidence_hash,
)

from tests.integration_inproc.brain.harness import BrainHarness

pytestmark = [pytest.mark.integration, pytest.mark.inproc]

RECORD_ID = UUID("11111111-1111-4111-8111-111111111111")
OTHER_RECORD_ID = UUID("22222222-2222-4222-8222-222222222222")
_WRITE = (Permissions.MEMORY_WRITE,)
_READ = (Permissions.MEMORY_READ,)


async def append_record(
    client: BrainClient,
    *,
    record_id: UUID = RECORD_ID,
    idempotency_key: str = "test:1",
    tenant_id: str = "tenant-a",
    user_id: str = "user-a",
) -> ConversationAppendReceipt:
    return await client.append_conversation_record(
        record_id=record_id,
        tenant_id=tenant_id,
        user_id=user_id,
        session_id="session-a",
        role="user",
        kind="message",
        content="hello",
        content_hash=conversation_content_hash("hello"),
        source_hash="sha256:" + "b" * 64,
        graph_run_id=None,
        idempotency_key=idempotency_key,
        metadata={"source": "handler-context"},
    )


async def recent_record_ids(harness: BrainHarness) -> list[UUID]:
    async with harness.client(permissions=_READ) as client:
        records = await client.query_conversation_history(
            tenant_id="tenant-a", projection="recent", user_id="user-a", limit=10
        )
    return [record.record_id for record in records]


async def test_conversation_client_appends_and_streams_owned_record() -> None:
    async with BrainHarness() as harness, harness.client(role="memory") as client:
        receipt = await append_record(client)
        records = await client.query_conversation_history(
            tenant_id="tenant-a", projection="recent", user_id="user-a", limit=1
        )

    assert receipt.outcome == "created"
    assert [record.record_id for record in records] == [RECORD_ID]
    assert records[0].content_hash == conversation_content_hash("hello")


@pytest.fixture
async def two_user_session() -> AsyncIterator[BrainHarness]:
    """Serve one session holding a record of each of two users."""
    async with BrainHarness() as harness:
        async with harness.client(permissions=_WRITE) as user_a:
            await append_record(user_a)
        async with harness.client(permissions=_WRITE, user_id="user-b") as user_b:
            await append_record(user_b, record_id=OTHER_RECORD_ID, idempotency_key="test:user-b", user_id="user-b")
        yield harness


@pytest.mark.parametrize("requested_user", (None, "user-b"), ids=("tenant-wide", "cross-user"))
async def test_session_projection_requires_matching_user(
    two_user_session: BrainHarness, requested_user: str | None
) -> None:
    async with two_user_session.client(permissions=_READ) as user_a:
        with pytest.raises(PlatformServiceError, match=r"\[SECURITY_ERROR\] Security request denied") as denied:
            await user_a.query_conversation_history(
                tenant_id="tenant-a", projection="session", session_id="session-a", user_id=requested_user
            )
        owned_records = await user_a.query_conversation_history(
            tenant_id="tenant-a", projection="session", session_id="session-a", user_id="user-a"
        )
    async with two_user_session.client(permissions=(Permissions.ADMIN_READ,), user_id=None) as admin:
        records = await admin.query_conversation_history(
            tenant_id="tenant-a", projection="session", session_id="session-a"
        )
    assert [record.record_id for record in owned_records] == [RECORD_ID]
    assert {record.record_id for record in records} == {RECORD_ID, OTHER_RECORD_ID}
    assert "PERMISSION_DENIED" in str(denied.value)
    assert denied.value.details["upstream_error_code"] == "SECURITY_ERROR"


async def test_session_projection_filters_records_by_owner(two_user_session: BrainHarness) -> None:
    async with two_user_session.client(permissions=_READ) as user_a:
        owned_records = await user_a.query_conversation_history(
            tenant_id="tenant-a", projection="session", session_id="session-a", user_id="user-a"
        )
    async with two_user_session.client(permissions=(Permissions.ADMIN_READ,), user_id=None) as admin:
        admin_records = await admin.query_conversation_history(
            tenant_id="tenant-a", projection="session", session_id="session-a"
        )

    assert [record.record_id for record in owned_records] == [RECORD_ID]
    assert {record.record_id for record in admin_records} == {RECORD_ID, OTHER_RECORD_ID}


@pytest.mark.parametrize(("tenant_id", "user_id"), (("tenant-b", "user-a"), ("tenant-a", "user-b")))
async def test_conversation_client_rejects_tenant_and_user_spoof_without_mutation(tenant_id: str, user_id: str) -> None:
    async with BrainHarness() as harness:
        async with harness.client(permissions=_WRITE, user_id=None) as client:
            with pytest.raises(PlatformServiceError, match="PERMISSION_DENIED"):
                await append_record(client, tenant_id=tenant_id, user_id=user_id)

        assert (await harness.storage.get_conversation_history_stats(tenant_id="tenant-a")).total == 0
        assert (await harness.storage.get_conversation_history_stats(tenant_id="tenant-b")).total == 0


async def test_conversation_retention_rejects_stale_evidence_without_mutation() -> None:
    cutoff = datetime.now(timezone.utc) + timedelta(seconds=1)
    evidence = conversation_retention_evidence_hash(tenant_id="tenant-a", cutoff=cutoff, record_ids=[RECORD_ID])
    async with BrainHarness() as harness:
        async with harness.client(role="memory") as owner:
            assert (await append_record(owner)).record_id == RECORD_ID
            retained = await append_record(owner, record_id=OTHER_RECORD_ID, idempotency_key="test:retained")
            assert retained.record_id == OTHER_RECORD_ID
        async with harness.client(permissions=_WRITE, user_id=None) as retention:
            receipt = await retention.apply_conversation_retention(
                tenant_id="tenant-a", record_ids=[RECORD_ID], cutoff=cutoff, hold_evidence_hash=evidence
            )
            assert receipt.deleted_count == 1
            assert await recent_record_ids(harness) == [OTHER_RECORD_ID]
            with pytest.raises(PlatformServiceError, match="stale or mismatched"):
                await retention.apply_conversation_retention(
                    tenant_id="tenant-a", record_ids=[OTHER_RECORD_ID], cutoff=cutoff, hold_evidence_hash=evidence
                )
        assert await recent_record_ids(harness) == [OTHER_RECORD_ID]
