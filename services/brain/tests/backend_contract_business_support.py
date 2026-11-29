"""Backend contract behavior tests."""

from __future__ import annotations

from datetime import UTC, datetime
from uuid import uuid4

import pytest
from contextunity.core.cell_source import (
    CellSourceCommand,
    CellSourceRecord,
    CellSourceRef,
    CellSourceSubject,
    NormalizationProfile,
)
from contextunity.core.udb import (
    DebugCaseQuery,
    FaultOccurrence,
    MitigationAttempt,
    RecoveryEvidence,
    ReopenDebugCase,
    ResolveDebugCase,
    UdbComparisonKey,
)
from services.brain.tests.backend_contract_embedding_queue_support import (
    assert_embedding_queue_parity_contract,
    assert_embedding_queue_requeue_after_supersede,
)

from contextunity.brain.core.exceptions import BrainValidationError
from contextunity.brain.storage.contracts import BrainStorageProtocol
from contextunity.brain.storage.postgres import PostgresBrainStore
from contextunity.brain.storage.sqlite import SqliteBrainStore


async def _assert_udb_mutation_idempotency(
    store: SqliteBrainStore | PostgresBrainStore,
    *,
    tenant_id: str,
) -> None:
    occurrence = FaultOccurrence(
        occurrence_id=uuid4(),
        tenant_id=tenant_id,
        producer_id="parity:udb",
        idempotency_key=f"occurrence:{uuid4()}",
        fingerprint_version="contextunity.udb-fingerprint/v1",
        fingerprint="a" * 64,
        fault_class="upstream_fault",
        operation_kind="brain_search",
        fault_code="brain.search.unavailable",
        comparison_key=UdbComparisonKey(
            tenant_id=tenant_id,
            operation_kind="brain_search",
            subject_ref="brain:search",
            capability_class="brain:search",
        ),
        trace_id=uuid4(),
        graph_run_id=uuid4(),
        occurred_at=datetime(2026, 7, 16, 12, 0, tzinfo=UTC),
    )
    case = await store.report_fault_occurrence(occurrence)
    assert await store.report_fault_occurrence(occurrence) == case
    attempt = MitigationAttempt(
        attempt_id=uuid4(),
        case_id=case.case_id,
        expected_case_revision=case.case_revision,
        kind="retry",
        idempotency_key=f"mitigation:{uuid4()}",
        attempted_at=datetime(2026, 7, 16, 12, 1, tzinfo=UTC),
    )
    mitigated = await store.report_mitigation_attempt(tenant_id=tenant_id, attempt=attempt)
    assert await store.report_mitigation_attempt(tenant_id=tenant_id, attempt=attempt) == mitigated
    with pytest.raises(BrainValidationError, match="conflicting mitigation idempotency key"):
        await store.report_mitigation_attempt(
            tenant_id=tenant_id,
            attempt=attempt.model_copy(
                update={"attempted_at": datetime(2026, 7, 16, 12, 1, 1, tzinfo=UTC)}
            ),
        )

    recovery = RecoveryEvidence(
        recovery_id=uuid4(),
        case_id=case.case_id,
        policy_version=case.policy_version,
        comparison_key=case.comparison_key,
        expected_case_revision=mitigated.case_revision,
        exposure_id=f"recovery:{uuid4()}",
        kind="comparable_success",
        verified_at=datetime(2026, 7, 16, 12, 2, tzinfo=UTC),
    )
    recovered = await store.report_recovery_evidence(tenant_id=tenant_id, evidence=recovery)
    assert await store.report_recovery_evidence(tenant_id=tenant_id, evidence=recovery) == recovered
    resolution = ResolveDebugCase(
        case_id=case.case_id,
        expected_case_revision=recovered.case_revision,
        resolution_id=f"resolution:{uuid4()}",
        resolved_at=datetime(2026, 7, 16, 12, 3, tzinfo=UTC),
    )
    resolved = await store.resolve_debug_case(tenant_id=tenant_id, command=resolution)
    assert await store.resolve_debug_case(tenant_id=tenant_id, command=resolution) == resolved
    with pytest.raises(BrainValidationError, match="conflicting resolution id"):
        await store.resolve_debug_case(
            tenant_id=tenant_id,
            command=resolution.model_copy(
                update={"resolved_at": datetime(2026, 7, 16, 12, 3, 1, tzinfo=UTC)}
            ),
        )

    reopen = ReopenDebugCase(
        case_id=case.case_id,
        expected_case_revision=resolved.case_revision,
        reopen_id=f"reopen:{uuid4()}",
        trigger_occurrence_id=occurrence.occurrence_id,
        reopened_at=datetime(2026, 7, 16, 12, 4, tzinfo=UTC),
    )
    reopened = await store.reopen_debug_case(tenant_id=tenant_id, command=reopen)
    assert await store.reopen_debug_case(tenant_id=tenant_id, command=reopen) == reopened
    with pytest.raises(BrainValidationError, match="conflicting reopen id"):
        await store.reopen_debug_case(
            tenant_id=tenant_id,
            command=reopen.model_copy(
                update={"reopened_at": datetime(2026, 7, 16, 12, 4, 1, tzinfo=UTC)}
            ),
        )

    detail = await store.get_debug_case_detail(
        tenant_id=tenant_id,
        case_id=case.case_id,
        history_limit=10,
    )
    assert detail is not None
    assert detail.case == reopened
    assert [item.trace_id for item in detail.occurrences] == [occurrence.trace_id]
    assert [item.attempt_id for item in detail.mitigations] == [attempt.attempt_id]
    assert [item.recovery_id for item in detail.recoveries] == [recovery.recovery_id]
    assert [item.transition_kind for item in detail.transitions] == ["resolved", "reopened"]
    assert await store.query_debug_cases(
        tenant_id=tenant_id,
        query=DebugCaseQuery(trace_id=occurrence.trace_id, limit=10),
    ) == [reopened]
    assert (
        await store.query_debug_cases(
            tenant_id=tenant_id,
            query=DebugCaseQuery(trace_id=uuid4(), limit=10),
        )
        == []
    )


