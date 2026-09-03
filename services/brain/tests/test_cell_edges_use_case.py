"""CellEdge policy use-case tests independent of either database backend."""

from __future__ import annotations

import sqlite3
from pathlib import Path
from uuid import UUID, uuid4

import pytest
from contextunity.core.cell_edges import (
    CellEdgeEvidenceRef,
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
from pydantic import ValidationError
from services.brain.tests.cell_edge_use_case_support import (
    CellEdgeUseCaseStorageStub,
    EvidenceValidationCall,
    create_request,
)

from contextunity.brain._cell_edge_contracts import PreparedDocumentGraphCellEdgeCommand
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
from contextunity.brain.graph_enrichment._models import (
    DerivedDocumentGraphCellReceipt,
    DerivedDocumentGraphCellReceiptItem,
)
from contextunity.brain.search_cells import AuthorizedSearchScope
from contextunity.brain.storage.sqlite.store import SqliteBrainStore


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
    storage = CellEdgeUseCaseStorageStub()
    use_case = CellEdgeUseCase(storage=storage, settings=CellEdgePolicySettings(enabled=False))

    result = await use_case.create(
        authority=CellEdgeAuthority(tenant_id="tenant-a", principal_id="principal-a"),
        request=create_request(),
    )

    assert result.decision == "rejected"
    assert result.items[0].fault is not None
    assert result.items[0].fault.code.value == "unavailable"
    assert storage.create_calls == 0


@pytest.mark.asyncio
async def test_gate_off_rejects_revise_and_traverse() -> None:
    storage = CellEdgeUseCaseStorageStub()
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
    storage = CellEdgeUseCaseStorageStub(evidence_valid=False)
    use_case = CellEdgeUseCase(storage=storage, settings=CellEdgePolicySettings(enabled=True))
    request = create_request().model_copy(
        update={
            "mutations": (
                create_request()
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
    storage = CellEdgeUseCaseStorageStub(evidence_valid=False, endpoints_visible=(False,))
    use_case = CellEdgeUseCase(storage=storage, settings=CellEdgePolicySettings(enabled=True))
    evidence_ref = UuidCellEdgeEvidenceRef(kind="brain_cell", id=uuid4())
    request = CreateCellEdgesInput(
        tenant_id="tenant-a",
        mutations=(
            create_request().mutations[0].model_copy(update={"evidence_refs": (evidence_ref,)}),
        ),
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
    class UnavailableStorage(CellEdgeUseCaseStorageStub):
        async def validate_cell_edge_evidence(
            self,
            *,
            tenant_id: str,
            user_id: str | None,
            project_id: str | None,
            refs: tuple[CellEdgeEvidenceRef, ...],
        ) -> bool:
            raise BrainStorageError("evidence backend unavailable")

    storage = UnavailableStorage()
    use_case = CellEdgeUseCase(storage=storage, settings=CellEdgePolicySettings(enabled=True))
    evidence_ref = UuidCellEdgeEvidenceRef(kind="brain_cell", id=uuid4())
    request = CreateCellEdgesInput(
        tenant_id="tenant-a",
        mutations=(
            create_request().mutations[0].model_copy(update={"evidence_refs": (evidence_ref,)}),
        ),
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
    storage = CellEdgeUseCaseStorageStub()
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
        EvidenceValidationCall(
            tenant_id="tenant-a",
            user_id="user-a",
            project_id=None,
            refs=(evidence_ref, review_ref),
        )
    ]


def _document_graph_authority() -> DocumentGraphCellEdgeAuthority:
    source_id = UUID("11111111-1111-4111-8111-111111111111")
    source_revision_id = UUID("22222222-2222-4222-8222-222222222222")
    return DocumentGraphCellEdgeAuthority(
        tenant_id="tenant-a",
        principal_id=f"document-graph-source-owner:{source_id}:{source_revision_id}",
        user_id="user-a",
        source_id=source_id,
        source_revision_id=source_revision_id,
        source_scope_path="documents.private",
        source_visibility="user",
        cell_visibility="private",
        snapshot_digest="0" * 64,
    )


def _document_graph_request() -> CreateCellEdgesInput:
    return CreateCellEdgesInput(
        tenant_id="tenant-a",
        mutations=(
            CreateCellEdgeMutation(
                command_id=uuid4(),
                source_cell_id=uuid4(),
                target_cell_id=uuid4(),
                relation=CellRelation.RELATED_TO,
                weight=1.0,
                evidence_refs=(UuidCellEdgeEvidenceRef(kind="brain_cell", id=uuid4()),),
                review=CellEdgeReviewInput(review_state="not_required"),
            ),
        ),
    )


def _prepared_document_graph_command() -> tuple[
    PreparedDocumentGraphCellEdgeCommand,
    DocumentGraphCellEdgeAuthority,
    CreateCellEdgesInput,
]:
    authority = _document_graph_authority()
    request = _document_graph_request()
    prepared = CellEdgeUseCase(
        storage=CellEdgeUseCaseStorageStub(), settings=CellEdgePolicySettings(enabled=False)
    ).prepare_document_graph_create(authority=authority, request=request)
    return prepared, authority, request


def test_document_graph_preflight_bypasses_config_but_rejects_noncanonical_relation() -> None:
    use_case = CellEdgeUseCase(
        storage=CellEdgeUseCaseStorageStub(), settings=CellEdgePolicySettings(enabled=False)
    )

    with pytest.raises(CellEdgeUnavailableError, match="not canonical"):
        use_case.prepare_document_graph_create(
            authority=_document_graph_authority(),
            request=create_request(),
        )


def test_document_graph_preflight_rejects_generic_authority() -> None:
    use_case = CellEdgeUseCase(
        storage=CellEdgeUseCaseStorageStub(), settings=CellEdgePolicySettings(enabled=False)
    )

    with pytest.raises(CellEdgeUnavailableError, match="not canonical"):
        use_case.prepare_document_graph_create(
            authority=CellEdgeAuthority(
                tenant_id="tenant-a", principal_id="user-a", user_id="user-a"
            ),
            request=_document_graph_request(),
        )


def test_document_graph_preflight_deeply_freezes_authority_and_mutations() -> None:
    prepared, authority, request = _prepared_document_graph_command()
    assert prepared.authority is not authority

    request.mutations[0].weight = 0.5
    materialized = prepared.request
    materialized.mutations[0].weight = 0.5

    assert prepared.request.mutations[0].weight == 1.0
    with pytest.raises(ValidationError, match="frozen"):
        prepared.authority.user_id = "other-user"
    with pytest.raises(ValidationError, match="frozen"):
        prepared.mutations[0].weight = 0.5


@pytest.mark.asyncio
@pytest.mark.parametrize("shape", ("missing", "extra", "foreign"))
async def test_document_graph_prepared_receipt_requires_exact_endpoint_ids(
    tmp_path: Path,
    shape: str,
) -> None:
    prepared, _, _ = _prepared_document_graph_command()
    mutation = prepared.mutations[0]
    receipt_ids = [mutation.source_cell_id, mutation.target_cell_id]
    if shape == "missing":
        receipt_ids.pop()
    elif shape == "extra":
        receipt_ids.append(uuid4())
    else:
        receipt_ids[-1] = uuid4()
    receipt = DerivedDocumentGraphCellReceipt(
        tenant_id=prepared.authority.tenant_id,
        source_id=prepared.authority.source_id,
        source_revision_id=prepared.authority.source_revision_id,
        cells=tuple(
            DerivedDocumentGraphCellReceiptItem(
                cell_id=cell_id,
                record_key=f"record-{index}",
                content_hash="0" * 64,
            )
            for index, cell_id in enumerate(receipt_ids)
        ),
    )
    store = SqliteBrainStore(db_path=str(tmp_path / "brain.sqlite3"))
    with sqlite3.connect(tmp_path / "brain.sqlite3") as connection:
        result = await store.create_prepared_document_graph_cell_edges_in_transaction(
            transaction=connection,
            prepared=prepared,
            receipt=receipt,
        )

    assert result.decision == "rejected"
    assert result.items[0].fault is not None
    assert result.items[0].fault.code is CellEdgeFaultCode.ENDPOINT_NOT_VISIBLE
