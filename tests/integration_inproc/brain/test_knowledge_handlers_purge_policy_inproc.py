"""Real grpc.aio purge-policy contracts for canonical knowledge handlers."""

from __future__ import annotations

from contextlib import asynccontextmanager
from pathlib import Path
from typing import AsyncGenerator, Generator
from uuid import UUID, uuid4

import grpc
import pytest
from contextunity.brain.core.config import (
    BrainConfig,
    EmbeddingProviderConfig,
    PostgresConfig,
    SourceLifecycleConfig,
    reset_core_config,
    set_core_config,
)
from contextunity.brain.core.exceptions import BrainGraphError
from contextunity.brain.service.brain_service import BrainService
from contextunity.brain.service.interceptors import BrainPermissionInterceptor
from contextunity.brain.storage.sqlite import SqliteBrainStore
from contextunity.core import ContextToken, brain_pb2_grpc
from contextunity.core.cell_source import (
    CellSourceCommand,
    CellSourceRecord,
    CellSourceRef,
    CellSourceSubject,
    DeleteCellSourceCommand,
    NormalizationProfile,
)
from contextunity.core.config import SharedSecurityConfig
from contextunity.core.config.models import RedisConfig
from contextunity.core.exceptions import PlatformServiceError
from contextunity.core.permissions import Permissions
from contextunity.core.sdk.clients.brain import BrainClient
from contextunity.core.signing import HmacBackend
from contextunity.core.tokens import ProjectBound, TokenBuilder

from services.brain.tests.integration.knowledge_handlers_lifecycle_support import (
    SourceLifecycleReadback,
    read_source_lifecycle,
)

pytestmark = [pytest.mark.integration, pytest.mark.inproc]

_PLATFORM_SECRET = "purge-policy-inproc-platform-secret"
_TENANT_ID = "tenant-a"


class _Embedder:
    def embed(self, text: str) -> list[float]:
        del text
        return [0.0] * 8

    async def embed_async(self, text: str) -> list[float]:
        return self.embed(text)

    async def embed_query_async(self, text: str) -> list[float]:
        return self.embed(text)

    async def embed_document_async(self, text: str) -> list[float]:
        return self.embed(text)


def _config(*, purge_enabled: bool) -> BrainConfig:
    return BrainConfig(
        debug=True,
        local_mode=True,
        redis=RedisConfig(enabled=False),
        shield_url="",
        security=SharedSecurityConfig(platform_secret=_PLATFORM_SECRET),
        postgres=PostgresConfig(vector_dim=8),
        embeddings=EmbeddingProviderConfig(provider="deterministic", dimension=8, space_id="purge-policy-inproc-v1"),
        source_lifecycle=SourceLifecycleConfig(purge_enabled=purge_enabled),
    )


@pytest.fixture
def enabled_config() -> Generator[BrainConfig, None, None]:
    config = _config(purge_enabled=True)
    set_core_config(config)
    try:
        yield config
    finally:
        reset_core_config()


@pytest.fixture
def disabled_config() -> Generator[BrainConfig, None, None]:
    config = _config(purge_enabled=False)
    set_core_config(config)
    try:
        yield config
    finally:
        reset_core_config()


@asynccontextmanager
async def _server(service: BrainService, config: BrainConfig) -> AsyncGenerator[str, None]:
    server = grpc.aio.server(interceptors=[BrainPermissionInterceptor(shield_url="", config=config)])
    brain_pb2_grpc.add_BrainServiceServicer_to_server(service, server)
    port = server.add_insecure_port("127.0.0.1:0")
    await server.start()
    try:
        yield f"127.0.0.1:{port}"
    finally:
        await server.stop(0)


def _token(*permissions: str, tenant_id: str = _TENANT_ID, user_id: str | None = None) -> ContextToken:
    return TokenBuilder().mint_root(
        user_ctx={},
        permissions=permissions,
        ttl_s=60,
        project_binding=ProjectBound("platform"),
        allowed_tenants=(tenant_id,),
        user_id=user_id,
        agent_id="purge-policy-inproc",
    )


def _client(host: str, *permissions: str, tenant_id: str = _TENANT_ID, user_id: str | None = None) -> BrainClient:
    return BrainClient(
        host=host,
        token=_token(*permissions, tenant_id=tenant_id, user_id=user_id),
        tenant_id=tenant_id,
        auth_backend=HmacBackend("platform", project_secret=_PLATFORM_SECRET),
    )


def _source_command(*, user_id: str | None = None) -> CellSourceCommand:
    return CellSourceCommand(
        operation_id=uuid4(),
        subject=CellSourceSubject(tenant_id=_TENANT_ID, user_id=user_id),
        expected_revision_id=None,
        source=CellSourceRef(
            source_key=f"purge-policy-{uuid4().hex}",
            source_uri="source://purge-policy",
            kind="knowledge",
        ),
        scope_path="purge.policy",
        visibility="tenant",
        normalization_profile=NormalizationProfile(profile_id="knowledge", profile_version="1.0.0"),
        records=(
            CellSourceRecord(
                record_key="root",
                search_text="purge-policy source record",
                title="purge-policy.md",
                payload={"filename": "purge-policy.md"},
            ),
        ),
    )


def _purge_command(command: CellSourceCommand, revision_id: UUID) -> DeleteCellSourceCommand:
    return DeleteCellSourceCommand(
        operation_id=uuid4(),
        subject=command.subject,
        source=command.source,
        scope_path=command.scope_path,
        expected_revision_id=revision_id,
        purge=True,
    )


