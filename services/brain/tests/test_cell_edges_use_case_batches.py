"""CellEdge policy use-case tests independent of either database backend."""

from __future__ import annotations

from uuid import uuid4

import pytest
from contextunity.core.cell_edges import (
    CellEdgeFaultCode,
    CellEdgeReviewInput,
    CreateCellEdgesInput,
    ReviseCellEdgeMutation,
    ReviseCellEdgesInput,
    UuidCellEdgeEvidenceRef,
)
from services.brain.tests.cell_edge_use_case_support import (
    CellEdgeUseCaseStorageStub,
    create_request,
    fault_codes,
)

from contextunity.brain.cell_edges import (
    CellEdgeAuthority,
    CellEdgePolicySettings,
    CellEdgeUseCase,
)


@pytest.mark.asyncio
async def test_create_reports_every_invalid_evidence_item_in_the_rejected_batch() -> None:
    storage = CellEdgeUseCaseStorageStub(evidence_results=(False, True, False))
    use_case = CellEdgeUseCase(storage=storage, settings=CellEdgePolicySettings(enabled=True))
    refs = tuple(UuidCellEdgeEvidenceRef(kind="brain_cell", id=uuid4()) for _ in range(3))
    request = CreateCellEdgesInput(
        tenant_id="tenant-a",
        mutations=tuple(
            create_request().mutations[0].model_copy(update={"evidence_refs": (ref,)})
            for ref in refs
        ),
    )

    result = await use_case.create(
        authority=CellEdgeAuthority(tenant_id="tenant-a", principal_id="principal-a"),
        request=request,
    )

    assert fault_codes(result) == (
        CellEdgeFaultCode.INVALID_EVIDENCE_REF,
        CellEdgeFaultCode.BATCH_ABORTED,
        CellEdgeFaultCode.INVALID_EVIDENCE_REF,
    )
    assert len(storage.evidence_calls) == 3


@pytest.mark.asyncio
async def test_revise_reports_every_invalid_evidence_item_in_the_rejected_batch() -> None:
    storage = CellEdgeUseCaseStorageStub(evidence_results=(False, True, False))
    use_case = CellEdgeUseCase(storage=storage, settings=CellEdgePolicySettings(enabled=True))
    request = ReviseCellEdgesInput(
        tenant_id="tenant-a",
        mutations=tuple(
            ReviseCellEdgeMutation(
                command_id=uuid4(),
                edge_id=uuid4(),
                expected_revision_id=uuid4(),
                weight=0.5,
                evidence_refs=(UuidCellEdgeEvidenceRef(kind="brain_cell", id=uuid4()),),
                review=CellEdgeReviewInput(review_state="not_required"),
            )
            for _ in range(3)
        ),
    )

    result = await use_case.revise(
        authority=CellEdgeAuthority(tenant_id="tenant-a", principal_id="principal-a"),
        request=request,
    )

    assert fault_codes(result) == (
        CellEdgeFaultCode.INVALID_EVIDENCE_REF,
        CellEdgeFaultCode.BATCH_ABORTED,
        CellEdgeFaultCode.INVALID_EVIDENCE_REF,
    )
    assert len(storage.evidence_calls) == 3


@pytest.mark.asyncio
async def test_revise_rejects_invisible_edge_before_evidence_lookup() -> None:
    storage = CellEdgeUseCaseStorageStub(revision_targets_visible=(False,))
    use_case = CellEdgeUseCase(storage=storage, settings=CellEdgePolicySettings(enabled=True))
    request = ReviseCellEdgesInput(
        tenant_id="tenant-a",
        mutations=(
            ReviseCellEdgeMutation(
                command_id=uuid4(),
                edge_id=uuid4(),
                expected_revision_id=uuid4(),
                weight=0.5,
                evidence_refs=(UuidCellEdgeEvidenceRef(kind="brain_cell", id=uuid4()),),
                review=CellEdgeReviewInput(review_state="not_required"),
            ),
        ),
    )

    result = await use_case.revise(
        authority=CellEdgeAuthority(tenant_id="tenant-a", principal_id="principal-a"),
        request=request,
    )

    assert fault_codes(result) == (CellEdgeFaultCode.ENDPOINT_NOT_VISIBLE,)
    assert storage.revision_target_calls == 1
    assert storage.evidence_calls == []


@pytest.mark.asyncio
async def test_duplicate_batch_identities_return_typed_per_item_faults() -> None:
    storage = CellEdgeUseCaseStorageStub()
    use_case = CellEdgeUseCase(storage=storage, settings=CellEdgePolicySettings(enabled=True))
    first_create = create_request().mutations[0]
    create_result = await use_case.create(
        authority=CellEdgeAuthority(tenant_id="tenant-a", principal_id="principal-a"),
        request=CreateCellEdgesInput(
            tenant_id="tenant-a",
            mutations=(
                first_create,
                first_create.model_copy(update={"command_id": uuid4()}),
                create_request().mutations[0],
            ),
        ),
    )
    edge_id = uuid4()
    first_revise = ReviseCellEdgeMutation(
        command_id=uuid4(),
        edge_id=edge_id,
        expected_revision_id=uuid4(),
        weight=0.5,
        evidence_refs=(),
        review=CellEdgeReviewInput(review_state="not_required"),
    )
    revise_result = await use_case.revise(
        authority=CellEdgeAuthority(tenant_id="tenant-a", principal_id="principal-a"),
        request=ReviseCellEdgesInput(
            tenant_id="tenant-a",
            mutations=(
                first_revise,
                first_revise.model_copy(update={"command_id": uuid4()}),
                first_revise.model_copy(update={"command_id": uuid4(), "edge_id": uuid4()}),
            ),
        ),
    )

    expected = (
        CellEdgeFaultCode.DUPLICATE_MUTATION,
        CellEdgeFaultCode.DUPLICATE_MUTATION,
        CellEdgeFaultCode.BATCH_ABORTED,
    )
    assert fault_codes(create_result) == expected
    assert fault_codes(revise_result) == expected
    assert storage.evidence_calls == []


@pytest.mark.asyncio
async def test_duplicate_command_with_changed_bytes_returns_idempotency_conflict() -> None:
    storage = CellEdgeUseCaseStorageStub()
    use_case = CellEdgeUseCase(storage=storage, settings=CellEdgePolicySettings(enabled=True))
    command_id = uuid4()
    mutations = tuple(
        create_request().mutations[0].model_copy(update={"command_id": command_id})
        for _ in range(2)
    )

    result = await use_case.create(
        authority=CellEdgeAuthority(tenant_id="tenant-a", principal_id="principal-a"),
        request=CreateCellEdgesInput(tenant_id="tenant-a", mutations=mutations),
    )

    assert fault_codes(result) == (
        CellEdgeFaultCode.IDEMPOTENCY_CONFLICT,
        CellEdgeFaultCode.IDEMPOTENCY_CONFLICT,
    )
    assert storage.evidence_calls == []
