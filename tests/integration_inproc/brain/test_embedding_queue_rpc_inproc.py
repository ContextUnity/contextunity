"""Real grpc.aio queue contracts through the generated Brain client."""

from __future__ import annotations

from contextlib import asynccontextmanager
from pathlib import Path
from typing import TYPE_CHECKING, AsyncGenerator, Generator

import grpc
import pytest
from contextunity.brain.core.config import (
    BrainConfig,
    EmbeddingEnrichmentConfig,
    EmbeddingProviderConfig,
    PostgresConfig,
    reset_core_config,
    set_core_config,
)
from contextunity.brain.core.config.main import UdbConfig
from contextunity.brain.service.brain_service import BrainService
from contextunity.brain.service.embeddings import DeterministicEmbedder, Embedder
from contextunity.brain.service.interceptors import BrainPermissionInterceptor
from contextunity.brain.storage.sqlite import SqliteBrainStore
from contextunity.core.udb import DebugCaseQuery

from services.brain.tests.embedding_queue_test_support import EmbeddingEnqueueReceipt, EmbeddingJobLease

_PLATFORM_SECRET = "embedding-queue-inproc-secret"

if TYPE_CHECKING:
    from contextunity.core.sdk.clients.brain import BrainClient

pytestmark = [pytest.mark.integration, pytest.mark.inproc]


@asynccontextmanager
async def _server(service: BrainService, config: BrainConfig) -> AsyncGenerator[str, None]:
    from contextunity.core import brain_pb2_grpc

    server = grpc.aio.server(interceptors=[BrainPermissionInterceptor(shield_url="", config=config)])
    brain_pb2_grpc.add_BrainServiceServicer_to_server(service, server)
    port = server.add_insecure_port("127.0.0.1:0")
    await server.start()
    try:
        yield f"127.0.0.1:{port}"
    finally:
        await server.stop(0)


@pytest.fixture
def embedding_config() -> Generator[BrainConfig, None, None]:
    from contextunity.core.config import SharedSecurityConfig
    from contextunity.core.config.models import RedisConfig

    config = BrainConfig(
        debug=True,
        local_mode=True,
        redis=RedisConfig(enabled=False),
        shield_url="",
        security=SharedSecurityConfig(platform_secret=_PLATFORM_SECRET),
        postgres=PostgresConfig(vector_dim=8),
        embeddings=EmbeddingProviderConfig(provider="deterministic", dimension=8, space_id="embedding-queue-v1"),
        udb=UdbConfig(enabled=True),
        embedding_enrichment=EmbeddingEnrichmentConfig(enabled=True, lease_seconds=5),
    )
    set_core_config(config)
    try:
        yield config
    finally:
        reset_core_config()


@pytest.fixture
def embedding_provider(embedding_config: BrainConfig) -> Embedder:
    return DeterministicEmbedder(embedding_config.embeddings)


def _client(host: str, *permissions: str, tenant_id: str = "tenant-a") -> BrainClient:
    from contextunity.core.sdk.clients.brain import BrainClient
    from contextunity.core.signing import HmacBackend
    from contextunity.core.tokens import ProjectBound, TokenBuilder

    token = TokenBuilder().mint_root(
        user_ctx={},
        permissions=permissions,
        ttl_s=60,
        project_binding=ProjectBound("platform"),
        allowed_tenants=(tenant_id,),
        agent_id="embedding-queue-inproc",
    )
    return BrainClient(
        host=host,
        token=token,
        tenant_id=tenant_id,
        auth_backend=HmacBackend("platform", project_secret=_PLATFORM_SECRET),
    )


