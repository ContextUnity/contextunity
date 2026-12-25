"""Real grpc.aio coverage for the public Engram View read surface."""

from __future__ import annotations

from unittest.mock import AsyncMock
from uuid import uuid4

import grpc
import pytest
from contextunity.brain.core.config.main import EngramsConfig, EngramViewConfig
from contextunity.core import ContextUnit, contextunit_pb2
from contextunity.core.cell_edges import CellEdgeRevisionRef
from contextunity.core.engram_view import (
    EngramViewRequest,
    ExpandEngramViewRequest,
    FocusEngramViewRequest,
    GetEngramViewCellsRequest,
)
from contextunity.core.engrams import EngramCommand, EngramEvidenceUuidRef, EngramKind, EngramRecord
from contextunity.core.exceptions import PlatformServiceError
from contextunity.core.permissions import Permissions

from services.brain.tests.engram_evidence_test_support import (
    advance_source_cell,
    create_edge,
    engram_command,
    source_cell,
    source_cell_id,
)
from tests.integration.brain.engram_test_support import brain_service, engram_verified_subject
from tests.integration_inproc.brain.harness import BrainHarness

pytestmark = [pytest.mark.integration, pytest.mark.inproc]

_PROJECT = "platform"
_READ = (Permissions.BRAIN_READ,)


def _harness() -> BrainHarness:
    return BrainHarness(engrams=EngramsConfig(enabled=True), engram_view=EngramViewConfig(enabled=True))


async def _curate(harness: BrainHarness, command: EngramCommand) -> EngramRecord:
    async with harness.client(role="curator", project_id=_PROJECT) as client:
        return await client.curate_engram(command)


async def _curated_engram(harness: BrainHarness) -> EngramRecord:
    return await _curate(harness, engram_command(await source_cell_id(harness.storage)))


def _view_request(curated: EngramRecord) -> EngramViewRequest:
    return EngramViewRequest(
        engram_id=curated.engram_id,
        scope=curated.provenance.scope,
        expected_revision=curated.revision,
        expected_source_hash=curated.source_hash,
        expected_content_hash=curated.content_hash,
    )


async def test_get_focus_expand_and_cells_roundtrip_over_real_grpc(monkeypatch: pytest.MonkeyPatch) -> None:
    async with _harness() as harness:
        curated = await _curated_engram(harness)
        request = _view_request(curated)
        pins = request.model_dump()
        scoped_reader = AsyncMock(wraps=harness.storage.get_cell)
        monkeypatch.setattr(harness.storage, "get_cell", scoped_reader)
        async with harness.client(permissions=_READ, project_id=_PROJECT) as client:
            fetched = await client.get_engram_view(request)
            assert fetched is not None
            focused = await client.focus_engram_view(FocusEngramViewRequest(**pins, line_id=fetched.lines[0].line_id))
            expanded = await client.expand_engram_view(
                ExpandEngramViewRequest(**pins, reference=curated.evidence_refs[0])
            )
            cells = await client.get_engram_view_cells(
                GetEngramViewCellsRequest(**pins, cell_ids=curated.linked_cell_ids)
            )
        canonical_cell = await harness.storage.get_cell(
            tenant_id="tenant-a", cell_id=str(curated.linked_cell_ids[0]), user_id="user-a"
        )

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


async def test_expand_reads_the_requested_current_canonical_source() -> None:
    """The public expansion seam never substitutes the first stored section."""
    async with _harness() as harness:
        cell_ids = (await source_cell_id(harness.storage), await source_cell_id(harness.storage))
        references = tuple(EngramEvidenceUuidRef(kind="brain_cell", id=cell_id) for cell_id in cell_ids)
        curated = await _curate(
            harness,
            engram_command(cell_ids[0]).model_copy(update={"linked_cell_ids": cell_ids, "evidence_refs": references}),
        )
        second_reference = EngramEvidenceUuidRef(kind="brain_cell", id=curated.linked_cell_ids[1])
        request = _view_request(curated)
        async with harness.client(permissions=_READ, project_id=_PROJECT) as client:
            fetched = await client.get_engram_view(request)
            expanded = await client.expand_engram_view(
                ExpandEngramViewRequest(**request.model_dump(), reference=second_reference)
            )

    assert fetched is not None
    assert expanded.reference == second_reference
    assert expanded.source.kind == "brain_cell"
    assert expanded.source.cell_id == curated.linked_cell_ids[1]


