"""Closed UniversalDebugBus contract tests.

The UDB lifecycle is implemented in Brain, but these shared models freeze the
cross-service occurrence/recovery boundary before an SDK or storage adapter is
added.
"""

from __future__ import annotations

from datetime import UTC, datetime
from uuid import uuid4

import pytest
from contextunity.core.udb import (
    DebugCase,
    ErrorEvidencePolicyV1,
    FaultOccurrence,
    RecoveryEvidence,
    UdbComparisonKey,
    UdbOperationKind,
    udb_fingerprint,
)
from pydantic import ValidationError


def _comparison_key(
    *,
    tenant_id: str = "acme",
    operation_kind: UdbOperationKind = "brain_search",
) -> UdbComparisonKey:
    return UdbComparisonKey(
        tenant_id=tenant_id,
        operation_kind=operation_kind,
        subject_ref="cell:ab12",
        effect_ref=None,
        capability_class="brain:search",
    )


def _occurrence(
    *,
    tenant_id: str = "acme",
    operation_kind: UdbOperationKind = "brain_search",
    comparison_key: UdbComparisonKey | None = None,
) -> FaultOccurrence:
    key = (
        comparison_key
        if comparison_key is not None
        else _comparison_key(
            tenant_id=tenant_id,
            operation_kind=operation_kind,
        )
    )
    return FaultOccurrence(
        occurrence_id=uuid4(),
        tenant_id=tenant_id,
        producer_id="router:node-a",
        idempotency_key="run-1:brain-search:1",
        fingerprint_version="contextunity.udb-fingerprint/v1",
        fingerprint=udb_fingerprint(fault_code="brain.search.unavailable", comparison_key=key),
        fault_class="upstream_fault",
        operation_kind=operation_kind,
        fault_code="brain.search.unavailable",
        comparison_key=key,
        trace_id=uuid4(),
        graph_run_id=uuid4(),
        node_id="retrieve",
    )


def test_fault_occurrence_rejects_raw_content_in_evidence_refs_or_identity() -> None:
    with pytest.raises(ValidationError, match="subject_ref"):
        UdbComparisonKey(
            tenant_id="acme",
            operation_kind="brain_search",
            subject_ref="raw user prompt with spaces",
            capability_class="brain:search",
        )
    with pytest.raises(ValidationError, match="effect_ref"):
        UdbComparisonKey(
            tenant_id="acme",
            operation_kind="brain_search",
            subject_ref="cell:ab12",
            effect_ref="raw user prompt with spaces",
            capability_class="brain:search",
        )
    with pytest.raises(ValidationError, match="idempotency_key"):
        FaultOccurrence.model_validate(
            {
                **_occurrence().model_dump(mode="json"),
                "idempotency_key": "raw user prompt with spaces",
            }
        )


def test_fault_occurrence_rejects_cross_tenant_comparison_key() -> None:
    occurrence = _occurrence()
    policy = ErrorEvidencePolicyV1()
    digest = udb_fingerprint(
        fault_code=occurrence.fault_code,
        comparison_key=occurrence.comparison_key,
    )

    assert occurrence.fingerprint == digest
    assert occurrence.tenant_id == occurrence.comparison_key.tenant_id
    assert occurrence.operation_kind == occurrence.comparison_key.operation_kind
    assert policy.is_comparable(occurrence.comparison_key, _comparison_key()) is True
    assert (
        policy.is_comparable(
            occurrence.comparison_key,
            _comparison_key(tenant_id="other-tenant"),
        )
        is False
    )

    with pytest.raises(ValidationError, match="Extra inputs are not permitted"):
        FaultOccurrence.model_validate(
            {
                **occurrence.model_dump(mode="json"),
                "raw_exception": "database password=secret",
            }
        )
    with pytest.raises(ValidationError, match="comparison_key tenant_id"):
        FaultOccurrence.model_validate(
            {
                **occurrence.model_dump(mode="json"),
                "comparison_key": _comparison_key(tenant_id="other-tenant").model_dump(mode="json"),
            }
        )
    with pytest.raises(ValidationError, match="comparison_key operation_kind"):
        FaultOccurrence.model_validate(
            {
                **occurrence.model_dump(mode="json"),
                "operation_kind": "brain_read",
            }
        )


def test_debug_case_and_mutation_contracts_are_revision_bound() -> None:
    occurrence = _occurrence()
    policy = ErrorEvidencePolicyV1()
    case = DebugCase(
        case_id=uuid4(),
        tenant_id=occurrence.tenant_id,
        fingerprint_version=occurrence.fingerprint_version,
        fingerprint=occurrence.fingerprint,
        fault_class=occurrence.fault_class,
        operation_kind=occurrence.operation_kind,
        policy_version="contextunity.error-evidence/v1",
        comparison_key=occurrence.comparison_key,
        state="open",
        fault_count=2,
        success_count=1,
        q_error=policy.q_error(fault_count=2, success_count=1),
        case_revision=3,
        first_occurred_at=datetime(2026, 7, 16, 12, 0, tzinfo=UTC),
        last_occurred_at=datetime(2026, 7, 16, 12, 1, tzinfo=UTC),
    )
    accepted = RecoveryEvidence(
        recovery_id=uuid4(),
        case_id=case.case_id,
        policy_version="contextunity.error-evidence/v1",
        comparison_key=occurrence.comparison_key,
        expected_case_revision=case.case_revision,
        exposure_id="probe-2",
        verified_at=datetime(2026, 7, 16, 12, 3, tzinfo=UTC),
    )

    assert accepted.policy_version == case.policy_version
    assert accepted.comparison_key == case.comparison_key
    assert accepted.expected_case_revision == case.case_revision
    with pytest.raises(ValueError, match="non-negative"):
        policy.q_error(fault_count=-1, success_count=0)

    with pytest.raises(ValidationError, match="q_error"):
        DebugCase.model_validate({**case.model_dump(mode="json"), "q_error": 0.5})
    with pytest.raises(ValidationError, match="comparison_key tenant_id"):
        DebugCase.model_validate(
            {
                **case.model_dump(mode="json"),
                "comparison_key": _comparison_key(tenant_id="other-tenant").model_dump(mode="json"),
            }
        )
    with pytest.raises(ValidationError, match="resolved_at"):
        DebugCase.model_validate({**case.model_dump(mode="json"), "state": "resolved"})
    with pytest.raises(ValidationError, match="open DebugCase"):
        DebugCase.model_validate(
            {
                **case.model_dump(mode="json"),
                "resolved_at": "2026-07-16T12:04:00+00:00",
            }
        )
    with pytest.raises(ValidationError, match="policy_version"):
        RecoveryEvidence.model_validate(
            {
                "recovery_id": str(uuid4()),
                "case_id": str(case.case_id),
                "policy_version": "contextunity.error-evidence/v2",
                "comparison_key": occurrence.comparison_key.model_dump(mode="json"),
                "expected_case_revision": case.case_revision,
                "exposure_id": "probe-2",
                "verified_at": "2026-07-16T12:00:00+00:00",
            }
        )
    with pytest.raises(ValidationError, match="expected_case_revision"):
        RecoveryEvidence.model_validate(
            {
                "recovery_id": str(uuid4()),
                "case_id": str(case.case_id),
                "policy_version": "contextunity.error-evidence/v1",
                "comparison_key": occurrence.comparison_key.model_dump(mode="json"),
                "exposure_id": "probe-without-revision",
                "verified_at": "2026-07-16T12:03:00+00:00",
            }
        )
