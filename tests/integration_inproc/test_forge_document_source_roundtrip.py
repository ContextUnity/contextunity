"""Forge normalized source -> strict Brain lifecycle -> current search proof."""

from __future__ import annotations

import hashlib
import uuid
from collections.abc import AsyncIterator
from pathlib import Path

import grpc
import pytest
from contextunity.core import BrainClient, ContextToken, SearchScope
from contextunity.core.cell_source import (
    CellSourceSubject,
    DeleteCellSourceCommand,
    DocumentSourceRef,
)
from contextunity.core.exceptions import PlatformServiceError
from contextunity.forge.documentation.refresh import document_workspace_scope, ingest_discovered_document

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
async def brain_grpc_addr(tmp_path: Path) -> AsyncIterator[str]:
    from contextunity.brain.service.brain_service import BrainService
    from contextunity.brain.service.interceptors import BrainPermissionInterceptor
    from contextunity.brain.storage.sqlite import SqliteBrainStore
    from contextunity.core import brain_pb2_grpc

    storage = SqliteBrainStore(db_path=str(tmp_path / "brain.sqlite3"), vector_dim=8)
    service = BrainService(storage=storage, embedder=_EightDimensionalEmbedder())
    server = grpc.aio.server(interceptors=[BrainPermissionInterceptor(shield_url="")])
    brain_pb2_grpc.add_BrainServiceServicer_to_server(service, server)
    port = server.add_insecure_port("127.0.0.1:0")
    await server.start()
    try:
        yield f"127.0.0.1:{port}"
    finally:
        await server.stop(5.0)


def _token(token_builder) -> ContextToken:
    return token_builder.mint_root(
        user_ctx={},
        permissions=("brain:read", "brain:write", "docs:write"),
        allowed_tenants=("_doc",),
        ttl_s=3600.0,
    )


@pytest.mark.asyncio
async def test_forge_source_roundtrip_replaces_and_deletes_current_manifest(
    tmp_path: Path,
    brain_grpc_addr: str,
    token_builder,
) -> None:
    source_path = "docs/proof.md"
    source = tmp_path / source_path
    source.parent.mkdir(parents=True)
    source.write_text("# Proof\n\nfirst revision\n", encoding="utf-8")
    client = BrainClient(host=brain_grpc_addr, token=_token(token_builder))

    first_bytes = source.read_bytes()
    created = await ingest_discovered_document(
        doc={
            "rel_path": source_path,
            "path": str(source),
            "service": "contextunity",
            "source_group": "contextunity.docs",
        },
        brain=client,
        tenant="_doc",
        workspace_id="workspace-1",
        workspace_root=tmp_path,
        max_file_bytes=4096,
        input_revision=hashlib.sha256(first_bytes).hexdigest(),
        operation_id=uuid.UUID("11111111-1111-4111-8111-111111111111"),
        expected_revision_id=None,
        reactivate_deleted=False,
    )
    assert created.outcome == "created"

    source.write_text("# Proof\n\nsecond revision marker\n", encoding="utf-8")
    second_bytes = source.read_bytes()
    replaced = await ingest_discovered_document(
        doc={
            "rel_path": source_path,
            "path": str(source),
            "service": "contextunity",
            "source_group": "contextunity.docs",
        },
        brain=client,
        tenant="_doc",
        workspace_id="workspace-1",
        workspace_root=tmp_path,
        max_file_bytes=4096,
        input_revision=hashlib.sha256(second_bytes).hexdigest(),
        operation_id=uuid.UUID("22222222-2222-4222-8222-222222222222"),
        expected_revision_id=created.revision_id,
        reactivate_deleted=False,
    )
    assert replaced.outcome == "replaced"

    current = await client.search_cells(
        tenant_id="_doc",
        query_text="second revision marker",
        scope=SearchScope(mode="tenant"),
        cell_kinds=("documentation",),
        source_types=("documentation",),
        limit=5,
    )
    assert [cell.content for cell in current.require_applied()] == ["# Proof\n\nsecond revision marker\n"]

    deleted = await client.delete_document(
        command=DeleteCellSourceCommand(
            operation_id=uuid.UUID("33333333-3333-4333-8333-333333333333"),
            subject=CellSourceSubject(tenant_id="_doc"),
            source=DocumentSourceRef(source_path="docs/proof.md"),
            scope_path=document_workspace_scope("workspace-1"),
            expected_revision_id=replaced.revision_id,
        )
    )
    assert deleted.outcome == "deleted"

    after_delete = await client.search_cells(
        tenant_id="_doc",
        query_text="second revision marker",
        scope=SearchScope(mode="tenant"),
        cell_kinds=("documentation",),
        source_types=("documentation",),
        limit=5,
    )
    assert not after_delete.require_applied()
    await client.channel.close()