@pytest.mark.asyncio
async def test_embedding_queue_rpc_composes_hmac_interceptor_and_sdk(
    tmp_path: Path,
    embedding_config: BrainConfig,
    embedding_provider: Embedder,
) -> None:
    """The public RPC lifecycle is tenant-scoped and provider-safe."""
    store = SqliteBrainStore(db_path=str(tmp_path / "embedding.sqlite3"), vector_dim=8)
    cell = await store.upsert_cell(
        tenant_id="tenant-a", cell_kind="document", content="queue over grpc", source_type="manual"
    )
    service = BrainService(storage=store, embedder=embedding_provider)
    async with _server(service, embedding_config) as host:
        from contextunity.core.permissions import Permissions

        async with _client(host, Permissions.BRAIN_WRITE) as writer:
            accepted = EmbeddingEnqueueReceipt.from_json(
                await writer.enqueue_cell_embedding(
                    tenant_id="tenant-a",
                    cell_id=str(cell["id"]),
                    content_hash=str(cell["content_hash"]),
                )
            )
        async with _client(host, Permissions.BRAIN_EMBED) as embedder:
            [claimed_json] = await embedder.claim_cell_embedding_jobs(tenant_id="tenant-a", limit=1)
            claimed = EmbeddingJobLease.from_json(claimed_json)
            completed = await embedder.embed_claimed_cell(
                tenant_id="tenant-a",
                job_id=claimed.job_id,
                lease_id=claimed.lease_id,
            )
        async with _client(host, Permissions.BRAIN_READ) as reader:
            capability = await reader.get_embedding_capability(tenant_id="tenant-a")
            status = await reader.get_cell_embedding_status(
                tenant_id="tenant-a",
                cell_id=str(cell["id"]),
                content_hash=str(cell["content_hash"]),
            )

    assert accepted.status == "pending"
    assert completed["status"] in {"ready", "skipped"}
    assert status["status"] == completed["status"]
    assert capability == {
        "status": "ready",
        "enabled": True,
        "vector_backend_available": store.vector_backend_available(),
        "runtime_available": True,
        "profile": "embedding-queue-v1",
        "dimension": 8,
        "provider": "deterministic",
    }
    assert _PLATFORM_SECRET not in str(capability)


@pytest.mark.asyncio
async def test_embedding_enqueue_denial_does_not_mutate_sqlite(
    tmp_path: Path,
    embedding_config: BrainConfig,
    embedding_provider: Embedder,
) -> None:
    """The HMAC interceptor denies enqueue before the storage mutation."""
    store = SqliteBrainStore(db_path=str(tmp_path / "denied.sqlite3"), vector_dim=8)
    cell = await store.upsert_cell(
        tenant_id="tenant-a", cell_kind="document", content="must remain idle", source_type="manual"
    )
    service = BrainService(storage=store, embedder=embedding_provider)
    async with _server(service, embedding_config) as host:
        from contextunity.core.exceptions import PlatformServiceError

        async with _client(host) as denied:
            with pytest.raises(PlatformServiceError):
                await denied.enqueue_cell_embedding(
                    tenant_id="tenant-a",
                    cell_id=str(cell["id"]),
                    content_hash=str(cell["content_hash"]),
                )

    assert await store.claim_embedding_jobs(tenant_id="tenant-a", limit=1, lease_seconds=5) == []


class _MismatchedEmbedder:
    def embed(self, text: str) -> list[float]:
        return [0.0] * 7

    async def embed_async(self, text: str) -> list[float]:
        return self.embed(text)

    async def embed_query_async(self, text: str) -> list[float]:
        return self.embed(text)

    async def embed_document_async(self, text: str) -> list[float]:
        return self.embed(text)


class _FailingEmbedder:
    secret = "provider-secret-must-not-leak"

    def embed(self, text: str) -> list[float]:
        raise RuntimeError(self.secret)

    async def embed_async(self, text: str) -> list[float]:
        return self.embed(text)

    async def embed_query_async(self, text: str) -> list[float]:
        return self.embed(text)

    async def embed_document_async(self, text: str) -> list[float]:
        return self.embed(text)


