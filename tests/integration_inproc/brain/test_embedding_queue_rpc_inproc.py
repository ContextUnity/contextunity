"""Real grpc.aio queue contracts through the generated Brain client."""

from __future__ import annotations

from typing import override

import pytest
from contextunity.brain.core.config import EmbeddingEnrichmentConfig, EmbeddingProviderConfig, get_core_config
from contextunity.brain.core.config.main import UdbConfig
from contextunity.brain.service.brain_service import BrainService
from contextunity.brain.service.embeddings import DeterministicEmbedder, Embedder
from contextunity.brain.storage.sqlite import SqliteBrainStore
from contextunity.core.exceptions import PlatformServiceError
from contextunity.core.permissions import Permissions
from contextunity.core.sdk.clients.brain import BrainClient
from contextunity.core.types import ContextUnitPayload, JsonDict
from contextunity.core.udb import DebugCaseQuery

from services.brain.tests.embedding_queue_test_support import EmbeddingEnqueueReceipt, EmbeddingJobLease
from tests.integration_inproc.brain.harness import BrainHarness

pytestmark = [pytest.mark.integration, pytest.mark.inproc]

_EMBEDDINGS = EmbeddingProviderConfig(provider="deterministic", dimension=8, space_id="embedding-queue-v1")
_WRITE = (Permissions.BRAIN_WRITE,)
_EMBED = (Permissions.BRAIN_EMBED,)
_READ = (Permissions.BRAIN_READ,)


def _harness(
    embedder: Embedder | None = None,
    *,
    vector_backend_available: bool | None = None,
    embedding_runtime_available: bool = True,
) -> BrainHarness:
    provider = embedder or DeterministicEmbedder(_EMBEDDINGS)

    def build_service(store: SqliteBrainStore) -> BrainService:
        return BrainService(storage=store, embedder=provider, embedding_runtime_available=embedding_runtime_available)

    return BrainHarness(
        config=get_core_config().model_copy(update={"udb": UdbConfig(enabled=True)}),
        embeddings=_EMBEDDINGS,
        embedding_enrichment=EmbeddingEnrichmentConfig(enabled=True, lease_seconds=5),
        vector_backend_available=vector_backend_available,
        service_factory=build_service,
    )


async def _enqueue(client: BrainClient, cell: JsonDict, *, tenant_id: str = "tenant-a") -> EmbeddingEnqueueReceipt:
    return EmbeddingEnqueueReceipt.from_json(
        await client.enqueue_cell_embedding(
            tenant_id=tenant_id, cell_id=str(cell["id"]), content_hash=str(cell["content_hash"])
        )
    )


async def _embed_next_job(harness: BrainHarness) -> ContextUnitPayload:
    """Claim the single queued job and submit it for embedding under its lease."""
    async with harness.client(permissions=_EMBED, user_id=None) as worker:
        [claimed_json] = await worker.claim_cell_embedding_jobs(tenant_id="tenant-a", limit=1)
        claimed = EmbeddingJobLease.from_json(claimed_json)
        return await worker.embed_claimed_cell(tenant_id="tenant-a", job_id=claimed.job_id, lease_id=claimed.lease_id)


async def test_embedding_queue_rpc_composes_hmac_interceptor_and_sdk() -> None:
    """The public RPC lifecycle is tenant-scoped and provider-safe."""
    async with _harness() as harness:
        cell = await harness.storage.upsert_cell(
            tenant_id="tenant-a", cell_kind="document", content="queue over grpc", source_type="manual"
        )
        async with harness.client(permissions=_WRITE, user_id=None) as writer:
            accepted = await _enqueue(writer, cell)
        completed = await _embed_next_job(harness)
        async with harness.client(permissions=_READ, user_id=None) as reader:
            capability = await reader.get_embedding_capability(tenant_id="tenant-a")
            status = await reader.get_cell_embedding_status(
                tenant_id="tenant-a", cell_id=str(cell["id"]), content_hash=str(cell["content_hash"])
            )
        vector_backend_available = harness.storage.vector_backend_available()
        platform_secret = harness.config.security.platform_secret

    assert accepted.status == "pending"
    assert completed["status"] in {"ready", "skipped"}
    assert status["status"] == completed["status"]
    assert capability == {
        "status": "ready",
        "enabled": True,
        "vector_backend_available": vector_backend_available,
        "runtime_available": True,
        "profile": "embedding-queue-v1",
        "dimension": 8,
        "provider": "deterministic",
    }
    assert platform_secret
    assert platform_secret not in str(capability)


async def test_embedding_enqueue_denial_does_not_mutate_sqlite() -> None:
    """The HMAC interceptor denies enqueue before the storage mutation."""
    async with _harness() as harness:
        cell = await harness.storage.upsert_cell(
            tenant_id="tenant-a", cell_kind="document", content="must remain idle", source_type="manual"
        )
        async with harness.client(permissions=(), user_id=None) as denied:
            with pytest.raises(PlatformServiceError):
                await _enqueue(denied, cell)

        assert await harness.storage.claim_embedding_jobs(tenant_id="tenant-a", limit=1, lease_seconds=5) == []


