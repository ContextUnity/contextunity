"""Private runner fences for document graph enrichment."""

from __future__ import annotations

from typing import NoReturn

import pytest

from contextunity.brain.core.config import GraphEnrichmentConfig
from contextunity.brain.core.exceptions import BrainStorageError, StaleSourceRevisionError
from contextunity.brain.graph_enrichment import (
    GraphEnrichmentClaim,
    GraphEnrichmentError,
    GraphEnrichmentJob,
    GraphEnrichmentLease,
)
from contextunity.brain.graph_enrichment import runner as runner_module
from contextunity.brain.graph_enrichment.errors import (
    DocumentGraphAuthorityRejected,
    GraphEnrichmentBatchRejected,
    GraphEnrichmentExtractorRejected,
    GraphEnrichmentPublicationFailed,
    GraphEnrichmentRetryExhausted,
)
from contextunity.brain.graph_enrichment.publication import DocumentGraphPublicationPort
from contextunity.brain.graph_enrichment.runner import GraphEnrichmentRunner
from unit.graph_enrichment_runner_failure_support import (
    _CauseStorage,
    _claim,
    _DisabledRunnerStorage,
    _job,
    _RetryPublicationStorage,
    _RetryStorage,
    _snapshot,
)


@pytest.mark.asyncio
async def test_runner_fails_snapshot_rejection_without_retry() -> None:
    job = _job()
    if job.lease_expires_at is None:
        raise AssertionError("claimed fixture must retain its lease")
    lease = GraphEnrichmentLease(
        job_id=job.ref.job_id,
        tenant_id=job.ref.tenant_id,
        source_id=job.ref.source_id,
        source_revision_id=job.ref.source_revision_id,
        state="claimed",
        lease_epoch=job.lease_epoch,
        claimant_id="brain-test",
        expires_at=job.lease_expires_at,
    )
    job = GraphEnrichmentJob.model_validate(
        {
            **job.model_dump(mode="json"),
            "retry_limit": 3,
            "attempt": 1,
        }
    )
    claim = GraphEnrichmentClaim(job=job, lease=lease)
    storage = _RetryStorage(claim)
    runner = GraphEnrichmentRunner(
        storage=storage,
        publication=DocumentGraphPublicationPort(
            storage=_RetryPublicationStorage(),
            cell_edges=None,
            config=GraphEnrichmentConfig(enabled=True, retry_limit=3),
        ),
        config=GraphEnrichmentConfig(enabled=True, retry_limit=3),
        tenants=("tenant-a",),
        claimant_id="brain-test",
    )

    await runner.run_once()

    assert [(transition.state, transition.error_code) for transition in storage.transitions] == [
        ("failed", "BRAIN_GRAPH_ENRICHMENT_SNAPSHOT_REJECTED")
    ]


@pytest.mark.asyncio
async def test_disabled_runner_fences_claim_skipped_without_extraction() -> None:
    job = _job()
    if job.lease_expires_at is None:
        raise AssertionError("claimed fixture must retain its lease")
    claim = GraphEnrichmentClaim(
        job=job,
        lease=GraphEnrichmentLease(
            job_id=job.ref.job_id,
            tenant_id=job.ref.tenant_id,
            source_id=job.ref.source_id,
            source_revision_id=job.ref.source_revision_id,
            state="claimed",
            lease_epoch=job.lease_epoch,
            claimant_id="brain-test",
            expires_at=job.lease_expires_at,
        ),
    )
    storage = _DisabledRunnerStorage(claim)
    runner = GraphEnrichmentRunner(
        storage=storage,
        publication=None,
        config=GraphEnrichmentConfig(enabled=False),
        tenants=("tenant-a",),
        claimant_id="brain-test",
    )

    await runner.run_once()

    assert storage.snapshot_reads == 0
    assert [transition.state for transition in storage.transitions] == ["skipped"]