async def _curate_edge_backed_engram(harness: BrainHarness) -> tuple[EngramRecord, CellEdgeRevisionRef]:
    """Curate one Engram whose only evidence is a current CellEdge revision."""
    store = harness.storage
    source = await source_cell(store, user_id=None, visibility="tenant")
    target = await source_cell(store, user_id=None, visibility="tenant")
    edge = await create_edge(store, tenant_id="tenant-a", source_cell_id=source.cell_id, target_cell_id=target.cell_id)
    curated = await brain_service(store).engram_curator.curate_engram_candidate(
        subject=engram_verified_subject(),
        tenant_id="tenant-a",
        user_id="user-a",
        project_id=_PROJECT,
        command=EngramCommand(
            operation_id=uuid4(),
            markdown="# Exact CellEdge source",
            kind=EngramKind.TOPOLOGY,
            linked_cell_ids=(source.cell_id,),
            evidence_refs=(edge.evidence_ref(),),
            submitted_confidence=0.5,
        ),
    )
    return curated, edge.evidence_ref()


async def test_expand_reads_only_the_exact_current_canonical_celledge(monkeypatch: pytest.MonkeyPatch) -> None:
    """A closed CellEdge ref materializes its exact current canonical revision."""
    async with _harness() as harness:
        curated, edge_ref = await _curate_edge_backed_engram(harness)
        request = _view_request(curated)
        pins = request.model_dump()
        scoped_reader = AsyncMock(wraps=harness.storage.get_cell_edge_revision)
        monkeypatch.setattr(harness.storage, "get_cell_edge_revision", scoped_reader)
        async with harness.client(permissions=_READ, project_id=_PROJECT) as client:
            expanded = await client.expand_engram_view(ExpandEngramViewRequest(**pins, reference=edge_ref))
            forged_ref = edge_ref.model_copy(update={"content_hash": "0" * 64})
            with pytest.raises(PlatformServiceError, match="Engram View source not found"):
                await client.expand_engram_view(ExpandEngramViewRequest(**pins, reference=forged_ref))

    assert expanded.source.kind == "cell_edge_revision"
    assert expanded.source.content_hash == edge_ref.content_hash
    assert expanded.source.edge.revision_id == edge_ref.revision_id
    await_args = scoped_reader.await_args
    assert await_args is not None
    assert await_args.kwargs["project_id"] == "platform"
    assert await_args.kwargs["scope"] == request.scope


async def test_view_request_rejects_missing_parent_pins() -> None:
    async with _harness() as harness, harness.stub() as stub:
        curated = await _curated_engram(harness)
        reader = harness.token(permissions=_READ, project_id=_PROJECT)
        with pytest.raises(grpc.aio.AioRpcError) as error:
            await stub.GetEngramView(
                ContextUnit(payload={"engram_id": str(curated.engram_id)}).to_protobuf(contextunit_pb2),
                metadata=harness.metadata(reader),
            )
        async with harness.client(permissions=_READ, project_id=_PROJECT) as owner:
            assert await owner.get_engram_view(_view_request(curated)) is not None
    assert error.value.code() == grpc.StatusCode.INVALID_ARGUMENT
    assert error.value.details() == "[BRAIN_VALIDATION_ERROR] GetEngramView requires complete parent pins"


async def test_view_request_rejects_foreign_unavailable_and_unauthorized_views() -> None:
    async with _harness() as harness:
        request = _view_request(await _curated_engram(harness))
        pins = request.model_dump()
        async with harness.client(permissions=_READ, project_id=_PROJECT, user_id="other-user") as foreign:
            assert await foreign.get_engram_view(request) is None
        async with harness.client(permissions=_READ, project_id=_PROJECT) as client:
            with pytest.raises(PlatformServiceError, match="Engram View cell source not found"):
                await client.get_engram_view_cells(GetEngramViewCellsRequest(**pins, cell_ids=(uuid4(),)))
        async with harness.client(permissions=(), project_id=_PROJECT) as denied:
            with pytest.raises(PlatformServiceError, match="PERMISSION_DENIED"):
                await denied.focus_engram_view(FocusEngramViewRequest(**pins, line_id="summary"))


async def test_view_cells_fail_closed_after_canonical_source_lifecycle_mutation() -> None:
    """A persisted projection row cannot survive its canonical source lifecycle advance."""
    async with _harness() as harness:
        source = await source_cell(harness.storage)
        curated = await _curate(harness, engram_command(source.cell_id))
        request = GetEngramViewCellsRequest(**_view_request(curated).model_dump(), cell_ids=curated.linked_cell_ids)
        await advance_source_cell(harness.storage, source)
        async with harness.client(permissions=_READ, project_id=_PROJECT) as client:
            with pytest.raises(PlatformServiceError, match="Engram View not found"):
                await client.get_engram_view_cells(request)