class _StubEmbedder:
    """Route every Embedder entrypoint of a test double through ``embed``."""

    def embed(self, text: str) -> list[float]:
        raise NotImplementedError(text)

    async def embed_async(self, text: str) -> list[float]:
        return self.embed(text)

    async def embed_query_async(self, text: str) -> list[float]:
        return self.embed(text)

    async def embed_document_async(self, text: str) -> list[float]:
        return self.embed(text)


class _MismatchedEmbedder(_StubEmbedder):
    @override
    def embed(self, text: str) -> list[float]:
        return [0.0] * 7


class _FailingEmbedder(_StubEmbedder):
    secret = "provider-secret-must-not-leak"

    @override
    def embed(self, text: str) -> list[float]:
        raise RuntimeError(self.secret)


class _CountingEmbedder(_StubEmbedder):
    def __init__(self) -> None:
        self.calls = 0

    @override
    def embed(self, text: str) -> list[float]:
        self.calls += 1
        return DeterministicEmbedder(_EMBEDDINGS).embed(text)


async def test_embedding_enqueue_preserves_document_visibility_and_denies_cross_tenant_without_mutation() -> None:
    """Signed RPC accepts the tenant document policy and denies a foreign enqueue."""
    async with _harness() as harness:
        tenant_a, tenant_b = [
            await harness.storage.upsert_cell(
                tenant_id=tenant_id,
                cell_kind="document",
                content=content,
                source_type="documentation",
                visibility="tenant",
            )
            for tenant_id, content in (
                ("tenant-a", "private documentation"),
                ("tenant-b", "other tenant documentation"),
            )
        ]
        async with harness.client(permissions=_WRITE, user_id=None) as writer:
            accepted = await _enqueue(writer, tenant_a)
            with pytest.raises(PlatformServiceError):
                await _enqueue(writer, tenant_b, tenant_id="tenant-b")

        assert accepted.status == "pending"
        assert await harness.storage.claim_embedding_jobs(tenant_id="tenant-b", limit=1, lease_seconds=5) == []


async def test_embedding_rpc_rejects_dimension_mismatch_without_completion() -> None:
    """Brain rejects a wrong dimension before Worker records a terminal result."""
    async with _harness(_MismatchedEmbedder()) as harness:
        cell = await harness.storage.upsert_cell(
            tenant_id="tenant-a", cell_kind="document", content="dimension boundary", source_type="manual"
        )
        async with harness.client(permissions=_WRITE, user_id=None) as writer:
            await _enqueue(writer, cell)
        result = await _embed_next_job(harness)
        async with harness.client(permissions=_READ, user_id=None) as reader:
            status = await reader.get_cell_embedding_status(
                tenant_id="tenant-a", cell_id=str(cell["id"]), content_hash=str(cell["content_hash"])
            )

    assert result == {"status": "rejected", "error_code": "dimension_mismatch"}
    assert status["status"] == "processing"


async def test_embedding_rpc_provider_failure_is_retryable_with_one_redacted_udb_readback() -> None:
    """A provider outage is retryable and emits one safe public UDB case."""
    async with _harness(_FailingEmbedder()) as harness:
        cell = await harness.storage.upsert_cell(
            tenant_id="tenant-a", cell_kind="document", content="provider outage", source_type="manual"
        )
        async with harness.client(permissions=_WRITE, user_id=None) as writer:
            await _enqueue(writer, cell)
        result = await _embed_next_job(harness)
        async with harness.client(permissions=(*_READ, Permissions.TRACE_READ), user_id=None) as reader:
            cases = await reader.query_debug_cases(DebugCaseQuery(limit=1), tenant_id="tenant-a")

    assert result == {"status": "retryable", "error_code": "provider_failure"}
    assert len(cases) == 1
    assert _FailingEmbedder.secret not in str(cases[0])


_READY_CAPABILITY: JsonDict = {
    "status": "ready",
    "enabled": True,
    "vector_backend_available": True,
    "runtime_available": True,
    "profile": "embedding-queue-v1",
    "dimension": 8,
    "provider": "deterministic",
}


async def test_embedding_capability_ready_does_not_invoke_provider() -> None:
    """A ready capability uses a ready provider/storage fixture without embedding."""
    provider = _CountingEmbedder()
    async with _harness(provider, vector_backend_available=True) as harness:
        async with harness.client(permissions=_READ, user_id=None) as reader:
            ready = await reader.get_embedding_capability(tenant_id="tenant-a")

    assert ready == _READY_CAPABILITY
    assert provider.calls == 0


async def test_embedding_capability_degraded_is_unavailable_without_provider_invocation() -> None:
    """A degraded runtime is unavailable without invoking the ready provider."""
    provider = _CountingEmbedder()
    async with _harness(provider, vector_backend_available=True, embedding_runtime_available=False) as harness:
        async with harness.client(permissions=_READ, user_id=None) as reader:
            degraded = await reader.get_embedding_capability(tenant_id="tenant-a")

    assert degraded == {
        **_READY_CAPABILITY,
        "status": "unavailable",
        "runtime_available": False,
        "reason_code": "embedding_runtime_unavailable",
    }
    assert provider.calls == 0