@pytest.mark.asyncio
@pytest.mark.parametrize(
    (
        "snapshot_error",
        "snapshot_digest_matches",
        "publication_error",
        "extractor_error",
        "expected_code",
    ),
    (
        (ValueError("bad snapshot"), True, None, None, "BRAIN_GRAPH_ENRICHMENT_SNAPSHOT_REJECTED"),
        (StaleSourceRevisionError(), True, None, None, "BRAIN_GRAPH_ENRICHMENT_SOURCE_NOT_CURRENT"),
        (None, False, None, None, "BRAIN_GRAPH_ENRICHMENT_SOURCE_NOT_CURRENT"),
        (
            None,
            True,
            None,
            GraphEnrichmentExtractorRejected(),
            "BRAIN_GRAPH_ENRICHMENT_EXTRACTOR_REJECTED",
        ),
        (None, True, None, GraphEnrichmentBatchRejected(), "BRAIN_GRAPH_ENRICHMENT_BATCH_REJECTED"),
        (
            None,
            True,
            DocumentGraphAuthorityRejected(),
            None,
            "BRAIN_DOCUMENT_GRAPH_AUTHORITY_REJECTED",
        ),
    ),
    ids=("snapshot", "source-current", "snapshot-digest", "extractor", "batch", "authority"),
)
async def test_runner_fences_deterministic_failure_matrix(
    monkeypatch: pytest.MonkeyPatch,
    snapshot_error: BaseException | None,
    snapshot_digest_matches: bool,
    publication_error: BaseException | None,
    extractor_error: BaseException | None,
    expected_code: str,
) -> None:
    claim = _claim()
    snapshot = _snapshot(claim)
    claim = _claim(
        expected_digest=snapshot.snapshot_digest() if snapshot_digest_matches else "f" * 64,
        source_id=snapshot.source_id,
        source_revision_id=snapshot.source_revision_id,
    )
    if extractor_error is not None:

        def fail_extraction(**_kwargs: object) -> NoReturn:
            raise extractor_error

        monkeypatch.setattr(runner_module, "extract_document_graph", fail_extraction)
    storage = _CauseStorage(claim, snapshot=snapshot, snapshot_error=snapshot_error)
    publication = DocumentGraphPublicationPort(
        storage=_RetryPublicationStorage(),
        cell_edges=None,
        config=GraphEnrichmentConfig(enabled=True),
    )
    if publication_error is not None:

        async def fail_publication(**_kwargs: object) -> NoReturn:
            raise publication_error

        monkeypatch.setattr(publication, "publish_fenced_in_transaction", fail_publication)
    runner = GraphEnrichmentRunner(
        storage=storage,
        publication=publication,
        config=GraphEnrichmentConfig(enabled=True),
        tenants=("tenant-a",),
        claimant_id="brain-test",
    )

    await runner.run_once()

    assert (storage.transitions[-1].state, storage.transitions[-1].error_code) == (
        "failed",
        expected_code,
    )
    assert all(transition.state not in {"queued", "skipped"} for transition in storage.transitions)


@pytest.mark.asyncio
async def test_enabled_runner_fails_unavailable_publication_without_retry() -> None:
    claim = _claim()
    storage = _CauseStorage(claim)
    runner = GraphEnrichmentRunner(
        storage=storage,
        publication=None,
        config=GraphEnrichmentConfig(enabled=True),
        tenants=("tenant-a",),
        claimant_id="brain-test",
    )

    await runner.run_once()

    assert [(transition.state, transition.error_code) for transition in storage.transitions] == [
        ("failed", "BRAIN_GRAPH_ENRICHMENT_PUBLICATION_FAILED")
    ]


@pytest.mark.asyncio
@pytest.mark.parametrize("failure_kind", ("backend", "publication"))
async def test_runner_requeues_only_transient_backend_or_publication_failures(
    monkeypatch: pytest.MonkeyPatch,
    failure_kind: str,
) -> None:
    claim = _claim()
    snapshot = _snapshot(claim)
    claim = _claim(
        expected_digest=snapshot.snapshot_digest(),
        source_id=snapshot.source_id,
        source_revision_id=snapshot.source_revision_id,
    )
    backend_error = BrainStorageError("backend unavailable") if failure_kind == "backend" else None
    storage = _CauseStorage(claim, snapshot=snapshot, renew_error=backend_error)
    publication = DocumentGraphPublicationPort(
        storage=_RetryPublicationStorage(),
        cell_edges=None,
        config=GraphEnrichmentConfig(enabled=True),
    )
    if failure_kind == "publication":

        async def fail_publication(**_kwargs: object) -> NoReturn:
            raise GraphEnrichmentPublicationFailed("publication unavailable")

        monkeypatch.setattr(publication, "publish_fenced_in_transaction", fail_publication)
    runner = GraphEnrichmentRunner(
        storage=storage,
        publication=publication,
        config=GraphEnrichmentConfig(enabled=True),
        tenants=("tenant-a",),
        claimant_id="brain-test",
    )

    await runner.run_once()

    assert (storage.transitions[-1].state, storage.transitions[-1].error_code) == ("queued", None)
    assert all(transition.state != "failed" for transition in storage.transitions)


@pytest.mark.asyncio
async def test_runner_retains_transient_cause_when_retry_is_exhausted(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    claim = _claim(attempt=3, retry_limit=3)
    snapshot = _snapshot(claim)
    claim = _claim(
        expected_digest=snapshot.snapshot_digest(),
        source_id=snapshot.source_id,
        source_revision_id=snapshot.source_revision_id,
        attempt=3,
        retry_limit=3,
    )
    storage = _CauseStorage(claim, snapshot=snapshot)
    captured: list[GraphEnrichmentRetryExhausted] = []
    publication = DocumentGraphPublicationPort(
        storage=_RetryPublicationStorage(),
        cell_edges=None,
        config=GraphEnrichmentConfig(enabled=True),
    )
    original = GraphEnrichmentPublicationFailed("transient publication failure")

    async def fail_publication(**_kwargs: object) -> NoReturn:
        raise original

    original_code = runner_module.durable_graph_enrichment_error_code

    def capture_error(error: GraphEnrichmentError) -> str:
        if isinstance(error, GraphEnrichmentRetryExhausted):
            captured.append(error)
        return original_code(error)

    monkeypatch.setattr(publication, "publish_fenced_in_transaction", fail_publication)
    monkeypatch.setattr(runner_module, "durable_graph_enrichment_error_code", capture_error)
    runner = GraphEnrichmentRunner(
        storage=storage,
        publication=publication,
        config=GraphEnrichmentConfig(enabled=True),
        tenants=("tenant-a",),
        claimant_id="brain-test",
    )

    await runner.run_once()

    assert captured[0].details["cause"] is original
