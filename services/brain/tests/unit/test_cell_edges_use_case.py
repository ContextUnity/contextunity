"""CellEdge policy use-case tests independent of either database backend."""

from __future__ import annotations

from uuid import UUID, uuid4

import pytest
from contextunity.core.cell_edges import (
    CellEdgeFaultCode,
    CellEdgeReviewInput,
    CellRelation,
    CreateCellEdgeMutation,
    CreateCellEdgesInput,
    ReviseCellEdgeMutation,
    ReviseCellEdgesInput,
    TraverseCellGraphInput,
    UuidCellEdgeEvidenceRef,
)
from contextunity.core.exceptions import ContextUnityError
from contextunity.core.grpc_errors import get_grpc_status_code
from contextunity.core.search_cells import SearchScope

from contextunity.brain.cell_edges import (
    CellEdgeAuthority,
    CellEdgePolicySettings,
    CellEdgeUseCase,
    DocumentGraphCellEdgeAuthority,
)
from contextunity.brain.core.exceptions import (
    BrainStorageError,
    CellEdgeRevisionConflictError,
    CellEdgeUnavailableError,
)
from contextunity.brain.search_cells import AuthorizedSearchScope

from .cell_edge_use_case_support import _request, _Storage


def test_cell_edge_policy_exception_uses_contextunity_hierarchy() -> None:
    assert issubclass(CellEdgeUnavailableError, ContextUnityError)
    assert CellEdgeUnavailableError.code == "BRAIN_CELL_EDGES_UNAVAILABLE"
    assert get_grpc_status_code(CellEdgeUnavailableError()).name == "FAILED_PRECONDITION"
    assert get_grpc_status_code(BrainStorageError()).name == "UNAVAILABLE"
    assert BrainStorageError.retryable is True
    assert issubclass(CellEdgeRevisionConflictError, ContextUnityError)
    assert CellEdgeRevisionConflictError.code == "BRAIN_CELL_EDGE_REVISION_CONFLICT"


@pytest.mark.asyncio
async def test_gate_off_rejects_without_touching_storage() -> None:
    storage = _Storage()
    use_case = CellEdgeUseCase(storage=storage, settings=CellEdgePolicySettings(enabled=False))

    result = await use_case.create(
        authority=CellEdgeAuthority(tenant_id="tenant-a", principal_id="principal-a"),
        request=_request(),
    )

    assert result.decision == "rejected"
    assert result.items[0].fault is not None
    assert result.items[0].fault.code.value == "unavailable"
    assert storage.create_calls == 0


