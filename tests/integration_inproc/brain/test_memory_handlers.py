"""Conversation History contracts through the authenticated Brain RPC seam."""

from __future__ import annotations

from collections.abc import AsyncGenerator, Generator
from contextlib import asynccontextmanager
from datetime import datetime, timedelta, timezone
from pathlib import Path
from uuid import UUID

import grpc
import pytest
from contextunity.brain.core.config import (
    BrainConfig,
    EmbeddingProviderConfig,
    PostgresConfig,
    reset_core_config,
    set_core_config,
)
from contextunity.brain.service.brain_service import BrainService
from contextunity.brain.service.interceptors import BrainPermissionInterceptor
from contextunity.brain.storage.sqlite import SqliteBrainStore
from contextunity.core import ContextToken, brain_pb2_grpc
from contextunity.core.config import SharedSecurityConfig
from contextunity.core.config.models import RedisConfig
from contextunity.core.exceptions import PlatformServiceError
from contextunity.core.permissions import Permissions
from contextunity.core.sdk.clients.brain import BrainClient
from contextunity.core.sdk.conversation import (
    ConversationAppendReceipt,
    conversation_content_hash,
    conversation_retention_evidence_hash,
)
from contextunity.core.signing import HmacBackend
from contextunity.core.tokens import ProjectBound, TokenBuilder

pytestmark = [pytest.mark.integration, pytest.mark.inproc]

RECORD_ID = UUID("11111111-1111-4111-8111-111111111111")

PLATFORM_SECRET = "handler-context-test-secret"


class DeterministicEmbedder:
    def embed(self, text: str) -> list[float]:
        del text
        return [0.0] * 8

    async def embed_async(self, text: str) -> list[float]:
        return self.embed(text)

    async def embed_query_async(self, text: str) -> list[float]:
        return self.embed(text)

    async def embed_document_async(self, text: str) -> list[float]:
        return self.embed(text)


@pytest.fixture
def brain_handler_config() -> Generator[BrainConfig, None, None]:
    config = BrainConfig(
        debug=True,
        local_mode=True,
        redis=RedisConfig(enabled=False),
        shield_url="",
        security=SharedSecurityConfig(platform_secret=PLATFORM_SECRET),
        postgres=PostgresConfig(vector_dim=8),
        embeddings=EmbeddingProviderConfig(provider="deterministic", dimension=8, space_id="handler-context-v1"),
    )
    set_core_config(config)
    try:
        yield config
    finally:
        reset_core_config()


def make_service(store: SqliteBrainStore) -> BrainService:
    return BrainService(storage=store, embedder=DeterministicEmbedder())


@asynccontextmanager
async def serve_brain(service: BrainService, config: BrainConfig) -> AsyncGenerator[str, None]:
    server = grpc.aio.server(interceptors=[BrainPermissionInterceptor(shield_url="", config=config)])
    brain_pb2_grpc.add_BrainServiceServicer_to_server(service, server)
    port = server.add_insecure_port("127.0.0.1:0")
    await server.start()
    try:
        yield f"127.0.0.1:{port}"
    finally:
        await server.stop(0)


def make_client(host: str, *permissions: str, user_id: str | None = None) -> BrainClient:
    token: ContextToken = TokenBuilder().mint_root(
        user_ctx={},
        permissions=permissions,
        ttl_s=60,
        project_binding=ProjectBound("platform"),
        allowed_tenants=("tenant-a",),
        user_id=user_id,
        agent_id="handler-context-inproc",
    )
    return BrainClient(
        host=host,
        token=token,
        tenant_id="tenant-a",
        auth_backend=HmacBackend("platform", project_secret=PLATFORM_SECRET),
    )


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


@pytest.mark.asyncio
async def test_conversation_client_appends_and_streams_owned_record(
    tmp_path: Path, brain_handler_config: BrainConfig
) -> None:
    store = SqliteBrainStore(db_path=str(tmp_path / "conversation.sqlite3"), vector_dim=8)
    async with serve_brain(make_service(store), brain_handler_config) as host:
        async with make_client(host, Permissions.MEMORY_WRITE, Permissions.MEMORY_READ, user_id="user-a") as client:
            receipt = await append_record(client)
            records = await client.query_conversation_history(
                tenant_id="tenant-a", projection="recent", user_id="user-a", limit=1
            )

    assert receipt.outcome == "created"
    assert [record.record_id for record in records] == [RECORD_ID]
    assert records[0].content_hash == conversation_content_hash("hello")


