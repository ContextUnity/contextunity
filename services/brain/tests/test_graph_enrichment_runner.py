"""Typed storage-port runner contracts for document graph enrichment."""

from __future__ import annotations

from datetime import UTC, datetime, timedelta

import pytest
from services.brain.tests.document_graph_publication_support import RecordingStorage
from services.brain.tests.graph_enrichment_runner_failure_support import (
    FakeClock,
    GraphEnrichmentClaimRequest,
    ScriptedGraphRunnerStorage,
    claim,
    claim_for_snapshot,
    mismatched_publication_lease,
    snapshot,
)

from contextunity.brain.core.config import GraphEnrichmentConfig
from contextunity.brain.core.exceptions import BrainStorageError, StaleSourceRevisionError
from contextunity.brain.graph_enrichment import GraphEnrichmentPublicationFailed
from contextunity.brain.graph_enrichment.publication import DocumentGraphPublicationPort
from contextunity.brain.graph_enrichment.runner import GraphEnrichmentRunner


def publication(storage: RecordingStorage) -> DocumentGraphPublicationPort:
    return DocumentGraphPublicationPort(
        storage=storage,
        cell_edges=None,
        config=GraphEnrichmentConfig(enabled=True, retry_limit=3),
    )


@pytest.mark.asyncio
async def test_runner_fails_snapshot_rejection_without_retry() -> None:
    storage = ScriptedGraphRunnerStorage(claim(), snapshot_error=ValueError("bad snapshot"))
    runner = GraphEnrichmentRunner(
        storage=storage,
        publication=publication(RecordingStorage()),
        config=GraphEnrichmentConfig(enabled=True, retry_limit=3),
        tenants=("tenant-a",),
        claimant_id="brain-test",
    )

    await runner.run_once()

    assert [(item.state, item.error_code) for item in storage.transitions] == [
        ("failed", "BRAIN_GRAPH_ENRICHMENT_SNAPSHOT_REJECTED")
    ]


@pytest.mark.asyncio
async def test_disabled_runner_fences_claim_skipped_without_extraction() -> None:
    storage = ScriptedGraphRunnerStorage(claim())
    runner = GraphEnrichmentRunner(
        storage=storage,
        publication=None,
        config=GraphEnrichmentConfig(enabled=False),
        tenants=("tenant-a",),
        claimant_id="brain-test",
    )

    await runner.run_once()

    assert storage.snapshot_reads == 0
    assert [item.state for item in storage.transitions] == ["skipped"]
    assert storage.claim_requests == [
        GraphEnrichmentClaimRequest(
            tenant_id="tenant-a",
            limit=1,
            claimant_id="brain-test",
            lease_ttl_seconds=300,
        )
    ]


@pytest.mark.asyncio
@pytest.mark.parametrize(
    ("snapshot_error", "digest_matches", "owner", "lease_mismatch", "expected_code"),
    (
        (
            ValueError("bad snapshot"),
            True,
            "graph-owner",
            False,
            "BRAIN_GRAPH_ENRICHMENT_SNAPSHOT_REJECTED",
        ),
        (
            StaleSourceRevisionError(),
            True,
            "graph-owner",
            False,
            "BRAIN_GRAPH_ENRICHMENT_SOURCE_NOT_CURRENT",
        ),
        (None, False, "graph-owner", False, "BRAIN_GRAPH_ENRICHMENT_SOURCE_NOT_CURRENT"),
        (None, True, "graph-owner", True, "BRAIN_GRAPH_ENRICHMENT_BATCH_REJECTED"),
        (None, True, None, False, "BRAIN_DOCUMENT_GRAPH_AUTHORITY_REJECTED"),
    ),
    ids=("snapshot", "source-current", "snapshot-digest", "batch", "authority"),
)
async def test_runner_fences_deterministic_failure_matrix(
    snapshot_error: BaseException | None,
    digest_matches: bool,
    owner: str | None,
    lease_mismatch: bool,
    expected_code: str,
) -> None:
    initial_claim = claim()
    source_snapshot = snapshot(initial_claim, owner=owner)
    scripted_claim = (
        claim_for_snapshot(source_snapshot)
        if digest_matches
        else claim(
            expected_digest="f" * 64,
            source_id=source_snapshot.source_id,
            source_revision_id=source_snapshot.source_revision_id,
        )
    )
    storage = ScriptedGraphRunnerStorage(
        scripted_claim,
        snapshot=source_snapshot,
        snapshot_error=snapshot_error,
        publication_lease=(
            mismatched_publication_lease(scripted_claim) if lease_mismatch else None
        ),
    )
    runner = GraphEnrichmentRunner(
        storage=storage,
        publication=publication(RecordingStorage()),
        config=GraphEnrichmentConfig(enabled=True),
        tenants=("tenant-a",),
        claimant_id="brain-test",
    )

    await runner.run_once()

    assert (storage.transitions[-1].state, storage.transitions[-1].error_code) == (
        "failed",
        expected_code,
    )
    assert all(item.state not in {"queued", "skipped"} for item in storage.transitions)


