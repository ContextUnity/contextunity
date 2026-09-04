"""Forge normalized source -> strict Brain lifecycle -> current search proof."""

from __future__ import annotations

import hashlib
import uuid
from collections.abc import AsyncIterator
from pathlib import Path

import grpc
import pytest
from contextunity.brain.core.config import BrainConfig
from contextunity.brain.service.embeddings.contracts import Embedder
from contextunity.core import BrainClient, ContextToken, SearchScope, TokenBuilder
from contextunity.core.cell_source import (
    CellSourceResult,
    CellSourceSubject,
    DeleteCellSourceCommand,
    DocumentSourceRef,
)
from contextunity.core.exceptions import PlatformServiceError
from contextunity.forge.documentation.refresh import document_workspace_scope, ingest_discovered_document
from contextunity.forge.documentation.sources import DiscoveredDoc

pytestmark = pytest.mark.inproc

_DOC_TENANT = "_doc"
_MAX_FILE_BYTES = 4096
_VECTOR_DIM = 8


class _EightDimensionalEmbedder:
    """Stand in for the unavailable ONNX/HTTP embedder; matches SqliteBrainStore dim."""

    async def embed_async(self, text: str) -> list[float]:
        del text
        return [0.0] * _VECTOR_DIM

    async def embed_query_async(self, text: str) -> list[float]:
        del text
        return [0.0] * _VECTOR_DIM

    async def embed_document_async(self, text: str) -> list[float]:
        del text
        return [0.0] * _VECTOR_DIM

    def embed(self, text: str) -> list[float]:
        del text
        return [0.0] * _VECTOR_DIM


def _embedder() -> Embedder:
    return _EightDimensionalEmbedder()


@pytest.fixture
async def brain_grpc_addr(tmp_path: Path, brain_permission_config: BrainConfig) -> AsyncIterator[str]:
    from contextunity.brain.service.brain_service import BrainService
    from contextunity.brain.service.interceptors import BrainPermissionInterceptor
    from contextunity.brain.storage.sqlite import SqliteBrainStore
    from contextunity.core import brain_pb2_grpc

    storage = SqliteBrainStore(db_path=str(tmp_path / "brain.sqlite3"), vector_dim=_VECTOR_DIM)
    service = BrainService(storage=storage, embedder=_embedder())
    server = grpc.aio.server(interceptors=[BrainPermissionInterceptor(shield_url="", config=brain_permission_config)])
    brain_pb2_grpc.add_BrainServiceServicer_to_server(service, server)
    port = server.add_insecure_port("127.0.0.1:0")
    await server.start()
    try:
        yield f"127.0.0.1:{port}"
    finally:
        await server.stop(5.0)


def _token(token_builder: TokenBuilder) -> ContextToken:
    return token_builder.mint_root(
        user_ctx={},
        permissions=("brain:read", "brain:write", "docs:write"),
        allowed_tenants=(_DOC_TENANT,),
        ttl_s=3600.0,
    )


def _discovered(rel_path: str, source: Path) -> DiscoveredDoc:
    return {
        "rel_path": rel_path,
        "path": str(source),
        "service": "contextunity",
        "source_group": "contextunity.docs",
    }


async def _ingest(
    client: BrainClient,
    *,
    source: Path,
    rel_path: str,
    workspace_id: str,
    workspace_root: Path,
    operation_id: uuid.UUID,
    expected_revision_id: uuid.UUID | None,
) -> CellSourceResult:
    raw = source.read_bytes()
    return await ingest_discovered_document(
        doc=_discovered(rel_path, source),
        brain=client,
        tenant=_DOC_TENANT,
        workspace_id=workspace_id,
        workspace_root=workspace_root,
        max_file_bytes=_MAX_FILE_BYTES,
        input_revision=hashlib.sha256(raw).hexdigest(),
        operation_id=operation_id,
        expected_revision_id=expected_revision_id,
        reactivate_deleted=False,
    )


async def _search_documentation(client: BrainClient, query_text: str) -> list[str]:
    result = await client.search_cells(
        tenant_id=_DOC_TENANT,
        query_text=query_text,
        scope=SearchScope(mode="tenant"),
        cell_kinds=("documentation",),
        source_types=("documentation",),
        limit=5,
    )
    return [cell.content for cell in result.require_applied()]


def _delete_command(
    *,
    operation_id: uuid.UUID,
    source_path: str,
    workspace_id: str,
    expected_revision_id: uuid.UUID,
) -> DeleteCellSourceCommand:
    return DeleteCellSourceCommand(
        operation_id=operation_id,
        subject=CellSourceSubject(tenant_id=_DOC_TENANT),
        source=DocumentSourceRef(source_path=source_path),
        scope_path=document_workspace_scope(workspace_id),
        expected_revision_id=expected_revision_id,
    )