async def _create_source(client: BrainClient, command: CellSourceCommand) -> tuple[str, UUID]:
    created = await client.ingest_document(command=command)
    return str(created.source_id), created.revision_id


def _readback(store: SqliteBrainStore, source_id: str, revision_id: UUID) -> SourceLifecycleReadback:
    return read_source_lifecycle(store, source_id=source_id, revision_id=str(revision_id))


@pytest.mark.asyncio
async def test_disabled_policy_rejects_purge_without_mutation(tmp_path: Path, disabled_config: BrainConfig) -> None:
    store = SqliteBrainStore(db_path=str(tmp_path / "disabled.sqlite3"), vector_dim=8)
    command = _source_command()
    async with _server(BrainService(storage=store, embedder=_Embedder()), disabled_config) as host:
        async with _client(host, Permissions.BRAIN_WRITE, Permissions.BRAIN_PURGE) as client:
            source_id, revision_id = await _create_source(client, command)
            before = _readback(store, source_id, revision_id)
            with pytest.raises(PlatformServiceError, match="purge is disabled"):
                await client.delete_document(command=_purge_command(command, revision_id))
    assert _readback(store, source_id, revision_id) == before
    assert len(await store.query_cells(tenant_id=_TENANT_ID)) == 1


@pytest.mark.asyncio
async def test_write_only_permission_rejects_purge_without_mutation(
    tmp_path: Path, enabled_config: BrainConfig
) -> None:
    store = SqliteBrainStore(db_path=str(tmp_path / "permission.sqlite3"), vector_dim=8)
    command = _source_command()
    async with _server(BrainService(storage=store, embedder=_Embedder()), enabled_config) as host:
        async with _client(host, Permissions.BRAIN_WRITE) as client:
            source_id, revision_id = await _create_source(client, command)
            before = _readback(store, source_id, revision_id)
            with pytest.raises(PlatformServiceError, match="PERMISSION_DENIED"):
                await client.delete_document(command=_purge_command(command, revision_id))
    assert _readback(store, source_id, revision_id) == before
    assert len(await store.query_cells(tenant_id=_TENANT_ID)) == 1


@pytest.mark.asyncio
async def test_foreign_tenant_rejects_purge_without_mutation(tmp_path: Path, enabled_config: BrainConfig) -> None:
    store = SqliteBrainStore(db_path=str(tmp_path / "tenant.sqlite3"), vector_dim=8)
    command = _source_command()
    async with _server(BrainService(storage=store, embedder=_Embedder()), enabled_config) as host:
        async with _client(host, Permissions.BRAIN_WRITE) as owner:
            source_id, revision_id = await _create_source(owner, command)
        async with _client(host, Permissions.BRAIN_WRITE, Permissions.BRAIN_PURGE, tenant_id="tenant-b") as foreign:
            before = _readback(store, source_id, revision_id)
            with pytest.raises(PlatformServiceError, match="PERMISSION_DENIED"):
                await foreign.delete_document(command=_purge_command(command, revision_id))
    assert _readback(store, source_id, revision_id) == before
    assert len(await store.query_cells(tenant_id=_TENANT_ID)) == 1


@pytest.mark.asyncio
async def test_non_owner_producer_rejects_purge_without_mutation(tmp_path: Path, enabled_config: BrainConfig) -> None:
    store = SqliteBrainStore(db_path=str(tmp_path / "producer.sqlite3"), vector_dim=8)
    command = _source_command(user_id="owner-a")
    async with _server(BrainService(storage=store, embedder=_Embedder()), enabled_config) as host:
        async with _client(host, Permissions.BRAIN_WRITE, user_id="owner-a") as owner:
            source_id, revision_id = await _create_source(owner, command)
        async with _client(host, Permissions.BRAIN_WRITE, Permissions.BRAIN_PURGE, user_id="owner-b") as non_owner:
            before = _readback(store, source_id, revision_id)
            with pytest.raises(PlatformServiceError, match="PERMISSION_DENIED"):
                await non_owner.delete_document(command=_purge_command(command, revision_id))
    assert _readback(store, source_id, revision_id) == before
    assert len(await store.query_cells(tenant_id=_TENANT_ID, user_id="owner-a")) == 1


@pytest.mark.asyncio
async def test_enabled_policy_physically_removes_source_and_stale_retry_cannot_mutate(
    tmp_path: Path, enabled_config: BrainConfig
) -> None:
    store = SqliteBrainStore(db_path=str(tmp_path / "purge.sqlite3"), vector_dim=8)
    command = _source_command()
    async with _server(BrainService(storage=store, embedder=_Embedder()), enabled_config) as host:
        async with _client(host, Permissions.BRAIN_WRITE, Permissions.BRAIN_PURGE) as client:
            source_id, revision_id = await _create_source(client, command)
            purged = await client.delete_document(command=_purge_command(command, revision_id))
            after_purge = _readback(store, source_id, revision_id)
            with pytest.raises(PlatformServiceError, match="BRAIN_STALE_SOURCE_REVISION"):
                await client.delete_document(command=_purge_command(command, revision_id))
    assert purged.outcome == "purged"
    assert purged.source_id == UUID(source_id)
    assert purged.revision_id == revision_id
    assert after_purge == SourceLifecycleReadback(0, None, None, 0, 0, 0)
    assert _readback(store, source_id, revision_id) == after_purge
    with pytest.raises(BrainGraphError, match="Source snapshot was not found"):
        await store.read_immutable_source_revision(
            tenant_id=_TENANT_ID, source_id=UUID(source_id), source_revision_id=revision_id
        )
    assert await store.query_cells(tenant_id=_TENANT_ID) == []
