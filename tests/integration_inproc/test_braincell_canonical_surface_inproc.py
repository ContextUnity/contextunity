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
        permissions=("brain:read", "brain:write", "docs:write"),
        allowed_tenants=(tenant_id,),
        ttl_s=3600.0,
    )


@pytest.mark.asyncio
async def test_canonical_ingest_and_ranked_search_roundtrip(
    braincell_grpc_addr: str,
    token_builder,
) -> None:
    tenant_id = "_doc"
    client = BrainClient(host=braincell_grpc_addr, token=_token(token_builder, tenant_id))

    applied = await client.ingest_document(
        command={
            "schema": "contextunity.cell-source-command/v1",
            "operation_id": "11111111-1111-4111-8111-111111111111",
            "subject": {"tenant_id": tenant_id, "user_id": None},
            "expected_revision_id": None,
            "reactivate_deleted": False,
            "source": {
                "source_family": "documentation",
                "source_path": "docs/canonical.md",
            },
            "scope_path": None,
            "visibility": "tenant",
            "normalization_profile": {
                "profile_id": "documentation-symbols",
                "profile_version": "1.0.0",
            },
            "records": [
                {
                    "record_key": "markdown:1",
                    "search_text": "Canonical semantic search marker",
                    "presentation": {
                        "kind": "documentation",
                        "source_path": "docs/canonical.md",
                        "symbol": "markdown:1",
                        "doc_type": "markdown",
                    },
                }
            ],
        }
    )
    assert applied.outcome == "created"
    search_result = await client.search_cells(
        tenant_id=tenant_id,
        query_text="semantic search marker",
        scope=SearchScope(mode="tenant"),
        cell_kinds=("documentation",),
        source_types=("documentation",),
        limit=5,
    )
    results = search_result.require_applied()

    assert len(results) == 1
    assert results[0].tenant_id == tenant_id
    assert results[0].cell_kind == "documentation"
    assert results[0].source_type == "documentation"
    assert results[0].source_ref == "docs/canonical.md"

    await client.channel.close()


@pytest.mark.asyncio
async def test_ingest_document_rejects_payload_tenant_spoofing(
    braincell_grpc_addr: str,
    token_builder,
) -> None:
    client = BrainClient(host=braincell_grpc_addr, token=_token(token_builder, "tenant-b"))

    with pytest.raises(PlatformServiceError, match="outside token scope"):
        await client.ingest_document(
            command={
                "schema": "contextunity.cell-source-command/v1",
                "operation_id": "22222222-2222-4222-8222-222222222222",
                "subject": {"tenant_id": "tenant-a", "user_id": None},
                "expected_revision_id": None,
                "reactivate_deleted": False,
                "source": {
                    "source_family": "documentation",
                    "source_path": "docs/spoofed.md",
                },
                "scope_path": None,
                "visibility": "tenant",
                "normalization_profile": {
                    "profile_id": "documentation-symbols",
                    "profile_version": "1.0.0",
                },
                "records": [
                    {
                        "record_key": "markdown:1",
                        "search_text": "must not persist",
                        "presentation": {
                            "kind": "documentation",
                            "source_path": "docs/spoofed.md",
                            "symbol": "markdown:1",
                            "doc_type": "markdown",
                        },
                    }
                ],
            }
        )

    await client.channel.close()
