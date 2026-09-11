"""Real grpc.aio coverage for the public Engram View read surface."""

from __future__ import annotations

from collections.abc import Generator
from pathlib import Path
from unittest.mock import AsyncMock
from uuid import uuid4

import grpc
import pytest
from contextunity.brain.core.config import BrainConfig, reset_core_config, set_core_config
from contextunity.brain.core.config.main import EngramViewConfig
from contextunity.brain.storage.sqlite import SqliteBrainStore
from contextunity.core import ContextUnit, brain_pb2_grpc, contextunit_pb2
from contextunity.core.engram_view import (
    EngramViewRequest,
    ExpandEngramViewRequest,
    FocusEngramViewRequest,
    GetEngramViewCellsRequest,
)
from contextunity.core.engrams import EngramCommand, EngramEvidenceUuidRef, EngramKind, EngramRecord
from contextunity.core.exceptions import PlatformServiceError
from contextunity.core.permissions import Permissions

from tests.integration.brain.engram_test_support import (
    advance_source_cell,
    brain_client,
    brain_server,
    brain_service,
    create_edge,
    engram_command,
    engram_verified_subject,
    serialized_test_token,
    source_cell,
    source_cell_id,
)
from tests.integration.brain.engram_test_support import engram_config as make_engram_config

pytestmark = [pytest.mark.integration, pytest.mark.inproc]


@pytest.fixture
def engram_view_config() -> Generator[BrainConfig, None, None]:
    config = make_engram_config()
    config.engram_view = EngramViewConfig(enabled=True, structured_codec_enabled=True, codec="toon")
    set_core_config(config)
    try:
        yield config
    finally:
        reset_core_config()


async def _curated_engram(
    store: SqliteBrainStore, config: BrainConfig, *, with_second_source: bool = False
) -> EngramRecord:
    primary_cell_id = await source_cell_id(store)
    command = engram_command(primary_cell_id)
    if with_second_source:
        second_cell_id = await source_cell_id(store)
        linked_cell_ids = (primary_cell_id, second_cell_id)
        command = command.model_copy(
            update={
                "linked_cell_ids": linked_cell_ids,
                "evidence_refs": tuple(
                    EngramEvidenceUuidRef(kind="brain_cell", id=cell_id) for cell_id in linked_cell_ids
                ),
            }
        )
    async with brain_server(brain_service(store), config) as host:
        async with brain_client(host, Permissions.BRAIN_WRITE, Permissions.ADMIN_WRITE) as client:
            return await client.curate_engram(command)


@pytest.mark.asyncio
async def test_get_focus_expand_and_cells_roundtrip_over_real_grpc(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path, engram_view_config: BrainConfig
) -> None:
    store = SqliteBrainStore(str(tmp_path / "engram-view.sqlite3"), vector_dim=8)
    curated = await _curated_engram(store, engram_view_config)
    request = EngramViewRequest(
        engram_id=curated.engram_id,
        scope=curated.provenance.scope,
        expected_revision=curated.revision,
        expected_source_hash=curated.source_hash,
        expected_content_hash=curated.content_hash,
    )
    service = brain_service(store)
    scoped_reader = AsyncMock(wraps=store.get_cell)
    monkeypatch.setattr(store, "get_cell", scoped_reader)
    async with brain_server(service, engram_view_config) as host:
        async with brain_client(host, Permissions.BRAIN_READ) as client:
            fetched = await client.get_engram_view(request)
            assert fetched is not None
            focused = await client.focus_engram_view(
                FocusEngramViewRequest(**request.model_dump(), line_id=fetched.lines[0].line_id)
            )
            expanded = await client.expand_engram_view(
                ExpandEngramViewRequest(**request.model_dump(), reference=curated.evidence_refs[0])
            )
            cells = await client.get_engram_view_cells(
                GetEngramViewCellsRequest(**request.model_dump(), cell_ids=curated.linked_cell_ids)
            )
    canonical_cell = await store.get_cell(
        tenant_id="tenant-a", cell_id=str(curated.linked_cell_ids[0]), user_id="user-a"
    )

    assert fetched is not None
    assert canonical_cell is not None
    assert fetched.engram_id == curated.engram_id
    assert fetched.prompt_cache_metadata.matches_parent(curated)
    assert curated.markdown not in fetched.prompt_cache_metadata.model_dump_json()
    assert focused.line == fetched.lines[0]
    assert expanded.reference == fetched.references[0]
    assert expanded.source.kind == "brain_cell"
    assert expanded.source.content == canonical_cell["content"]
    assert cells.cells[0].cell_id == curated.linked_cell_ids[0]
    assert cells.cells[0].content == canonical_cell["content"]
    assert cells.cells[0].content_hash == canonical_cell["content_hash"]
    assert len(scoped_reader.await_args_list) == 3
    for await_args in scoped_reader.await_args_list[:2]:
        assert await_args.kwargs["project_id"] == "platform"
        assert await_args.kwargs["scope"] == request.scope


