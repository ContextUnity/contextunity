"""Canonical BrainCell SDK -> gRPC -> handler -> SQLite production path."""

from __future__ import annotations

from collections.abc import AsyncIterator

import grpc
import pytest
from contextunity.core import ContextToken, SearchScope
from contextunity.core.exceptions import PlatformServiceError
from contextunity.core.sdk import BrainClient

pytestmark = pytest.mark.inproc


class _EightDimensionalEmbedder:
    async def embed_async(self, _text: str) -> list[float]:
        return [0.0] * 8

    async def embed_query_async(self, _text: str) -> list[float]:
        return [0.0] * 8

    async def embed_document_async(self, _text: str) -> list[float]:
        return [0.0] * 8

    def embed(self, _text: str) -> list[float]:
        return [0.0] * 8


@pytest.fixture
async def braincell_grpc_addr(tmp_path) -> AsyncIterator[str]:
    from contextunity.brain.service.brain_service import BrainService
    from contextunity.brain.service.interceptors import BrainPermissionInterceptor
    from contextunity.brain.storage.sqlite import SqliteBrainStore
    from contextunity.core import brain_pb2_grpc

    storage = SqliteBrainStore(db_path=str(tmp_path / "braincell.sqlite3"), vector_dim=8)
    service = BrainService(storage=storage, embedder=_EightDimensionalEmbedder())
    server = grpc.aio.server(interceptors=[BrainPermissionInterceptor(shield_url="")])
    brain_pb2_grpc.add_BrainServiceServicer_to_server(service, server)
    port = server.add_insecure_port("127.0.0.1:0")
    await server.start()
    try:
        yield f"127.0.0.1:{port}"
    finally:
        await server.stop(5.0)


def _token(token_builder, tenant_id: str) -> ContextToken:
    return token_builder.mint_root(
        user_ctx={},
        permissions=("brain:read", "brain:write"),
        allowed_tenants=(tenant_id,),
        ttl_s=3600.0,
    )


@pytest.mark.asyncio
async def test_canonical_ingest_and_ranked_search_roundtrip(
    braincell_grpc_addr: str,
    token_builder,
) -> None:
    tenant_id = "tenant-a"
    client = BrainClient(host=braincell_grpc_addr, token=_token(token_builder, tenant_id))

    document_id = await client.ingest_document(
        tenant_id=tenant_id,
        content="Canonical document ingestion keeps enrichment semantics.",
        source_type="documentation",
        metadata={"source_ref": "docs/canonical.md"},
    )
    document = await client.get_cell(tenant_id=tenant_id, cell_id=document_id)
    assert document is not None
    assert document["cell_kind"] == "document"
    assert document["source_type"] == "documentation"

    cell = await client.upsert_cell(
        tenant_id=tenant_id,
        cell_kind="chunk",
        content="Canonical semantic search marker",
        source_type="documentation",
        source_ref="docs/canonical.md",
        confidence=0.8,
    )
    search_result = await client.search_cells(
        tenant_id=tenant_id,
        query_text="semantic search marker",
        scope=SearchScope(mode="tenant"),
        source_types=("documentation",),
        limit=5,
    )
    results = search_result.require_applied()

    assert [result.id for result in results] == [cell["id"]]
    assert results[0].tenant_id == tenant_id
    assert results[0].cell_kind == "chunk"
    assert results[0].source_ref == "docs/canonical.md"
    assert results[0].confidence == cell["confidence"]

    await client.channel.close()


@pytest.mark.asyncio
async def test_ingest_document_rejects_payload_tenant_spoofing(
    braincell_grpc_addr: str,
    token_builder,
) -> None:
    client = BrainClient(host=braincell_grpc_addr, token=_token(token_builder, "tenant-b"))

    with pytest.raises(PlatformServiceError, match="outside token scope"):
        await client.ingest_document(
            tenant_id="tenant-a",
            content="must not persist",
            source_type="documentation",
        )

    await client.channel.close()