class _CountingEmbedder:
    def __init__(self, delegate: Embedder) -> None:
        self.delegate = delegate
        self.calls = 0

    def embed(self, text: str) -> list[float]:
        self.calls += 1
        return self.delegate.embed(text)

    async def embed_async(self, text: str) -> list[float]:
        return self.embed(text)

    async def embed_query_async(self, text: str) -> list[float]:
        return self.embed(text)

    async def embed_document_async(self, text: str) -> list[float]:
        return self.embed(text)


class _ReadyCapabilityStore(SqliteBrainStore):
    def vector_backend_available(self) -> bool:
        return True


@pytest.fixture
def ready_capability_store(tmp_path: Path) -> _ReadyCapabilityStore:
    return _ReadyCapabilityStore(db_path=str(tmp_path / "capability.sqlite3"), vector_dim=8)


@pytest.mark.asyncio
async def test_embedding_enqueue_preserves_document_visibility_and_denies_cross_tenant_without_mutation(
    tmp_path: Path,
    embedding_config: BrainConfig,
    embedding_provider: Embedder,
) -> None:
    """Signed RPC accepts the tenant document policy and denies a foreign enqueue."""
    store = SqliteBrainStore(db_path=str(tmp_path / "visibility.sqlite3"), vector_dim=8)
    tenant_a = await store.upsert_cell(
        tenant_id="tenant-a",
        cell_kind="document",
        content="private documentation",
        source_type="documentation",
        visibility="tenant",
    )
    tenant_b = await store.upsert_cell(
        tenant_id="tenant-b",
        cell_kind="document",
        content="other tenant documentation",
        source_type="documentation",
        visibility="tenant",
    )
    service = BrainService(storage=store, embedder=embedding_provider)
    async with _server(service, embedding_config) as host:
        from contextunity.core.exceptions import PlatformServiceError
        from contextunity.core.permissions import Permissions

        async with _client(host, Permissions.BRAIN_WRITE) as writer:
            accepted = EmbeddingEnqueueReceipt.from_json(
                await writer.enqueue_cell_embedding(
                    tenant_id="tenant-a",
                    cell_id=str(tenant_a["id"]),
                    content_hash=str(tenant_a["content_hash"]),
                )
            )
            with pytest.raises(PlatformServiceError):
                await writer.enqueue_cell_embedding(
                    tenant_id="tenant-b",
                    cell_id=str(tenant_b["id"]),
                    content_hash=str(tenant_b["content_hash"]),
                )

    assert accepted.status == "pending"
    assert await store.claim_embedding_jobs(tenant_id="tenant-b", limit=1, lease_seconds=5) == []


@pytest.mark.asyncio
async def test_embedding_rpc_rejects_dimension_mismatch_without_completion(
    tmp_path: Path,
    embedding_config: BrainConfig,
) -> None:
    """Brain rejects a wrong dimension before Worker records a terminal result."""
    store = SqliteBrainStore(db_path=str(tmp_path / "mismatch.sqlite3"), vector_dim=8)
    cell = await store.upsert_cell(
        tenant_id="tenant-a",
        cell_kind="document",
        content="dimension boundary",
        source_type="manual",
    )
    service = BrainService(storage=store, embedder=_MismatchedEmbedder())
    async with _server(service, embedding_config) as host:
        from contextunity.core.permissions import Permissions

        async with _client(host, Permissions.BRAIN_WRITE) as writer:
            await writer.enqueue_cell_embedding(
                tenant_id="tenant-a",
                cell_id=str(cell["id"]),
                content_hash=str(cell["content_hash"]),
            )
        async with _client(host, Permissions.BRAIN_EMBED) as worker:
            [claimed_json] = await worker.claim_cell_embedding_jobs(tenant_id="tenant-a", limit=1)
            claimed = EmbeddingJobLease.from_json(claimed_json)
            result = await worker.embed_claimed_cell(
                tenant_id="tenant-a",
                job_id=claimed.job_id,
                lease_id=claimed.lease_id,
            )
        async with _client(host, Permissions.BRAIN_READ) as reader:
            status = await reader.get_cell_embedding_status(
                tenant_id="tenant-a",
                cell_id=str(cell["id"]),
                content_hash=str(cell["content_hash"]),
            )

    assert result == {"status": "rejected", "error_code": "dimension_mismatch"}
    assert status["status"] == "processing"