async def _assert_embedding_transition_contract(
    store: SqliteBrainStore | PostgresBrainStore,
    *,
    tenant_id: str,
) -> None:
    await assert_embedding_queue_parity_contract(store, tenant_id=tenant_id)
    await assert_embedding_queue_requeue_after_supersede(store, tenant_id=tenant_id)


async def assert_embedding_transition_contract(
    store: SqliteBrainStore | PostgresBrainStore,
    *,
    tenant_id: str,
) -> None:
    """Expose the composed queue contract to its backend test owner."""
    await _assert_embedding_transition_contract(store, tenant_id=tenant_id)


async def assert_udb_mutation_idempotency(
    store: SqliteBrainStore | PostgresBrainStore,
    *,
    tenant_id: str,
) -> None:
    """Expose the UDB contract without leaking its implementation helper."""
    await _assert_udb_mutation_idempotency(store, tenant_id=tenant_id)


async def assert_allowlisted_profile_kind_pairs(
    store: BrainStorageProtocol,
    *,
    tenant_id: str,
) -> None:
    """Expose the profile-kind contract without leaking its implementation helper."""
    await _assert_allowlisted_profile_kind_pairs(store, tenant_id=tenant_id)


async def _assert_allowlisted_profile_kind_pairs(
    store: BrainStorageProtocol,
    *,
    tenant_id: str,
) -> None:
    cases = (
        (
            CellSourceRef(
                kind="knowledge",
                source_uri="urn:knowledge:profile-proof",
                source_key="profile-proof-knowledge",
            ),
            "knowledge",
            "Universal knowledge title",
        ),
        (
            CellSourceRef(
                kind="book",
                source_uri="urn:book:profile-proof",
                source_key="profile-proof-book",
            ),
            "book",
            "Profile Proof Book",
        ),
        (
            CellSourceRef(
                kind="qa",
                source_uri="urn:qa:profile-proof",
                source_key="profile-proof-qa",
            ),
            "qa",
            "Q&A Session",
        ),
        (
            CellSourceRef(
                kind="video",
                source_uri="urn:video:profile-proof",
                source_key="profile-proof-video",
            ),
            "video",
            "Profile Proof Video",
        ),
        (
            CellSourceRef(
                kind="web",
                source_uri="https://example.test/profile-proof",
                source_key="profile-proof-web",
            ),
            "web",
            "Web Page Title",
        ),
        (
            CellSourceRef(
                kind="documentation",
                source_uri="urn:doc:profile-proof",
                source_key="docs/profile-proof.md",
            ),
            "documentation-symbols",
            "Profile Proof Doc",
        ),
        (
            CellSourceRef(
                kind="custom_domain",
                source_uri="urn:custom:domain:1",
                source_key="profile-proof-custom",
            ),
            "community-custom-profile",
            "Custom Domain Title",
        ),
    )
    subject = CellSourceSubject(tenant_id=tenant_id)
    for index, (source, profile_id, title) in enumerate(cases):
        result = await store.apply_cell_source_command(
            command=CellSourceCommand(
                operation_id=uuid4(),
                subject=subject,
                expected_revision_id=None,
                source=source,
                scope_path=f"profile.proof_{index}",
                visibility="tenant",
                normalization_profile=NormalizationProfile(
                    profile_id=profile_id,
                    profile_version="1.0.0",
                ),
                records=(
                    CellSourceRecord(
                        record_key="root",
                        search_text=f"{profile_id} open record proof",
                        title=title,
                        url=f"https://example.test/{source.source_key}",
                    ),
                ),
            ),
            producer_source_type="documentation"
            if profile_id == "documentation-symbols"
            else "manual",
        )
        assert result.outcome == "created"
