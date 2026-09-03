"""Cross-backend embedding-queue parity for Brain storage contracts."""

from __future__ import annotations

from typing import Literal
from uuid import uuid4

from contextunity.core.types import JsonDict
from services.brain.tests.embedding_queue_test_support import (
    EmbeddingEnqueueReceipt,
    EmbeddingJobLease,
)

from contextunity.brain.storage.postgres import PostgresBrainStore
from contextunity.brain.storage.postgres.store.helpers import execute
from contextunity.brain.storage.sqlite import SqliteBrainStore

_Transition = Literal["complete", "fail", "skip", "terminal"]


async def _expire_embedding_lease(
    store: SqliteBrainStore | PostgresBrainStore,
    *,
    tenant_id: str,
    job_id: str,
) -> None:
    """Force one lease past expiry so claim can reclaim it.

    Threat model: a crashed worker retains an expired lease and later submits
    its stale receipt. Direct SQL is limited to creating that durable state;
    public claim and transition seams prove its reclaim/fencing outcome.
    """
    if isinstance(store, SqliteBrainStore):
        conn = store.get_sqlite_connection()
        try:
            conn.execute(
                "UPDATE cell_embedding_jobs SET lease_until = ? WHERE job_id = ?",
                ("2000-01-01T00:00:00+00:00", job_id),
            )
            conn.commit()
        finally:
            conn.close()
        return
    async with await store.tenant_connection(tenant_id) as conn:
        await execute(
            conn,
            "UPDATE cell_embedding_jobs SET lease_until = TIMESTAMPTZ '2000-01-01 00:00:00+00' "
            "WHERE job_id = %(job_id)s",
            {"job_id": job_id},
        )


async def _enqueue_and_claim(
    store: SqliteBrainStore | PostgresBrainStore,
    *,
    tenant_id: str,
    cell_id: str,
    content_hash: str,
) -> tuple[EmbeddingEnqueueReceipt, EmbeddingJobLease]:
    accepted = EmbeddingEnqueueReceipt.from_json(
        await store.enqueue_embedding_job(
            tenant_id=tenant_id,
            cell_id=cell_id,
            content_hash=content_hash,
            profile="default",
            max_pending=10,
        )
    )
    [claimed_json] = await store.claim_embedding_jobs(
        tenant_id=tenant_id, limit=1, lease_seconds=60
    )
    claimed = EmbeddingJobLease.from_json(claimed_json)
    return accepted, claimed


async def _apply_transition(
    store: SqliteBrainStore | PostgresBrainStore,
    *,
    tenant_id: str,
    job: EmbeddingJobLease,
    kind: _Transition,
    vector: list[float],
) -> JsonDict:
    job_id = job.job_id
    lease_id = job.lease_id
    if kind == "complete":
        return await store.complete_embedding_job(
            tenant_id=tenant_id,
            job_id=job_id,
            lease_id=lease_id,
            vector=vector,
        )
    if kind == "fail":
        return await store.fail_embedding_job(
            tenant_id=tenant_id,
            job_id=job_id,
            lease_id=lease_id,
            error_code="provider_failure",
        )
    if kind == "skip":
        return await store.mark_embedding_skipped(
            tenant_id=tenant_id,
            job_id=job_id,
            lease_id=lease_id,
            error_code="empty_content",
        )
    return await store.terminal_fail_embedding_job(
        tenant_id=tenant_id,
        job_id=job_id,
        lease_id=lease_id,
        error_code="provider_failure",
    )


async def _assert_superseded_transition_skips(
    store: SqliteBrainStore | PostgresBrainStore,
    *,
    tenant_id: str,
    kind: _Transition,
    vector: list[float],
) -> None:
    cell_id = str(uuid4())
    old_cell = await store.upsert_cell(
        tenant_id=tenant_id,
        cell_id=cell_id,
        cell_kind="document",
        content=f"old {kind} revision {uuid4()}",
        source_type="manual",
    )
    old_hash = str(old_cell["content_hash"])
    _accepted, job = await _enqueue_and_claim(
        store,
        tenant_id=tenant_id,
        cell_id=cell_id,
        content_hash=old_hash,
    )
    new_cell = await store.upsert_cell(
        tenant_id=tenant_id,
        cell_id=cell_id,
        cell_kind="document",
        content=f"new {kind} revision {uuid4()}",
        source_type="manual",
    )
    new_hash = str(new_cell["content_hash"])
    result = await _apply_transition(
        store,
        tenant_id=tenant_id,
        job=job,
        kind=kind,
        vector=vector,
    )
    assert result == {"status": "skipped", "reason_code": "content_superseded"}
    status = await store.get_embedding_status(
        tenant_id=tenant_id,
        cell_id=cell_id,
        content_hash=old_hash,
        profile="default",
    )
    assert status["status"] == "skipped"
    current = await store.get_cell(tenant_id=tenant_id, cell_id=cell_id)
    assert current is not None
    assert current["content_hash"] == new_hash
    metadata = current.get("metadata")
    assert isinstance(metadata, dict)
    assert metadata.get("embedding_content_hash") != old_hash
    assert metadata.get("embedding_status") not in {"skipped", "failed", "pending"}
    assert metadata.get("embedding_error_code") not in {"provider_failure", "empty_content"}


