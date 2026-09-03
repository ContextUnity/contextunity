"""BrainSynapse public RPC contract through authenticated in-process gRPC."""

from __future__ import annotations

from collections.abc import AsyncGenerator, Generator
from contextlib import asynccontextmanager
from pathlib import Path

import grpc
import pytest
from contextunity.brain.core.config import (
    BrainConfig,
    EmbeddingProviderConfig,
    PostgresConfig,
    reset_core_config,
    set_core_config,
)
from contextunity.brain.core.config.main import SynapsesConfig
from contextunity.brain.service.brain_service import BrainService
from contextunity.brain.service.interceptors import BrainPermissionInterceptor
from contextunity.brain.storage.sqlite import SqliteBrainStore
from contextunity.core import ContextToken, ContextUnit, brain_pb2_grpc, contextunit_pb2
from contextunity.core.config import SharedSecurityConfig
from contextunity.core.config.models import RedisConfig
from contextunity.core.exceptions import PlatformServiceError
from contextunity.core.permissions import Permissions
from contextunity.core.sdk.clients.brain import BrainClient
from contextunity.core.sdk.payload import get_str
from contextunity.core.sdk.types import GrpcMetadata
from contextunity.core.signing import HmacBackend
from contextunity.core.tokens import ProjectBound, TokenBuilder

pytestmark = [pytest.mark.integration, pytest.mark.inproc]

PLATFORM_SECRET = "synapse-handler-context-test-secret"
TENANT = "tenant-a"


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
def synapse_handler_config() -> Generator[BrainConfig, None, None]:
    config = BrainConfig(
        debug=True,
        local_mode=True,
        redis=RedisConfig(enabled=False),
        shield_url="",
        security=SharedSecurityConfig(platform_secret=PLATFORM_SECRET),
        postgres=PostgresConfig(vector_dim=8),
        synapses=SynapsesConfig(enabled=True),
        embeddings=EmbeddingProviderConfig(
            provider="deterministic", dimension=8, space_id="synapse-handler-context-v1"
        ),
    )
    set_core_config(config)
    try:
        yield config
    finally:
        reset_core_config()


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


def make_client(host: str, *permissions: str, tenant_id: str = TENANT) -> BrainClient:
    token: ContextToken = TokenBuilder().mint_root(
        user_ctx={},
        permissions=permissions,
        ttl_s=60,
        project_binding=ProjectBound("platform"),
        allowed_tenants=(tenant_id,),
        agent_id="synapse-handler-inproc",
    )
    return BrainClient(
        host=host,
        token=token,
        tenant_id=tenant_id,
        auth_backend=HmacBackend("platform", project_secret=PLATFORM_SECRET),
    )


def make_metadata(*permissions: str) -> GrpcMetadata:
    token: ContextToken = TokenBuilder().mint_root(
        user_ctx={},
        permissions=permissions,
        ttl_s=60,
        project_binding=ProjectBound("platform"),
        allowed_tenants=(TENANT,),
        agent_id="synapse-handler-inproc",
    )
    return HmacBackend("platform", project_secret=PLATFORM_SECRET).create_grpc_metadata(token)


@pytest.mark.asyncio
async def test_synapse_rpc_preserves_auth_payload_pagination_and_storage(
    tmp_path: Path, synapse_handler_config: BrainConfig
) -> None:
    store = SqliteBrainStore(db_path=str(tmp_path / "synapses.sqlite3"), vector_dim=8)
    service = BrainService(storage=store, embedder=DeterministicEmbedder())

    async with serve_brain(service, synapse_handler_config) as host:
        async with make_client(host, Permissions.MEMORY_WRITE, Permissions.MEMORY_READ) as client:
            first = await client.record_synapse(agent_id="agent-1", action_type="tool_call", q_action=0.8)
            second = await client.record_synapse(agent_id="agent-2", action_type="tool_call", q_action=0.9)
            page = await client.query_synapses(min_q=0.0, limit=1)
            updated = await client.update_synapse_q(
                synapse_id=get_str(first, "id"),
                q_action=0.95,
                review_id="review-1",
                metadata={"reviewed": True},
            )

            with pytest.raises(PlatformServiceError, match="PERMISSION_DENIED"):
                await client.record_synapse(tenant_id="tenant-b", agent_id="spoofed", action_type="tool_call")

        channel = grpc.aio.insecure_channel(host)
        stub = brain_pb2_grpc.BrainServiceStub(channel)
        try:
            with pytest.raises(grpc.aio.AioRpcError) as error:
                await stub.RecordSynapse(
                    ContextUnit(payload={}).to_protobuf(contextunit_pb2),
                    metadata=make_metadata(Permissions.MEMORY_WRITE),
                )
        finally:
            await channel.close()

    assert error.value.code() is grpc.StatusCode.INVALID_ARGUMENT
    assert get_str(page[0], "id") == get_str(second, "id")
    assert get_str(updated, "id") == get_str(first, "id")
    assert updated["q_action"] == 0.95
    rows = await store.query_synapses(tenant_id=TENANT, min_q=0.0)
    assert [row["agent_id"] for row in rows] == ["agent-1", "agent-2"]
    assert rows[0]["metadata"] == {"reviewed": True, "processed_reward_events": ["review-1"]}
    assert await store.query_synapses(tenant_id="tenant-b", min_q=0.0) == []