@pytest.mark.asyncio
async def test_gate_off_rejects_revise_and_traverse() -> None:
    storage = _Storage()
    use_case = CellEdgeUseCase(storage=storage, settings=CellEdgePolicySettings(enabled=False))
    authority = CellEdgeAuthority(tenant_id="tenant-a", principal_id="principal-a")
    revise = ReviseCellEdgesInput(
        tenant_id="tenant-a",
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

    revised = await use_case.revise(authority=authority, request=revise)
    assert revised.decision == "rejected"
    assert revised.items[0].fault is not None
    assert revised.items[0].fault.code is CellEdgeFaultCode.UNAVAILABLE

    with pytest.raises(CellEdgeUnavailableError):
        await use_case.traverse(
            authority=authority,
            authorized_scope=AuthorizedSearchScope(
                tenant_id="tenant-a",
                principal_id="principal-a",
                user_id=None,
                effective_permissions=(),
                scope=SearchScope(mode="tenant"),
            ),
            request=TraverseCellGraphInput(
                tenant_id="tenant-a",
                scope=SearchScope(mode="tenant"),
                entrypoint_ids=(uuid4(),),
                max_hops=1,
                limit=1,
            ),
        )


@pytest.mark.asyncio
async def test_invalid_evidence_is_non_oracular_and_aborts_the_batch() -> None:
    storage = _Storage(evidence_valid=False)
    use_case = CellEdgeUseCase(storage=storage, settings=CellEdgePolicySettings(enabled=True))
    request = _request().model_copy(
        update={
            "mutations": (
                _request()
                .mutations[0]
                .model_copy(
                    update={"evidence_refs": ({"kind": "brain_cell", "id": str(uuid4())},)}
                ),
            )
        }
    )

    result = await use_case.create(
        authority=CellEdgeAuthority(tenant_id="tenant-a", principal_id="principal-a"),
        request=CreateCellEdgesInput.model_validate(request),
    )

    assert result.decision == "rejected"
    assert result.items[0].fault is not None
    assert result.items[0].fault.code.value == "invalid_evidence_ref"
    assert storage.create_calls == 0


@pytest.mark.asyncio
async def test_invisible_endpoint_rejects_before_evidence_lookup() -> None:
    storage = _Storage(evidence_valid=False, endpoints_visible=(False,))
    use_case = CellEdgeUseCase(storage=storage, settings=CellEdgePolicySettings(enabled=True))
    evidence_ref = UuidCellEdgeEvidenceRef(kind="brain_cell", id=uuid4())
    request = CreateCellEdgesInput(
        tenant_id="tenant-a",
        mutations=(_request().mutations[0].model_copy(update={"evidence_refs": (evidence_ref,)}),),
    )

    result = await use_case.create(
        authority=CellEdgeAuthority(tenant_id="tenant-a", principal_id="principal-a"),
        request=request,
    )

    assert result.decision == "rejected"
    assert result.items[0].fault is not None
    assert result.items[0].fault.code is CellEdgeFaultCode.ENDPOINT_NOT_VISIBLE
    assert storage.evidence_calls == []
    assert storage.create_calls == 0


@pytest.mark.asyncio
async def test_evidence_backend_outage_returns_typed_batch_fault() -> None:
    class _UnavailableStorage(_Storage):
        async def validate_cell_edge_evidence(self, **_kwargs: object) -> bool:
            raise BrainStorageError("evidence backend unavailable")

    storage = _UnavailableStorage()
    use_case = CellEdgeUseCase(storage=storage, settings=CellEdgePolicySettings(enabled=True))
    evidence_ref = UuidCellEdgeEvidenceRef(kind="brain_cell", id=uuid4())
    request = CreateCellEdgesInput(
        tenant_id="tenant-a",
        mutations=(_request().mutations[0].model_copy(update={"evidence_refs": (evidence_ref,)}),),
    )

    result = await use_case.create(
        authority=CellEdgeAuthority(tenant_id="tenant-a", principal_id="principal-a"),
        request=request,
    )

    assert result.decision == "rejected"
    assert result.items[0].fault is not None
    assert result.items[0].fault.code is CellEdgeFaultCode.BACKEND_UNAVAILABLE
    assert storage.create_calls == 0


@pytest.mark.asyncio
async def test_evidence_gate_uses_user_visibility_and_validates_review_ref() -> None:
    storage = _Storage()
    use_case = CellEdgeUseCase(storage=storage, settings=CellEdgePolicySettings(enabled=True))
    evidence_ref = UuidCellEdgeEvidenceRef(kind="brain_cell", id=uuid4())
    review_ref = UuidCellEdgeEvidenceRef(kind="execution_trace", id=uuid4())
    request = CreateCellEdgesInput(
        tenant_id="tenant-a",
        mutations=(
            CreateCellEdgeMutation(
                command_id=uuid4(),
                source_cell_id=uuid4(),
                target_cell_id=uuid4(),
                relation=CellRelation.SUPPORTS,
                weight=0.5,
                evidence_refs=(evidence_ref,),
                review=CellEdgeReviewInput(review_state="reviewed", review_ref=review_ref),
            ),
        ),
    )

    assert (
        await use_case.validate_create(
            authority=CellEdgeAuthority(
                tenant_id="tenant-a", principal_id="principal-a", user_id="user-a"
            ),
            request=request,
        )
        is None
    )
    assert storage.evidence_calls == [
        {
            "tenant_id": "tenant-a",
            "user_id": "user-a",
            "project_id": None,
            "refs": (evidence_ref, review_ref),
        }
    ]


@pytest.mark.asyncio
async def test_document_graph_create_bypasses_config_but_rejects_noncanonical_relation() -> None:
    storage = _Storage()
    use_case = CellEdgeUseCase(storage=storage, settings=CellEdgePolicySettings(enabled=False))

    result = await use_case.create_in_transaction_for_document_graph(
        transaction=object(),
        authority=DocumentGraphCellEdgeAuthority(
            tenant_id="tenant-a",
            principal_id=(
                "document-graph-source-owner:11111111-1111-4111-8111-111111111111:"
                "22222222-2222-4222-8222-222222222222"
            ),
            user_id="user-a",
            source_id=UUID("11111111-1111-4111-8111-111111111111"),
            source_revision_id=UUID("22222222-2222-4222-8222-222222222222"),
            source_scope_path="documents.private",
            source_visibility="user",
            cell_visibility="private",
            snapshot_digest="0" * 64,
        ),
        request=_request(),
    )

    assert result.decision == "rejected"
    assert result.items[0].fault is not None
    assert result.items[0].fault.code is CellEdgeFaultCode.INVALID_RELATION
    assert storage.transaction_create_calls == 0


@pytest.mark.asyncio
async def test_document_graph_create_rejects_generic_authority() -> None:
    storage = _Storage()
    use_case = CellEdgeUseCase(storage=storage, settings=CellEdgePolicySettings(enabled=False))

    result = await use_case.create_in_transaction_for_document_graph(
        transaction=object(),
        authority=CellEdgeAuthority(tenant_id="tenant-a", principal_id="user-a", user_id="user-a"),
        request=_request(),
    )

    assert result.decision == "rejected"
    assert result.items[0].fault is not None
    assert result.items[0].fault.code is CellEdgeFaultCode.PERMISSION_DENIED
    assert storage.transaction_create_calls == 0