@pytest.mark.asyncio
async def test_session_projection_requires_matching_user_and_filters_records(
    tmp_path: Path, brain_handler_config: BrainConfig
) -> None:
    store = SqliteBrainStore(db_path=str(tmp_path / "session-owner.sqlite3"), vector_dim=8)
    user_b_record = UUID("22222222-2222-4222-8222-222222222222")
    async with serve_brain(make_service(store), brain_handler_config) as host:
        async with make_client(host, Permissions.MEMORY_WRITE, user_id="user-a") as user_a:
            await append_record(user_a)
        async with make_client(host, Permissions.MEMORY_WRITE, user_id="user-b") as user_b:
            await append_record(
                user_b,
                record_id=user_b_record,
                idempotency_key="test:user-b",
                user_id="user-b",
            )
        async with make_client(host, Permissions.MEMORY_READ, user_id="user-a") as user_a:
            with pytest.raises(
                PlatformServiceError, match=r"\[SECURITY_ERROR\] Security request denied"
            ) as tenant_wide_error:
                await user_a.query_conversation_history(
                    tenant_id="tenant-a", projection="session", session_id="session-a"
                )
            assert "PERMISSION_DENIED" in str(tenant_wide_error.value)
            assert tenant_wide_error.value.details["upstream_error_code"] == "SECURITY_ERROR"
            with pytest.raises(
                PlatformServiceError, match=r"\[SECURITY_ERROR\] Security request denied"
            ) as cross_user_error:
                await user_a.query_conversation_history(
                    tenant_id="tenant-a",
                    projection="session",
                    session_id="session-a",
                    user_id="user-b",
                )
            assert "PERMISSION_DENIED" in str(cross_user_error.value)
            assert cross_user_error.value.details["upstream_error_code"] == "SECURITY_ERROR"
            owned_records = await user_a.query_conversation_history(
                tenant_id="tenant-a",
                projection="session",
                session_id="session-a",
                user_id="user-a",
            )
        async with make_client(host, Permissions.ADMIN_READ) as admin:
            admin_records = await admin.query_conversation_history(
                tenant_id="tenant-a", projection="session", session_id="session-a"
            )

    assert [record.record_id for record in owned_records] == [RECORD_ID]
    assert {record.record_id for record in admin_records} == {RECORD_ID, user_b_record}


@pytest.mark.asyncio
@pytest.mark.parametrize(("tenant_id", "user_id"), (("tenant-b", "user-a"), ("tenant-a", "user-b")))
async def test_conversation_client_rejects_tenant_and_user_spoof_without_mutation(
    tmp_path: Path, brain_handler_config: BrainConfig, tenant_id: str, user_id: str
) -> None:
    store = SqliteBrainStore(db_path=str(tmp_path / "denied.sqlite3"), vector_dim=8)
    async with serve_brain(make_service(store), brain_handler_config) as host:
        async with make_client(host, Permissions.MEMORY_WRITE) as client:
            with pytest.raises(PlatformServiceError, match="PERMISSION_DENIED"):
                await append_record(client, tenant_id=tenant_id, user_id=user_id)

    assert (await store.get_conversation_history_stats(tenant_id="tenant-a")).total == 0
    assert (await store.get_conversation_history_stats(tenant_id="tenant-b")).total == 0


@pytest.mark.asyncio
async def test_conversation_retention_rejects_stale_evidence_without_mutation(
    tmp_path: Path, brain_handler_config: BrainConfig
) -> None:
    store = SqliteBrainStore(db_path=str(tmp_path / "retention.sqlite3"), vector_dim=8)
    retained_record_id = UUID("22222222-2222-4222-8222-222222222222")
    cutoff = datetime.now(timezone.utc) + timedelta(seconds=1)
    expected_evidence = conversation_retention_evidence_hash(
        tenant_id="tenant-a", cutoff=cutoff, record_ids=[RECORD_ID]
    )
    async with serve_brain(make_service(store), brain_handler_config) as host:
        async with make_client(
            host, Permissions.MEMORY_WRITE, Permissions.MEMORY_READ, user_id="user-a"
        ) as append_client:
            assert (await append_record(append_client)).record_id == RECORD_ID
            assert (
                await append_record(append_client, record_id=retained_record_id, idempotency_key="test:retained")
            ).record_id == retained_record_id
        async with make_client(host, Permissions.MEMORY_WRITE) as retention_client:
            receipt = await retention_client.apply_conversation_retention(
                tenant_id="tenant-a",
                record_ids=[RECORD_ID],
                cutoff=cutoff,
                hold_evidence_hash=expected_evidence,
            )
        async with make_client(host, Permissions.MEMORY_READ, user_id="user-a") as query_client:
            records_after_retention = await query_client.query_conversation_history(
                tenant_id="tenant-a", projection="recent", user_id="user-a", limit=10
            )
        async with make_client(host, Permissions.MEMORY_WRITE) as retention_client:
            with pytest.raises(PlatformServiceError, match="stale or mismatched"):
                await retention_client.apply_conversation_retention(
                    tenant_id="tenant-a",
                    record_ids=[retained_record_id],
                    cutoff=cutoff,
                    hold_evidence_hash=expected_evidence,
                )
        async with make_client(host, Permissions.MEMORY_READ, user_id="user-a") as query_client:
            records_after_stale_request = await query_client.query_conversation_history(
                tenant_id="tenant-a", projection="recent", user_id="user-a", limit=10
            )

    assert receipt.deleted_count == 1
    assert [record.record_id for record in records_after_retention] == [retained_record_id]
    assert [record.record_id for record in records_after_stale_request] == [retained_record_id]
