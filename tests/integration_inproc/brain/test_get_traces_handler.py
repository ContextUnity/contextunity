"""GetTraces contracts through the authenticated Brain RPC seam."""

from __future__ import annotations

from collections.abc import AsyncGenerator, Generator
from contextlib import asynccontextmanager
from pathlib import Path
from typing import TYPE_CHECKING

import grpc
import pytest
from contextunity.brain.core.config import (
    BrainConfig,
    EmbeddingProviderConfig,
    PostgresConfig,
    reset_core_config,
    set_core_config,
)
from contextunity.brain.payloads.trace_queries import GET_TRACES_MAX_LIMIT
from contextunity.brain.service.brain_service import BrainService
from contextunity.brain.service.interceptors import BrainPermissionInterceptor
from contextunity.brain.storage.sqlite import SqliteBrainStore
from contextunity.core import ContextToken, ContextUnit, brain_pb2_grpc, contextunit_pb2
from contextunity.core.config import SharedSecurityConfig
from contextunity.core.config.models import RedisConfig
from contextunity.core.exceptions import PlatformServiceError
from contextunity.core.narrowing import as_json_dict
from contextunity.core.permissions import Permissions
from contextunity.core.sdk.clients.brain import BrainClient
from contextunity.core.sdk.types import GrpcMetadata
from contextunity.core.signing import HmacBackend
from contextunity.core.tokens import ProjectBound, TokenBuilder

if TYPE_CHECKING:
    from integration_inproc.trace_terminal_harness import terminal_trace
else:
    from ..trace_terminal_harness import terminal_trace

pytestmark = [pytest.mark.integration, pytest.mark.inproc]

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


def make_metadata(*permissions: str, user_id: str | None = None) -> GrpcMetadata:
    token: ContextToken = TokenBuilder().mint_root(
        user_ctx={},
        permissions=permissions,
        ttl_s=60,
        project_binding=ProjectBound("platform"),
        allowed_tenants=("tenant-a",),
        user_id=user_id,
        agent_id="handler-context-inproc",
    )
    return HmacBackend("platform", project_secret=PLATFORM_SECRET).create_grpc_metadata(token)


@pytest.mark.asyncio
async def test_trace_client_returns_only_requested_current_page(
    tmp_path: Path, brain_handler_config: BrainConfig
) -> None:
    store = SqliteBrainStore(db_path=str(tmp_path / "traces.sqlite3"), vector_dim=8)
    async with serve_brain(make_service(store), brain_handler_config) as host:
        async with make_client(host, Permissions.TRACE_WRITE, Permissions.TRACE_READ, user_id="user-a") as client:
            for agent_id in ("agent-1", "agent-2"):
                trace = terminal_trace(
                    tenant_id="tenant-a",
                    user_id="user-a",
                    status="succeeded",
                    agent_id=agent_id,
                    project_id="platform",
                )
                await client.finalize_execution_trace(terminal_trace=trace)
            page = await client.get_traces(tenant_id="tenant-a", user_id="user-a", limit=1)
    assert len(page) == 1
    assert page[0].get("user_id") == "user-a"


@pytest.mark.asyncio
async def test_trace_client_rejects_user_spoof_without_disclosure(
    tmp_path: Path, brain_handler_config: BrainConfig
) -> None:
    store = SqliteBrainStore(db_path=str(tmp_path / "denied.sqlite3"), vector_dim=8)
    await store.finalize_execution_trace(
        terminal_trace=as_json_dict(terminal_trace(tenant_id="tenant-a", user_id="user-a", status="succeeded"))
    )
    async with serve_brain(make_service(store), brain_handler_config) as host:
        async with make_client(host, Permissions.TRACE_READ, user_id="user-b") as client:
            with pytest.raises(PlatformServiceError, match="PERMISSION_DENIED"):
                await client.get_traces(tenant_id="tenant-a", user_id="user-a", limit=1)


@pytest.mark.asyncio
@pytest.mark.parametrize("limit", (0, -1, GET_TRACES_MAX_LIMIT + 1))
async def test_trace_generated_stub_rejects_malformed_limit_before_streaming(
    tmp_path: Path, brain_handler_config: BrainConfig, limit: int
) -> None:
    store = SqliteBrainStore(db_path=str(tmp_path / "malformed.sqlite3"), vector_dim=8)
    async with serve_brain(make_service(store), brain_handler_config) as host:
        channel = grpc.aio.insecure_channel(host)
        stub = brain_pb2_grpc.BrainServiceStub(channel)
        try:
            with pytest.raises(grpc.aio.AioRpcError) as error:
                async for response in stub.GetTraces(
                    ContextUnit(payload={"tenant_id": "tenant-a", "user_id": "user-a", "limit": limit}).to_protobuf(
                        contextunit_pb2
                    ),
                    metadata=make_metadata(Permissions.TRACE_READ, user_id="user-a"),
                ):
                    raise AssertionError(f"unexpected response: {response}")
        finally:
            await channel.close()
    assert error.value.code() is grpc.StatusCode.INVALID_ARGUMENT
    assert await store.get_traces(tenant_id="tenant-a", user_id="user-a") == []