@pytest.mark.asyncio
async def test_same_document_path_in_distinct_workspaces_creates_distinct_sources(
    tmp_path: Path,
    brain_grpc_addr: str,
    token_builder,
) -> None:
    client = BrainClient(host=brain_grpc_addr, token=_token(token_builder))
    results = []
    for index, workspace_id in enumerate(("workspace-a", "workspace-b"), start=1):
        workspace_root = tmp_path / workspace_id
        source = workspace_root / "docs" / "guide.md"
        source.parent.mkdir(parents=True)
        source.write_text("# Shared path\n\nworkspace isolated\n", encoding="utf-8")
        raw = source.read_bytes()
        results.append(
            await ingest_discovered_document(
                doc={
                    "rel_path": "docs/guide.md",
                    "path": str(source),
                    "service": "contextunity",
                    "source_group": "contextunity.docs",
                },
                brain=client,
                tenant="_doc",
                workspace_id=workspace_id,
                workspace_root=workspace_root,
                max_file_bytes=4096,
                input_revision=hashlib.sha256(raw).hexdigest(),
                operation_id=uuid.UUID(f"00000000-0000-4000-8000-{index:012d}"),
                expected_revision_id=None,
                reactivate_deleted=False,
            )
        )

    assert [result.outcome for result in results] == ["created", "created"]
    assert results[0].source_id != results[1].source_id

    with pytest.raises(PlatformServiceError):
        await client.delete_document(
            command=DeleteCellSourceCommand(
                operation_id=uuid.UUID("00000000-0000-4000-8000-000000000003"),
                subject=CellSourceSubject(tenant_id="_doc"),
                source=DocumentSourceRef(source_path="docs/guide.md"),
                scope_path=document_workspace_scope("workspace-a"),
                expected_revision_id=results[1].revision_id,
            )
        )

    deleted = await client.delete_document(
        command=DeleteCellSourceCommand(
            operation_id=uuid.UUID("00000000-0000-4000-8000-000000000004"),
            subject=CellSourceSubject(tenant_id="_doc"),
            source=DocumentSourceRef(source_path="docs/guide.md"),
            scope_path=document_workspace_scope("workspace-a"),
            expected_revision_id=results[0].revision_id,
        )
    )
    assert deleted.source_id == results[0].source_id

    workspace_b_root = tmp_path / "workspace-b"
    workspace_b_source = workspace_b_root / "docs" / "guide.md"
    workspace_b_source.write_text("# Shared path\n\nworkspace B replacement\n", encoding="utf-8")
    replacement_raw = workspace_b_source.read_bytes()
    workspace_b_replaced = await ingest_discovered_document(
        doc={
            "rel_path": "docs/guide.md",
            "path": str(workspace_b_source),
            "service": "contextunity",
            "source_group": "contextunity.docs",
        },
        brain=client,
        tenant="_doc",
        workspace_id="workspace-b",
        workspace_root=workspace_b_root,
        max_file_bytes=4096,
        input_revision=hashlib.sha256(replacement_raw).hexdigest(),
        operation_id=uuid.UUID("00000000-0000-4000-8000-000000000005"),
        expected_revision_id=results[1].revision_id,
        reactivate_deleted=False,
    )
    assert workspace_b_replaced.outcome == "replaced"
    assert workspace_b_replaced.source_id == results[1].source_id
    await client.channel.close()
