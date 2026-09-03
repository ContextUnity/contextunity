"""SQLite persistence contracts for the bounded embedding queue."""

from __future__ import annotations

from pathlib import Path

import pytest
from services.brain.tests.embedding_queue_test_support import (
    EmbeddingEnqueueReceipt,
    EmbeddingJobLease,
)

from contextunity.brain.storage.sqlite import SqliteBrainStore


class _NoVectorSqliteBrainStore(SqliteBrainStore):
    @staticmethod
    def has_sqlite_vec() -> bool:
        return False


async def _enqueue_and_claim(store: SqliteBrainStore) -> tuple[str, str, EmbeddingJobLease]:
    cell = await store.upsert_cell(
        tenant_id="tenant-a",
        cell_kind="document",
        content="durable embedding content",
        source_type="manual",
    )
    accepted = EmbeddingEnqueueReceipt.from_json(
        await store.enqueue_embedding_job(
            tenant_id="tenant-a",
            cell_id=str(cell["id"]),
            content_hash=str(cell["content_hash"]),
            profile="default",
            max_pending=10,
        )
    )
    [claimed_json] = await store.claim_embedding_jobs(
        tenant_id="tenant-a", limit=1, lease_seconds=5
    )
    claimed = EmbeddingJobLease.from_json(claimed_json)
    assert claimed.job_id == accepted.job_id
    return str(cell["id"]), str(cell["content_hash"]), claimed


@pytest.mark.asyncio
async def test_sqlite_reclaims_an_expired_embedding_lease(sqlite_store: SqliteBrainStore) -> None:
    """A public claim fences a stale worker after its persisted lease expires.

    Threat model: a crashed worker leaves a processing lease behind; only this
    defensive SQL injection can create that expired persisted state on demand.
    """
    _cell_id, _content_hash, first = await _enqueue_and_claim(sqlite_store)
    connection = sqlite_store.get_sqlite_connection()
    try:
        connection.execute(
            "UPDATE cell_embedding_jobs SET lease_until = ? WHERE job_id = ?",
            ("2000-01-01T00:00:00+00:00", first.job_id),
        )
        connection.commit()
    finally:
        connection.close()

    [reclaimed_json] = await sqlite_store.claim_embedding_jobs(
        tenant_id="tenant-a", limit=1, lease_seconds=5
    )
    reclaimed = EmbeddingJobLease.from_json(reclaimed_json)
    assert reclaimed.job_id == first.job_id
    assert reclaimed.lease_id != first.lease_id


@pytest.mark.asyncio
async def test_sqlite_completion_truthfully_reflects_vector_backend(
    tmp_path: Path,
) -> None:
    """Completion never reports a vector when the SQLite vector backend is absent."""
    store = _NoVectorSqliteBrainStore(db_path=str(tmp_path / "no-vector.sqlite3"), vector_dim=8)
    assert store.vector_backend_available() is False
    cell_id, content_hash, claimed = await _enqueue_and_claim(store)
    result = await store.complete_embedding_job(
        tenant_id="tenant-a",
        job_id=claimed.job_id,
        lease_id=claimed.lease_id,
        vector=[0.0] * store.vector_dim,
    )
    status = await store.get_embedding_status(
        tenant_id="tenant-a",
        cell_id=cell_id,
        content_hash=content_hash,
        profile="default",
    )
    assert result == {"status": "skipped", "reason_code": "sqlite_vec_unavailable"}
    assert status["status"] == "skipped"
    assert status["vector_present"] is False
