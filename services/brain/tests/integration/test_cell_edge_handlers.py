"""Canonical CellEdge public-surface regression tests."""

from __future__ import annotations

from uuid import uuid4

import pytest
from contextunity.core import contextunit_pb2
from contextunity.core.cell_edges import (
    CellEdgeBatchItem,
    CellEdgeBatchResult,
    CellEdgeFault,
    CellEdgeFaultCode,
    CellEdgeReviewInput,
    CellGraphTraversal,
    CellRelation,
    CreateCellEdgeMutation,
    CreateCellEdgesInput,
    ReviseCellEdgeMutation,
    ReviseCellEdgesInput,
    TraverseCellGraphInput,
    encode_create_cell_edges,
    encode_revise_cell_edges,
    encode_traverse_cell_graph,
)
from contextunity.core.permissions import Permissions
from contextunity.core.sdk.contextunit import ContextUnit
from contextunity.core.search_cells import SearchScope
from contextunity.core.tokens import ContextToken, ProjectBound

from contextunity.brain.service.handlers.cell_edges import CellEdgeHandlersMixin


class _AbortCalled(RuntimeError):
    def __init__(self, code: object, details: str) -> None:
        self.code = code
        self.details = details
        super().__init__(details)


class _GrpcContext:
    def __init__(self) -> None:
        self.trailing_metadata: tuple[tuple[str, str], ...] = ()

    def set_trailing_metadata(self, metadata: tuple[tuple[str, str], ...]) -> None:
        self.trailing_metadata = metadata

    async def abort(self, code: object, details: str) -> None:
        raise _AbortCalled(code, details)

    def set_code(self, _code: object) -> None:
        return None

    def set_details(self, _details: str) -> None:
        return None

    def invocation_metadata(self) -> tuple[tuple[str, str], ...]:
        return ()


def _create_request(*, tenant_id: str) -> contextunit_pb2.ContextUnit:
    payload = encode_create_cell_edges(
        CreateCellEdgesInput(
            tenant_id=tenant_id,
            mutations=(
                CreateCellEdgeMutation(
                    command_id=uuid4(),
                    source_cell_id=uuid4(),
                    target_cell_id=uuid4(),
                    relation=CellRelation.SUPPORTS,
                    weight=0.5,
                    evidence_refs=(),
                    review=CellEdgeReviewInput(review_state="not_required"),
                ),
            ),
        )
    )
    return ContextUnit(payload=payload).to_protobuf(contextunit_pb2)


def _traverse_request(*, tenant_id: str) -> contextunit_pb2.ContextUnit:
    payload = encode_traverse_cell_graph(
        TraverseCellGraphInput(
            tenant_id=tenant_id,
            scope=SearchScope(mode="tenant"),
            entrypoint_ids=(uuid4(),),
            max_hops=1,
            limit=1,
        )
    )
    return ContextUnit(payload=payload).to_protobuf(contextunit_pb2)


def _revise_request(*, tenant_id: str) -> contextunit_pb2.ContextUnit:
    payload = encode_revise_cell_edges(
        ReviseCellEdgesInput(
            tenant_id=tenant_id,
            mutations=(
                ReviseCellEdgeMutation(
                    command_id=uuid4(),
                    edge_id=uuid4(),
                    expected_revision_id=uuid4(),
                    weight=0.5,
                    evidence_refs=(),
                    review=CellEdgeReviewInput(review_state="not_required"),
                ),
            ),
        )
    )
    return ContextUnit(payload=payload).to_protobuf(contextunit_pb2)


@pytest.mark.asyncio
@pytest.mark.parametrize(
    "method_name",
    ("CreateCellEdges", "ReviseCellEdges", "TraverseCellGraph"),
)
async def test_cell_edge_rpc_maps_codec_failure_to_stable_domain_error(
    method_name: str,
) -> None:
    import grpc

    class _Service(CellEdgeHandlersMixin):
        def __init__(self) -> None:
            return None

    context = _GrpcContext()
    request = ContextUnit(payload={}).to_protobuf(contextunit_pb2)

    with pytest.raises(_AbortCalled) as error:
        await getattr(_Service(), method_name)(request, context)

    assert error.value.code is grpc.StatusCode.INVALID_ARGUMENT
    assert "BRAIN_VALIDATION_ERROR" in error.value.details
    assert ("error-code", "BRAIN_VALIDATION_ERROR") in context.trailing_metadata


@pytest.mark.asyncio
async def test_create_cell_edges_rejects_tenant_spoof_before_use_case(monkeypatch) -> None:
    import grpc

    from contextunity.brain.service.handlers import cell_edges

    class _ForbiddenUseCase:
        async def create(self, **_kwargs: object) -> CellEdgeBatchResult:
            raise AssertionError("use case must not be called for denied tenant")

    class _Service(CellEdgeHandlersMixin):
        def __init__(self) -> None:
            self.cell_edge_use_case = _ForbiddenUseCase()

    token = ContextToken(
        token_id="tenant-a-only",
        permissions=(Permissions.BRAIN_WRITE,),
        allowed_tenants=("tenant-a",),
    )
    monkeypatch.setattr(cell_edges, "extract_token_from_context", lambda _context: token)

    with pytest.raises(_AbortCalled) as error:
        await _Service().CreateCellEdges(_create_request(tenant_id="tenant-b"), _GrpcContext())

    assert error.value.code is grpc.StatusCode.PERMISSION_DENIED


