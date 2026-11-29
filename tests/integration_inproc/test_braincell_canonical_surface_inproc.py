"""Canonical BrainCell SDK → gRPC → handler → SQLite production path."""

from __future__ import annotations

from collections.abc import AsyncIterator
from pathlib import Path
from uuid import UUID

import grpc
import pytest
from contextunity.brain.core.config import BrainConfig
from contextunity.brain.service.brain_service import BrainService
from contextunity.brain.service.embeddings.contracts import Embedder
from contextunity.brain.service.interceptors import BrainPermissionInterceptor
from contextunity.brain.storage.sqlite import SqliteBrainStore
from contextunity.core import (
    ContextToken,
    ContextUnit,
    SearchScope,
    TokenBuilder,
    brain_pb2_grpc,
    contextunit_pb2,
    create_grpc_metadata_with_token,
    get_signing_backend,
)
from contextunity.core.cell_source import (
    CellSourceCommand,
    CellSourceRecord,
    CellSourceRef,
    CellSourceSubject,
    NormalizationProfile,
)
from contextunity.core.exceptions import PlatformServiceError
from contextunity.core.sdk import BrainClient
from contextunity.core.types import ContextUnitPayload, JsonValue

pytestmark = [pytest.mark.integration, pytest.mark.inproc]

_EMPTY_CTX: dict[str, JsonValue] = {}


class _EightDimensionalEmbedder:
    async def embed_async(self, text: str) -> list[float]:
        _ = text
        return [0.0] * 8

    async def embed_query_async(self, text: str) -> list[float]:
        _ = text
        return [0.0] * 8

    async def embed_document_async(self, text: str) -> list[float]:
        _ = text
        return [0.0] * 8

    def embed(self, text: str) -> list[float]:
        _ = text
        return [0.0] * 8


def _embedder() -> Embedder:
    return _EightDimensionalEmbedder()


@pytest.fixture
async def braincell_grpc_addr(tmp_path: Path, brain_permission_config: BrainConfig) -> AsyncIterator[str]:
    storage = SqliteBrainStore(db_path=str(tmp_path / "braincell.sqlite3"), vector_dim=8)
    service = BrainService(storage=storage, embedder=_embedder())
    server = grpc.aio.server(interceptors=[BrainPermissionInterceptor(shield_url="", config=brain_permission_config)])
    brain_pb2_grpc.add_BrainServiceServicer_to_server(service, server)
    port = server.add_insecure_port("127.0.0.1:0")
    await server.start()
    try:
        yield f"127.0.0.1:{port}"
    finally:
        await server.stop(5.0)


def _token(token_builder: TokenBuilder, tenant_id: str) -> ContextToken:
    return token_builder.mint_root(
        user_ctx=_EMPTY_CTX,
        permissions=("brain:read", "brain:write", "docs:write"),
        allowed_tenants=(tenant_id,),
        ttl_s=3600.0,
    )


def _documentation_command(
    *,
    tenant_id: str,
    operation_id: UUID,
    source_path: str,
    search_text: str,
) -> CellSourceCommand:
    return CellSourceCommand(
        operation_id=operation_id,
        subject=CellSourceSubject(tenant_id=tenant_id, user_id=None),
        expected_revision_id=None,
        reactivate_deleted=False,
        source=CellSourceRef(
            kind="documentation",
            source_uri=f"file://{source_path}",
            source_key=source_path,
        ),
        scope_path=None,
        visibility="tenant",
        normalization_profile=NormalizationProfile(
            profile_id="documentation-symbols",
            profile_version="1.0.0",
        ),
        records=(
            CellSourceRecord(
                record_key="markdown:1",
                search_text=search_text,
                title=source_path,
                payload={
                    "source_path": source_path,
                    "symbol": "markdown:1",
                    "doc_type": "markdown",
                },
            ),
        ),
    )


@pytest.mark.asyncio
async def test_canonical_ingest_and_ranked_search_roundtrip(
    braincell_grpc_addr: str,
    token_builder: TokenBuilder,
) -> None:
    tenant_id = "_doc"
    async with BrainClient(host=braincell_grpc_addr, token=_token(token_builder, tenant_id)) as client:
        applied = await client.ingest_document(
            command=_documentation_command(
                tenant_id=tenant_id,
                operation_id=UUID("11111111-1111-4111-8111-111111111111"),
                source_path="docs/canonical.md",
                search_text="Canonical semantic search marker",
            )
        )
        assert applied.outcome == "created"
        results = (
            await client.search_cells(
                tenant_id=tenant_id,
                query_text="semantic search marker",
                scope=SearchScope(mode="tenant"),
                cell_kinds=("documentation",),
                source_types=("documentation",),
                limit=5,
            )
        ).require_applied()
        assert len(results) == 1
        assert results[0].tenant_id == tenant_id
        assert results[0].cell_kind == "documentation"
        assert results[0].source_type == "documentation"
        assert results[0].source_ref == "docs/canonical.md"