@pytest.mark.asyncio
async def test_expand_reads_the_requested_current_canonical_source(
    tmp_path: Path, engram_view_config: BrainConfig
) -> None:
    """The public expansion seam never substitutes the first stored section."""
    store = SqliteBrainStore(str(tmp_path / "engram-view-bindings.sqlite3"), vector_dim=8)
    curated = await _curated_engram(store, engram_view_config, with_second_source=True)
    second_reference = EngramEvidenceUuidRef(kind="brain_cell", id=curated.linked_cell_ids[1])
    view_request = EngramViewRequest(
        engram_id=curated.engram_id,
        scope=curated.provenance.scope,
        expected_revision=curated.revision,
        expected_source_hash=curated.source_hash,
        expected_content_hash=curated.content_hash,
    )
    request = ExpandEngramViewRequest(
        **view_request.model_dump(),
        reference=second_reference,
    )

    async with brain_server(brain_service(store), engram_view_config) as host:
        async with brain_client(host, Permissions.BRAIN_READ) as client:
            fetched = await client.get_engram_view(view_request)
            expanded = await client.expand_engram_view(request)

    assert fetched is not None
    assert expanded.reference == second_reference
    assert expanded.source.kind == "brain_cell"
    assert expanded.source.cell_id == curated.linked_cell_ids[1]


@pytest.mark.asyncio
async def test_expand_reads_only_the_exact_current_canonical_celledge(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path, engram_view_config: BrainConfig
) -> None:
    """A closed CellEdge ref materializes its exact current canonical revision."""
    store = SqliteBrainStore(str(tmp_path / "engram-view-edge-source.sqlite3"), vector_dim=8)
    source = await source_cell(store, user_id=None, visibility="tenant")
    target = await source_cell(store, user_id=None, visibility="tenant")
    edge = await create_edge(
        store,
        tenant_id="tenant-a",
        source_cell_id=source.cell_id,
        target_cell_id=target.cell_id,
    )
    service = brain_service(store)
    curated = await service.engram_curator.curate_engram_candidate(
        subject=engram_verified_subject(),
        tenant_id="tenant-a",
        user_id="user-a",
        project_id="platform",
        command=EngramCommand(
            operation_id=uuid4(),
            markdown="# Exact CellEdge source",
            kind=EngramKind.TOPOLOGY,
            linked_cell_ids=(source.cell_id,),
            evidence_refs=(edge.evidence_ref(),),
            submitted_confidence=0.5,
        ),
    )
    request = EngramViewRequest(
        engram_id=curated.engram_id,
        scope=curated.provenance.scope,
        expected_revision=curated.revision,
        expected_source_hash=curated.source_hash,
        expected_content_hash=curated.content_hash,
    )
    scoped_reader = AsyncMock(wraps=store.get_cell_edge_revision)
    monkeypatch.setattr(store, "get_cell_edge_revision", scoped_reader)
    async with brain_server(service, engram_view_config) as host:
        async with brain_client(host, Permissions.BRAIN_READ) as client:
            expanded = await client.expand_engram_view(
                ExpandEngramViewRequest(**request.model_dump(), reference=edge.evidence_ref())
            )
            with pytest.raises(PlatformServiceError, match="Engram View source not found"):
                await client.expand_engram_view(
                    ExpandEngramViewRequest(
                        **request.model_dump(),
                        reference=edge.evidence_ref().model_copy(update={"content_hash": "0" * 64}),
                    )
                )

    assert expanded.source.kind == "cell_edge_revision"
    assert expanded.source.content_hash == edge.content_hash
    assert expanded.source.edge.revision_id == edge.revision_id
    await_args = scoped_reader.await_args
    assert await_args is not None
    assert await_args.kwargs["project_id"] == "platform"
    assert await_args.kwargs["scope"] == request.scope