@pytest.mark.asyncio
async def test_revise_cell_edges_rejects_tenant_spoof_before_use_case(monkeypatch) -> None:
    import grpc

    from contextunity.brain.service.handlers import cell_edges

    class _ForbiddenUseCase:
        async def revise(self, **_kwargs: object) -> CellEdgeBatchResult:
            raise AssertionError("use case must not be called for denied tenant")

    class _Service(CellEdgeHandlersMixin):
        def __init__(self) -> None:
            self.cell_edge_use_case = _ForbiddenUseCase()

    token = ContextToken(
        token_id="tenant-a-only",
        permissions=(Permissions.BRAIN_WRITE,),
        allowed_tenants=("tenant-a",),
    )
    monkeypatch.setattr(cell_edges, "extract_token_from_context", lambda _context: token)

    with pytest.raises(_AbortCalled) as error:
        await _Service().ReviseCellEdges(_revise_request(tenant_id="tenant-b"), _GrpcContext())

    assert error.value.code is grpc.StatusCode.PERMISSION_DENIED


@pytest.mark.asyncio
async def test_traverse_cell_graph_rejects_tenant_spoof_before_use_case(monkeypatch) -> None:
    import grpc

    from contextunity.brain.service.handlers import cell_edges

    class _ForbiddenUseCase:
        async def traverse(self, **_kwargs: object) -> CellGraphTraversal:
            raise AssertionError("use case must not be called for denied tenant")

    class _Service(CellEdgeHandlersMixin):
        def __init__(self) -> None:
            self.cell_edge_use_case = _ForbiddenUseCase()

    token = ContextToken(
        token_id="tenant-a-only",
        permissions=(Permissions.BRAIN_READ,),
        allowed_tenants=("tenant-a",),
    )
    monkeypatch.setattr(cell_edges, "extract_token_from_context", lambda _context: token)

    with pytest.raises(_AbortCalled) as error:
        await _Service().TraverseCellGraph(_traverse_request(tenant_id="tenant-b"), _GrpcContext())

    assert error.value.code is grpc.StatusCode.PERMISSION_DENIED


@pytest.mark.asyncio
async def test_create_cell_edges_passes_project_bound_authority_to_use_case(monkeypatch) -> None:
    from contextunity.brain.service.handlers import cell_edges

    captured: list[object] = []

    class _UseCase:
        async def create(self, *, authority: object, request: object) -> CellEdgeBatchResult:
            captured.append(authority)
            return CellEdgeBatchResult(
                decision="rejected",
                items=(
                    CellEdgeBatchItem(
                        input_index=0,
                        status="rejected",
                        fault=CellEdgeFault(code=CellEdgeFaultCode.INVALID_EVIDENCE_REF),
                    ),
                ),
            )

    class _Service(CellEdgeHandlersMixin):
        def __init__(self) -> None:
            self.cell_edge_use_case = _UseCase()

        async def _report_rejected_mutations(self, **_kwargs: object) -> None:
            return None

    token = ContextToken(
        token_id="project-bound",
        project_binding=ProjectBound("project-a"),
        permissions=(Permissions.BRAIN_WRITE,),
        allowed_tenants=("tenant-a",),
    )
    monkeypatch.setattr(cell_edges, "extract_token_from_context", lambda _context: token)

    _ = await _Service().CreateCellEdges(_create_request(tenant_id="tenant-a"), _GrpcContext())

    assert len(captured) == 1
    assert getattr(captured[0], "project_id") == "project-a"


@pytest.mark.asyncio
async def test_revise_cell_edges_passes_project_bound_authority_to_use_case(monkeypatch) -> None:
    from contextunity.brain.service.handlers import cell_edges

    captured: list[object] = []

    class _UseCase:
        async def revise(self, *, authority: object, request: object) -> CellEdgeBatchResult:
            captured.append(authority)
            return CellEdgeBatchResult(
                decision="rejected",
                items=(
                    CellEdgeBatchItem(
                        input_index=0,
                        status="rejected",
                        fault=CellEdgeFault(code=CellEdgeFaultCode.REVISION_CONFLICT),
                    ),
                ),
            )

    class _Service(CellEdgeHandlersMixin):
        def __init__(self) -> None:
            self.cell_edge_use_case = _UseCase()

        async def _report_rejected_mutations(self, **_kwargs: object) -> None:
            return None

    token = ContextToken(
        token_id="project-bound",
        project_binding=ProjectBound("project-a"),
        permissions=(Permissions.BRAIN_WRITE,),
        allowed_tenants=("tenant-a",),
    )
    monkeypatch.setattr(cell_edges, "extract_token_from_context", lambda _context: token)

    _ = await _Service().ReviseCellEdges(_revise_request(tenant_id="tenant-a"), _GrpcContext())

    assert len(captured) == 1
    assert getattr(captured[0], "project_id") == "project-a"
