"""Canonical Brain central-server composition over localhost grpc.aio."""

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
from contextunity.brain.service.brain_service import BrainService
from contextunity.brain.service.composition import (
    BrainServerComposition,
    VerifiedSqliteReadiness,
    create_brain_server_composition,
)
from contextunity.brain.service.interceptors import BrainPermissionInterceptor
from contextunity.brain.storage.sqlite import SqliteBrainStore
from contextunity.core import ContextToken, ContextUnit, brain_pb2_grpc, contextunit_pb2
from contextunity.core.config import SharedSecurityConfig
from contextunity.core.config.models import RedisConfig
from contextunity.core.permissions import Permissions
from contextunity.core.sdk.types import GrpcMetadata
from contextunity.core.signing import HmacBackend
from contextunity.core.tokens import ProjectBound, TokenBuilder

pytestmark = [pytest.mark.integration, pytest.mark.inproc]

_PLATFORM_SECRET = "brain-central-server-inproc-secret"


@pytest.fixture
def brain_config() -> Generator[BrainConfig, None, None]:
    config = BrainConfig(
        debug=True,
        local_mode=True,
        redis=RedisConfig(enabled=False),
        shield_url="",
        security=SharedSecurityConfig(platform_secret=_PLATFORM_SECRET),
        postgres=PostgresConfig(vector_dim=8),
        embeddings=EmbeddingProviderConfig(
            provider="deterministic", dimension=8, space_id="brain-central-server-inproc-v1"
        ),
    )
    set_core_config(config)
    try:
        yield config
    finally:
        reset_core_config()


def _metadata(*permissions: str) -> GrpcMetadata:
    token: ContextToken = TokenBuilder().mint_root(
        user_ctx={},
        permissions=permissions,
        ttl_s=60,
        project_binding=ProjectBound("platform"),
        allowed_tenants=("tenant-a",),
        agent_id="brain-central-server-inproc",
    )
    return HmacBackend("platform", project_secret=_PLATFORM_SECRET).create_grpc_metadata(token)


def _alternate_config() -> BrainConfig:
    return BrainConfig(
        debug=True,
        local_mode=True,
        redis=RedisConfig(enabled=False),
        shield_url="",
        security=SharedSecurityConfig(platform_secret=_PLATFORM_SECRET),
        postgres=PostgresConfig(vector_dim=8),
        embeddings=EmbeddingProviderConfig(
            provider="deterministic", dimension=8, space_id="brain-central-server-alternate-v1"
        ),
    )


@asynccontextmanager
async def _running(composition: BrainServerComposition) -> AsyncGenerator[str, None]:
    await composition.readiness.ensure_ready()
    port = composition.server.add_insecure_port("127.0.0.1:0")
    await composition.server.start()
    try:
        yield f"127.0.0.1:{port}"
    finally:
        await composition.server.stop(0)


@pytest.mark.asyncio
async def test_sqlite_central_composition_registers_real_brain_rpc_and_auth(
    tmp_path: Path, brain_config: BrainConfig
) -> None:
    storage = SqliteBrainStore(db_path=str(tmp_path / "brain.sqlite3"), vector_dim=8)
    composition = create_brain_server_composition(config=brain_config, storage=storage)

    assert composition.config is brain_config
    assert composition.storage is storage
    assert isinstance(composition.service, BrainService)
    assert isinstance(composition.interceptor, BrainPermissionInterceptor)
    assert isinstance(composition.readiness, VerifiedSqliteReadiness)

    async with _running(composition) as address:
        channel = grpc.aio.insecure_channel(address)
        stub = brain_pb2_grpc.BrainServiceStub(channel)
        request = ContextUnit(
            payload={
                "tenant_id": "tenant-a",
                "cell_kind": "fact",
                "content": "central composition persists this cell",
                "visibility": "tenant",
            }
        ).to_protobuf(contextunit_pb2)
        try:
            accepted = await stub.UpsertCell(request, metadata=_metadata(Permissions.BRAIN_WRITE))
            with pytest.raises(grpc.aio.AioRpcError) as denied:
                await stub.UpsertCell(request, metadata=_metadata(Permissions.BRAIN_READ))
        finally:
            await channel.close()

    accepted_payload = ContextUnit.from_protobuf(accepted).payload
    assert accepted_payload["tenant_id"] == "tenant-a"
    assert isinstance(accepted_payload["id"], str)
    assert denied.value.code() is grpc.StatusCode.PERMISSION_DENIED
    stored = await storage.query_cells(tenant_id="tenant-a")
    assert [row["content"] for row in stored] == ["central composition persists this cell"]


@pytest.mark.asyncio
async def test_central_composition_rejects_mixed_runtime_components_before_server_start(
    tmp_path: Path, brain_config: BrainConfig
) -> None:
    """A supplied composition cannot join components resolved under different configs."""
    primary = create_brain_server_composition(
        config=brain_config,
        storage=SqliteBrainStore(db_path=str(tmp_path / "primary.sqlite3"), vector_dim=8),
    )
    alternate_config = _alternate_config()
    set_core_config(alternate_config)
    try:
        alternate_service = BrainService(storage=primary.storage)
        alternate = create_brain_server_composition(
            config=alternate_config,
            storage=SqliteBrainStore(db_path=str(tmp_path / "alternate.sqlite3"), vector_dim=8),
        )
    finally:
        set_core_config(brain_config)

    with pytest.raises(TypeError, match="factory"):
        BrainServerComposition(
            config=brain_config,
            storage=primary.storage,
            service=alternate_service,
            readiness=primary.readiness,
            interceptor=alternate.interceptor,
            server=alternate.server,
        )