@pytest.mark.asyncio
async def test_embedding_rpc_provider_failure_is_retryable_with_one_redacted_udb_readback(
    tmp_path: Path,
    embedding_config: BrainConfig,
) -> None:
    """A provider outage is retryable and emits one safe public UDB case."""
    store = SqliteBrainStore(db_path=str(tmp_path / "provider-failure.sqlite3"), vector_dim=8)
    cell = await store.upsert_cell(
        tenant_id="tenant-a", cell_kind="document", content="provider outage", source_type="manual"
    )
    service = BrainService(storage=store, embedder=_FailingEmbedder())
    async with _server(service, embedding_config) as host:
        from contextunity.core.permissions import Permissions

        async with _client(host, Permissions.BRAIN_WRITE) as writer:
            await writer.enqueue_cell_embedding(
                tenant_id="tenant-a",
                cell_id=str(cell["id"]),
                content_hash=str(cell["content_hash"]),
            )
        async with _client(host, Permissions.BRAIN_EMBED) as worker:
            [claimed_json] = await worker.claim_cell_embedding_jobs(tenant_id="tenant-a", limit=1)
            claimed = EmbeddingJobLease.from_json(claimed_json)
            result = await worker.embed_claimed_cell(
                tenant_id="tenant-a",
                job_id=claimed.job_id,
                lease_id=claimed.lease_id,
            )
        async with _client(host, Permissions.BRAIN_READ, Permissions.TRACE_READ) as reader:
            cases = await reader.query_debug_cases(DebugCaseQuery(limit=1), tenant_id="tenant-a")

    assert result == {"status": "retryable", "error_code": "provider_failure"}
    assert len(cases) == 1
    assert _FailingEmbedder.secret not in str(cases[0])


@pytest.mark.asyncio
async def test_embedding_capability_ready_does_not_invoke_provider(
    ready_capability_store: _ReadyCapabilityStore,
    embedding_config: BrainConfig,
    embedding_provider: Embedder,
) -> None:
    """A ready capability uses a ready provider/storage fixture without embedding."""
    provider = _CountingEmbedder(embedding_provider)
    ready_service = BrainService(storage=ready_capability_store, embedder=provider)
    from contextunity.core.permissions import Permissions

    async with _server(ready_service, embedding_config) as ready_host:
        async with _client(ready_host, Permissions.BRAIN_READ) as reader:
            ready = await reader.get_embedding_capability(tenant_id="tenant-a")

    assert ready == {
        "status": "ready",
        "enabled": True,
        "vector_backend_available": True,
        "runtime_available": True,
        "profile": "embedding-queue-v1",
        "dimension": 8,
        "provider": "deterministic",
    }
    assert provider.calls == 0


@pytest.mark.asyncio
async def test_embedding_capability_degraded_is_unavailable_without_provider_invocation(
    ready_capability_store: _ReadyCapabilityStore,
    embedding_config: BrainConfig,
    embedding_provider: Embedder,
) -> None:
    """A degraded runtime is unavailable without invoking the ready provider."""
    provider = _CountingEmbedder(embedding_provider)
    degraded_service = BrainService(
        storage=ready_capability_store,
        embedder=provider,
        embedding_runtime_available=False,
    )
    from contextunity.core.permissions import Permissions

    async with _server(degraded_service, embedding_config) as degraded_host:
        async with _client(degraded_host, Permissions.BRAIN_READ) as reader:
            degraded = await reader.get_embedding_capability(tenant_id="tenant-a")

    assert degraded == {
        "status": "unavailable",
        "enabled": True,
        "vector_backend_available": True,
        "runtime_available": False,
        "profile": "embedding-queue-v1",
        "dimension": 8,
        "provider": "deterministic",
        "reason_code": "embedding_runtime_unavailable",
    }
    assert provider.calls == 0