@pytest.mark.asyncio
async def test_forge_source_roundtrip_replaces_and_deletes_current_manifest(
    tmp_path: Path,
    brain_grpc_addr: str,
    token_builder: TokenBuilder,
) -> None:
    source_path = "docs/proof.md"
    source = tmp_path / source_path
    source.parent.mkdir(parents=True)
    source.write_text("# Proof\n\nfirst revision\n", encoding="utf-8")
    client = BrainClient(host=brain_grpc_addr, token=_token(token_builder))
    try:
        created = await _ingest(
            client,
            source=source,
            rel_path=source_path,
            workspace_id="workspace-1",
            workspace_root=tmp_path,
            operation_id=uuid.UUID("11111111-1111-4111-8111-111111111111"),
            expected_revision_id=None,
        )
        assert created.outcome == "created"

        source.write_text("# Proof\n\nsecond revision marker\n", encoding="utf-8")
        replaced = await _ingest(
            client,
            source=source,
            rel_path=source_path,
            workspace_id="workspace-1",
            workspace_root=tmp_path,
            operation_id=uuid.UUID("22222222-2222-4222-8222-222222222222"),
            expected_revision_id=created.revision_id,
        )
        assert replaced.outcome == "replaced"
        assert replaced.source_id == created.source_id

        current = await _search_documentation(client, "second revision marker")
        assert current == ["# Proof\n\nsecond revision marker\n"]
        assert await _search_documentation(client, "first revision") == []

        deleted = await client.delete_document(
            command=_delete_command(
                operation_id=uuid.UUID("33333333-3333-4333-8333-333333333333"),
                source_path=source_path,
                workspace_id="workspace-1",
                expected_revision_id=replaced.revision_id,
            )
        )
        assert deleted.outcome == "deleted"

        assert not await _search_documentation(client, "second revision marker")
    finally:
        await client.channel.close()


@pytest.mark.asyncio
async def test_same_document_path_in_distinct_workspaces_creates_distinct_sources(
    tmp_path: Path,
    brain_grpc_addr: str,
    token_builder: TokenBuilder,
) -> None:
    client = BrainClient(host=brain_grpc_addr, token=_token(token_builder))
    rel_path = "docs/guide.md"
    shared = "# Shared path\n\nworkspace isolated\n"
    try:
        results: list[CellSourceResult] = []
        for index, workspace_id in enumerate(("workspace-a", "workspace-b"), start=1):
            workspace_root = tmp_path / workspace_id
            source = workspace_root / rel_path
            source.parent.mkdir(parents=True)
            source.write_text(shared, encoding="utf-8")
            results.append(
                await _ingest(
                    client,
                    source=source,
                    rel_path=rel_path,
                    workspace_id=workspace_id,
                    workspace_root=workspace_root,
                    operation_id=uuid.UUID(f"00000000-0000-4000-8000-{index:012d}"),
                    expected_revision_id=None,
                )
            )

        assert [result.outcome for result in results] == ["created", "created"]
        assert results[0].source_id != results[1].source_id

        with pytest.raises(PlatformServiceError):
            await client.delete_document(
                command=_delete_command(
                    operation_id=uuid.UUID("00000000-0000-4000-8000-000000000003"),
                    source_path=rel_path,
                    workspace_id="workspace-a",
                    expected_revision_id=results[1].revision_id,
                )
            )

        deleted = await client.delete_document(
            command=_delete_command(
                operation_id=uuid.UUID("00000000-0000-4000-8000-000000000004"),
                source_path=rel_path,
                workspace_id="workspace-a",
                expected_revision_id=results[0].revision_id,
            )
        )
        assert deleted.source_id == results[0].source_id
        assert await _search_documentation(client, "workspace isolated") == [shared]

        workspace_b_root = tmp_path / "workspace-b"
        workspace_b_source = workspace_b_root / rel_path
        replacement = "# Shared path\n\nworkspace B replacement\n"
        workspace_b_source.write_text(replacement, encoding="utf-8")
        workspace_b_replaced = await _ingest(
            client,
            source=workspace_b_source,
            rel_path=rel_path,
            workspace_id="workspace-b",
            workspace_root=workspace_b_root,
            operation_id=uuid.UUID("00000000-0000-4000-8000-000000000005"),
            expected_revision_id=results[1].revision_id,
        )
        assert workspace_b_replaced.outcome == "replaced"
        assert workspace_b_replaced.source_id == results[1].source_id
        assert await _search_documentation(client, "workspace B replacement") == [replacement]
        assert await _search_documentation(client, "workspace isolated") == []
    finally:
        await client.channel.close()
