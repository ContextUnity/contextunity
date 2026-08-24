"""Backend contract behavior tests."""

from __future__ import annotations

from datetime import UTC, datetime
from uuid import uuid4

import pytest
from contextunity.core.cell_source import (
    BookPresentation,
    BookSourceRef,
    CellSourceCommand,
    CellSourceRecord,
    CellSourceSubject,
    DocumentationPresentation,
    DocumentSourceRef,
    KnowledgePresentation,
    KnowledgeSourceRef,
    NormalizationProfile,
    QaPresentation,
    QaSourceRef,
    VideoPresentation,
    VideoSourceRef,
    WebPresentation,
    WebSourceRef,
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
    store: BrainStorageProtocol,
    *,
    tenant_id: str,
) -> None:
    cell = await store.upsert_cell(
        tenant_id=tenant_id,
        cell_kind="document",
        content="Embedding transition contract",
        source_type="manual",
    )
    content_hash = str(cell["content_hash"])
    accepted = await store.enqueue_embedding_job(
        tenant_id=tenant_id,
        cell_id=str(cell["id"]),
        content_hash=content_hash,
        profile="default",
        max_pending=10,
    )
    assert accepted["status"] == "pending"
    assert accepted["accepted"] is True

    first = (await store.claim_embedding_jobs(tenant_id=tenant_id, limit=1, lease_seconds=60))[0]
    retry = await store.fail_embedding_job(
        tenant_id=tenant_id,
        job_id=str(first["job_id"]),
        lease_id=str(first["lease_id"]),
        error_code="provider_failure",
    )
    assert retry == {"status": "pending", "retryable": True, "attempt": 1}

    second = (await store.claim_embedding_jobs(tenant_id=tenant_id, limit=1, lease_seconds=60))[0]
    failed = await store.terminal_fail_embedding_job(
        tenant_id=tenant_id,
        job_id=str(second["job_id"]),
        lease_id=str(second["lease_id"]),
        error_code="provider_failure",
    )
    assert failed == {"status": "failed", "attempt": 2}
    repeated = await store.terminal_fail_embedding_job(
        tenant_id=tenant_id,
        job_id=str(second["job_id"]),
        lease_id=str(second["lease_id"]),
        error_code="provider_failure",
    )
    assert repeated == {"status": "failed", "attempt": 2, "idempotent": True}


async def _assert_allowlisted_profile_kind_pairs(
    store: BrainStorageProtocol,
    *,
    tenant_id: str,
) -> None:
    cases = (
        (
            KnowledgeSourceRef(source_key="profile-proof-knowledge"),
            KnowledgePresentation(filename="knowledge.md"),
            "knowledge",
        ),
        (
            BookSourceRef(book_key="profile-proof-book"),
            BookPresentation(book_title="Profile Proof Book"),
            "book",
        ),
        (
            QaSourceRef(session_key="profile-proof-qa"),
            QaPresentation(question="Question", answer="Answer"),
            "qa",
        ),
        (
            VideoSourceRef(video_id="profile-proof-video"),
            VideoPresentation(video_id="profile-proof-video"),
            "video",
        ),
        (
            WebSourceRef(crawl_seed_url="https://example.test/profile-proof"),
            WebPresentation(url="https://example.test/profile-proof"),
            "web",
        ),
        (
            DocumentSourceRef(source_path="docs/profile-proof.md"),
            DocumentationPresentation(
                source_path="docs/profile-proof.md",
                symbol="profile-proof",
                doc_type="architecture",
            ),
            "documentation-symbols",
        ),
    )
    subject = CellSourceSubject(tenant_id=tenant_id)
    for index, (source, presentation, profile_id) in enumerate(cases):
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
                        search_text=f"{profile_id} allowlist proof",
                        presentation=presentation,
                    ),
                ),
            ),
            producer_source_type="documentation"
            if profile_id == "documentation-symbols"
            else "manual",
        )
        assert result.outcome == "created"