@pytest.mark.asyncio
async def test_query_cells_proto_and_sdk_public_surface_parity(
    braincell_grpc_addr: str,
    token_builder: TokenBuilder,
) -> None:
    tenant_id = "tenant-a"
    token = _token(token_builder, tenant_id)
    query_payload: ContextUnitPayload = {
        "tenant_id": tenant_id,
        "query_text": "public parity",
        "cell_kind": "fact",
        "source_type": "manual",
        "scope_path": "parity.scope",
        "metadata_filter": {"source_key": "query-parity"},
        "limit": 1,
        "offset": 0,
    }

    async with BrainClient(host=braincell_grpc_addr, token=token) as client:
        created = await client.upsert_cell(
            cell_kind="fact",
            content="public parity fact",
            metadata={"source_key": "query-parity"},
            scope_path="parity.scope",
            source_type="manual",
        )
        sdk_rows = await client.query_cells(
            tenant_id=tenant_id,
            query_text="public parity",
            cell_kind="fact",
            source_type="manual",
            scope_path="parity.scope",
            metadata_filter={"source_key": "query-parity"},
            limit=1,
            offset=0,
        )

    channel = grpc.aio.insecure_channel(braincell_grpc_addr)
    stub = brain_pb2_grpc.BrainServiceStub(channel)
    try:
        proto_rows = [
            ContextUnit.from_protobuf(response).payload
            async for response in stub.QueryCells(
                ContextUnit(payload=query_payload, provenance=["test:query_cells_parity"]).to_protobuf(contextunit_pb2),
                metadata=create_grpc_metadata_with_token(token, backend=get_signing_backend()),
            )
        ]
    finally:
        await channel.close()

    assert proto_rows == sdk_rows
    assert len(proto_rows) == 1
    row = proto_rows[0]
    assert set(row) == {
        "id",
        "tenant_id",
        "cell_kind",
        "content",
        "metadata",
        "score",
        "source_type",
        "source_ref",
        "scope_path",
        "content_hash",
        "confidence",
        "visibility",
    }
    assert row["id"] == created["id"]
    assert row["tenant_id"] == tenant_id
    assert row["cell_kind"] == "fact"
    assert row["content"] == "public parity fact"
    assert row["metadata"] == {
        "source_key": "query-parity",
        "cell_kind": "fact",
        "confidence": 0.5,
        "visibility": "tenant",
    }
    assert row["source_type"] == "manual"
    assert row["source_ref"] is None
    assert row["scope_path"] == "parity.scope"
    assert row["content_hash"] == created["content_hash"]
    assert row["confidence"] == 0.5
    assert row["visibility"] == "tenant"


@pytest.mark.asyncio
async def test_ingest_document_rejects_payload_tenant_spoofing(
    braincell_grpc_addr: str,
    token_builder: TokenBuilder,
) -> None:
    async with BrainClient(host=braincell_grpc_addr, token=_token(token_builder, "tenant-b")) as client:
        with pytest.raises(PlatformServiceError) as error:
            await client.ingest_document(
                command=_documentation_command(
                    tenant_id="tenant-a",
                    operation_id=UUID("22222222-2222-4222-8222-222222222222"),
                    source_path="docs/spoofed.md",
                    search_text="must not persist",
                )
            )
    assert (
        str(error.value) == "Brain IngestDocument failed (PERMISSION_DENIED): [SECURITY_ERROR] Security request denied"
    )
    assert error.value.code == "PLATFORM_SERVICE_ERROR"
    assert error.value.details == {
        "upstream_error_code": "SECURITY_ERROR",
        "upstream_service": "Brain",
        "upstream_rpc": "IngestDocument",
    }

    async with BrainClient(host=braincell_grpc_addr, token=_token(token_builder, "tenant-a")) as client:
        persisted = (
            await client.search_cells(
                tenant_id="tenant-a",
                query_text="must not persist",
                scope=SearchScope(mode="tenant"),
                cell_kinds=("documentation",),
                source_types=("documentation",),
                limit=5,
            )
        ).require_applied()

    assert persisted == ()