@pytest.mark.asyncio
async def test_view_request_rejects_missing_pins_and_foreign_or_unavailable_views(
    tmp_path: Path, engram_view_config: BrainConfig
) -> None:
    store = SqliteBrainStore(str(tmp_path / "engram-view-denial.sqlite3"), vector_dim=8)
    curated = await _curated_engram(store, engram_view_config)
    async with brain_server(brain_service(store), engram_view_config) as host:
        channel = grpc.aio.insecure_channel(host)
        try:
            stub = brain_pb2_grpc.BrainServiceStub(channel)
            with pytest.raises(grpc.aio.AioRpcError) as error:
                await stub.GetEngramView(
                    ContextUnit(payload={"engram_id": str(curated.engram_id)}).to_protobuf(contextunit_pb2),
                    metadata=(("authorization", f"Bearer {serialized_test_token(Permissions.BRAIN_READ)}"),),
                )
            assert error.value.code() == grpc.StatusCode.INVALID_ARGUMENT
            assert error.value.details() == "[BRAIN_VALIDATION_ERROR] GetEngramView requires complete parent pins"
        finally:
            await channel.close()
        async with brain_client(host, Permissions.BRAIN_READ, user_id="other-user") as foreign:
            assert (
                await foreign.get_engram_view(
                    EngramViewRequest(
                        engram_id=curated.engram_id,
                        scope=curated.provenance.scope,
                        expected_revision=curated.revision,
                        expected_source_hash=curated.source_hash,
                        expected_content_hash=curated.content_hash,
                    )
                )
                is None
            )
        async with brain_client(host, Permissions.BRAIN_READ) as client:
            with pytest.raises(PlatformServiceError, match="Engram View cell source not found"):
                await client.get_engram_view_cells(
                    GetEngramViewCellsRequest(
                        engram_id=curated.engram_id,
                        scope=curated.provenance.scope,
                        expected_revision=curated.revision,
                        expected_source_hash=curated.source_hash,
                        expected_content_hash=curated.content_hash,
                        cell_ids=(uuid4(),),
                    )
                )
        async with brain_client(host) as denied:
            with pytest.raises(PlatformServiceError, match="PERMISSION_DENIED"):
                await denied.focus_engram_view(
                    FocusEngramViewRequest(
                        engram_id=curated.engram_id,
                        scope=curated.provenance.scope,
                        expected_revision=curated.revision,
                        expected_source_hash=curated.source_hash,
                        expected_content_hash=curated.content_hash,
                        line_id="summary",
                    )
                )


@pytest.mark.asyncio
async def test_view_cells_fail_closed_after_canonical_source_lifecycle_mutation(
    tmp_path: Path, engram_view_config: BrainConfig
) -> None:
    """A persisted projection row cannot survive its canonical source lifecycle advance."""
    store = SqliteBrainStore(str(tmp_path / "engram-view-source-mutation.sqlite3"), vector_dim=8)
    source = await source_cell(store)
    async with brain_server(brain_service(store), engram_view_config) as host:
        async with brain_client(host, Permissions.BRAIN_WRITE, Permissions.ADMIN_WRITE) as client:
            curated = await client.curate_engram(engram_command(source.cell_id))
    request = GetEngramViewCellsRequest(
        engram_id=curated.engram_id,
        scope=curated.provenance.scope,
        expected_revision=curated.revision,
        expected_source_hash=curated.source_hash,
        expected_content_hash=curated.content_hash,
        cell_ids=curated.linked_cell_ids,
    )
    await advance_source_cell(store, source)
    async with brain_server(brain_service(store), engram_view_config) as host:
        async with brain_client(host, Permissions.BRAIN_READ) as client:
            with pytest.raises(PlatformServiceError, match="Engram View not found"):
                await client.get_engram_view_cells(request)