@pytest.mark.asyncio
async def test_enabled_runner_fails_unavailable_publication_without_retry() -> None:
    storage = ScriptedGraphRunnerStorage(claim())
    runner = GraphEnrichmentRunner(
        storage=storage,
        publication=None,
        config=GraphEnrichmentConfig(enabled=True),
        tenants=("tenant-a",),
        claimant_id="brain-test",
    )

    await runner.run_once()

    assert [(item.state, item.error_code) for item in storage.transitions] == [
        ("failed", "BRAIN_GRAPH_ENRICHMENT_PUBLICATION_FAILED")
    ]


@pytest.mark.asyncio
@pytest.mark.parametrize("failure_kind", ("backend", "publication"))
async def test_runner_requeues_only_transient_backend_or_publication_failures(
    failure_kind: str,
) -> None:
    initial_claim = claim()
    source_snapshot = snapshot(initial_claim)
    scripted_claim = claim_for_snapshot(source_snapshot)
    clock = FakeClock(datetime(2026, 2, 3, tzinfo=UTC))
    storage = ScriptedGraphRunnerStorage(
        scripted_claim,
        snapshot=source_snapshot,
        renew_error=BrainStorageError("backend unavailable") if failure_kind == "backend" else None,
        clock=clock,
    )
    publication_storage = RecordingStorage(
        failure=(
            GraphEnrichmentPublicationFailed("publication unavailable")
            if failure_kind == "publication"
            else None
        )
    )
    runner = GraphEnrichmentRunner(
        storage=storage,
        publication=publication(publication_storage),
        config=GraphEnrichmentConfig(enabled=True),
        tenants=("tenant-a",),
        claimant_id="brain-test",
    )

    await runner.run_once()

    assert (storage.transitions[-1].state, storage.transitions[-1].error_code) == ("queued", None)
    assert all(item.state != "failed" for item in storage.transitions)
    assert publication_storage.calls == (0 if failure_kind == "backend" else 1)
    if failure_kind == "backend":
        assert publication_storage.call is None
        assert storage.renewed_leases == []
        return

    renewed_expires_at = clock.now() + timedelta(seconds=300)
    renewed_claim = scripted_claim.lease.model_copy(update={"expires_at": renewed_expires_at})
    renewed_publishing = renewed_claim.model_copy(update={"state": "publishing"})
    assert storage.renewed_leases == [renewed_claim, renewed_publishing]
    assert storage.transition_leases == [renewed_claim, renewed_publishing]
    assert publication_storage.call is not None
    assert publication_storage.call.lease == renewed_publishing
    assert publication_storage.call.lease.expires_at != scripted_claim.lease.expires_at


@pytest.mark.asyncio
async def test_runner_retains_transient_cause_when_retry_is_exhausted() -> None:
    initial_claim = claim()
    source_snapshot = snapshot(initial_claim)
    scripted_claim = claim_for_snapshot(source_snapshot, attempt=3, retry_limit=3)
    storage = ScriptedGraphRunnerStorage(scripted_claim, snapshot=source_snapshot)
    publication_storage = RecordingStorage(
        failure=GraphEnrichmentPublicationFailed("transient publication failure")
    )
    runner = GraphEnrichmentRunner(
        storage=storage,
        publication=publication(publication_storage),
        config=GraphEnrichmentConfig(enabled=True, retry_limit=3),
        tenants=("tenant-a",),
        claimant_id="brain-test",
    )

    await runner.run_once()

    assert [(item.state, item.error_code) for item in storage.transitions] == [
        ("publishing", None),
        ("failed", "BRAIN_GRAPH_ENRICHMENT_RETRY_EXHAUSTED"),
    ]