async def _assert_reclaimed_lease_is_fenced(
    store: SqliteBrainStore | PostgresBrainStore,
    *,
    tenant_id: str,
    vector: list[float],
) -> None:
    cell = await store.upsert_cell(
        tenant_id=tenant_id,
        cell_kind="document",
        content=f"reclaim fence {uuid4()}",
        source_type="manual",
    )
    content_hash = str(cell["content_hash"])
    _accepted, first = await _enqueue_and_claim(
        store,
        tenant_id=tenant_id,
        cell_id=str(cell["id"]),
        content_hash=content_hash,
    )
    await _expire_embedding_lease(store, tenant_id=tenant_id, job_id=first.job_id)
    [second_json] = await store.claim_embedding_jobs(tenant_id=tenant_id, limit=1, lease_seconds=60)
    second = EmbeddingJobLease.from_json(second_json)
    assert second.job_id == first.job_id
    assert second.lease_id != first.lease_id
    stale_complete = await store.complete_embedding_job(
        tenant_id=tenant_id,
        job_id=first.job_id,
        lease_id=first.lease_id,
        vector=vector,
    )
    stale_fail = await store.fail_embedding_job(
        tenant_id=tenant_id,
        job_id=first.job_id,
        lease_id=first.lease_id,
        error_code="provider_failure",
    )
    assert stale_complete == {"status": "rejected", "reason_code": "stale_lease"}
    assert stale_fail == {"status": "rejected", "reason_code": "stale_lease"}
    live = await store.get_embedding_job(
        tenant_id=tenant_id,
        job_id=second.job_id,
        lease_id=second.lease_id,
    )
    assert live is not None
    assert live["status"] == "processing"


async def assert_embedding_queue_parity_contract(
    store: SqliteBrainStore | PostgresBrainStore,
    *,
    tenant_id: str,
) -> None:
    """Prove enqueue, retry, supersede, reclaim, and tenant isolation together."""
    vector = [0.0] * store.vector_dim
    cell = await store.upsert_cell(
        tenant_id=tenant_id,
        cell_kind="document",
        content="Embedding transition contract",
        source_type="manual",
    )
    content_hash = str(cell["content_hash"])
    accepted, first = await _enqueue_and_claim(
        store,
        tenant_id=tenant_id,
        cell_id=str(cell["id"]),
        content_hash=content_hash,
    )
    assert accepted.status == "pending"
    assert accepted.accepted is True
    duplicate = EmbeddingEnqueueReceipt.from_json(
        await store.enqueue_embedding_job(
            tenant_id=tenant_id,
            cell_id=str(cell["id"]),
            content_hash=content_hash,
            profile="default",
            max_pending=10,
        )
    )
    assert duplicate.accepted is False
    assert duplicate.job_id == accepted.job_id
    retry = await store.fail_embedding_job(
        tenant_id=tenant_id,
        job_id=first.job_id,
        lease_id=first.lease_id,
        error_code="provider_failure",
    )
    assert retry == {"status": "pending", "retryable": True, "attempt": 1}

    [second_json] = await store.claim_embedding_jobs(tenant_id=tenant_id, limit=1, lease_seconds=60)
    second = EmbeddingJobLease.from_json(second_json)
    failed = await store.terminal_fail_embedding_job(
        tenant_id=tenant_id,
        job_id=second.job_id,
        lease_id=second.lease_id,
        error_code="provider_failure",
    )
    assert failed == {"status": "failed", "attempt": 2}
    repeated = await store.terminal_fail_embedding_job(
        tenant_id=tenant_id,
        job_id=second.job_id,
        lease_id=second.lease_id,
        error_code="secret=should-not-echo",
    )
    assert repeated == {"status": "failed", "attempt": 2, "idempotent": True}
    assert "secret=" not in str(repeated)

    other_tenant = f"{tenant_id}-other"
    assert await store.claim_embedding_jobs(tenant_id=other_tenant, limit=1, lease_seconds=60) == []

    for kind in ("complete", "fail", "skip", "terminal"):
        await _assert_superseded_transition_skips(
            store,
            tenant_id=tenant_id,
            kind=kind,
            vector=vector,
        )
    await _assert_reclaimed_lease_is_fenced(store, tenant_id=tenant_id, vector=vector)


async def assert_embedding_queue_requeue_after_supersede(
    store: SqliteBrainStore | PostgresBrainStore,
    *,
    tenant_id: str,
) -> None:
    """Restore a skipped hash through the public enqueue seam."""
    cell_id = str(uuid4())
    old_cell = await store.upsert_cell(
        tenant_id=tenant_id,
        cell_id=cell_id,
        cell_kind="document",
        content="old live revision",
        source_type="manual",
    )
    old_hash = str(old_cell["content_hash"])
    accepted, job = await _enqueue_and_claim(
        store,
        tenant_id=tenant_id,
        cell_id=cell_id,
        content_hash=old_hash,
    )
    await store.upsert_cell(
        tenant_id=tenant_id,
        cell_id=cell_id,
        cell_kind="document",
        content="new live revision",
        source_type="manual",
    )
    skipped = await store.complete_embedding_job(
        tenant_id=tenant_id,
        job_id=job.job_id,
        lease_id=job.lease_id,
        vector=[0.0] * store.vector_dim,
    )
    assert skipped == {"status": "skipped", "reason_code": "content_superseded"}
    await store.upsert_cell(
        tenant_id=tenant_id,
        cell_id=cell_id,
        cell_kind="document",
        content="old live revision",
        source_type="manual",
    )
    requeued = EmbeddingEnqueueReceipt.from_json(
        await store.enqueue_embedding_job(
            tenant_id=tenant_id,
            cell_id=cell_id,
            content_hash=old_hash,
            profile="default",
            max_pending=10,
        )
    )
    assert requeued.job_id == job.job_id
    assert requeued.status == "pending"
    assert requeued.accepted is True
    assert requeued.requeued is True
    assert requeued.idempotency_key == accepted.idempotency_key
