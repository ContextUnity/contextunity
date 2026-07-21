"""Opt-in Docker-network proof for Phase 3 service boundaries."""

from __future__ import annotations

import json
import time
from uuid import uuid4

import pytest

from tests.integration_inproc.live_runtime_support import _BRAIN_URL, _ENABLED, _brain_client, _p95, _token

pytestmark = pytest.mark.integration


@pytest.mark.asyncio
@pytest.mark.skipif(
    not _ENABLED,
    reason="set CU_COMPOSE_E2E=1 and CU_PLATFORM_SECRET for Docker-network evidence",
)
async def test_live_runtime_latency_baseline(
    brain_postgres_dsn: str,
    brain_postgres_schema: str,
) -> None:
    """Measure service clocks independently with the configured real provider."""
    from contextunity.core.sdk import BrainClient

    tenant_id = f"latency-baseline-{uuid4().hex}"
    sample_count = 30
    upsert_storage_ms: list[float] = []
    upsert_api_ms: list[float] = []
    enqueue_ms: list[float] = []
    claim_ms: list[float] = []
    provider_ms: list[float] = []

    from contextunity.brain.storage.postgres import PostgresBrainStore

    store = PostgresBrainStore(
        dsn=brain_postgres_dsn,
        schema=brain_postgres_schema,
        pool_min_size=1,
        pool_max_size=1,
    )
    try:
        # Exclude pool creation and initial database cache fill from the
        # steady-state storage SLO, independent of randomized test order.
        for index in range(10):
            await store.upsert_cell(
                tenant_id=tenant_id,
                cell_id=str(uuid4()),
                cell_kind="fact",
                content=f"storage warmup {index} {uuid4().hex}",
                source_type="manual",
            )
        for index in range(sample_count):
            started = time.perf_counter()
            await store.upsert_cell(
                tenant_id=tenant_id,
                cell_id=str(uuid4()),
                cell_kind="fact",
                content=f"storage latency sample {index} {uuid4().hex}",
                source_type="manual",
            )
            upsert_storage_ms.append((time.perf_counter() - started) * 1000)
    finally:
        try:
            await store.close()
        finally:
            from psycopg import AsyncConnection, sql

            admin = await AsyncConnection.connect(brain_postgres_dsn, autocommit=True)
            try:
                _ = await admin.execute(
                    sql.SQL("DROP SCHEMA IF EXISTS {} CASCADE").format(sql.Identifier(brain_postgres_schema))
                )
            finally:
                await admin.close()

    async with _brain_client(("brain:read", "brain:write"), (tenant_id,)) as producer:
        for index in range(5):
            warm_cell = await producer.upsert_cell(
                tenant_id=tenant_id,
                cell_id=str(uuid4()),
                cell_kind="fact",
                content=f"api warmup {index} {uuid4().hex}",
                source_type="manual",
            )
            warm_cell_id = warm_cell.get("id")
            warm_content_hash = warm_cell.get("content_hash")
            assert isinstance(warm_cell_id, str)
            assert isinstance(warm_content_hash, str)
            await producer.enqueue_cell_embedding(
                tenant_id=tenant_id,
                cell_id=warm_cell_id,
                content_hash=warm_content_hash,
            )
        for index in range(sample_count):
            started = time.perf_counter()
            cell = await producer.upsert_cell(
                tenant_id=tenant_id,
                cell_id=str(uuid4()),
                cell_kind="fact",
                content=f"latency sample {index} {uuid4().hex}",
                source_type="manual",
            )
            upsert_api_ms.append((time.perf_counter() - started) * 1000)
            cell_id = cell.get("id")
            content_hash = cell.get("content_hash")
            assert isinstance(cell_id, str)
            assert isinstance(content_hash, str)
            started = time.perf_counter()
            accepted = await producer.enqueue_cell_embedding(
                tenant_id=tenant_id,
                cell_id=cell_id,
                content_hash=content_hash,
            )
            enqueue_ms.append((time.perf_counter() - started) * 1000)
            assert accepted.get("status") == "pending"

    consumer_token = _token(permissions=("brain:embed",), tenants=(tenant_id,))
    consumer = BrainClient(host=_BRAIN_URL, token=consumer_token)
    try:
        for _ in range(5):
            warm_jobs = await consumer.claim_cell_embedding_jobs(tenant_id=tenant_id, limit=1)
            assert len(warm_jobs) == 1
            warm_job_id = warm_jobs[0].get("job_id")
            warm_lease_id = warm_jobs[0].get("lease_id")
            assert isinstance(warm_job_id, str)
            assert isinstance(warm_lease_id, str)
            warm_outcome = await consumer.embed_claimed_cell(
                tenant_id=tenant_id,
                job_id=warm_job_id,
                lease_id=warm_lease_id,
            )
            assert warm_outcome.get("status") == "ready"
        for _ in range(sample_count):
            started = time.perf_counter()
            jobs = await consumer.claim_cell_embedding_jobs(tenant_id=tenant_id, limit=1)
            claim_ms.append((time.perf_counter() - started) * 1000)
            assert len(jobs) == 1
            job = jobs[0]
            job_id = job.get("job_id")
            lease_id = job.get("lease_id")
            assert isinstance(job_id, str)
            assert isinstance(lease_id, str)
            started = time.perf_counter()
            outcome = await consumer.embed_claimed_cell(
                tenant_id=tenant_id,
                job_id=job_id,
                lease_id=lease_id,
            )
            provider_ms.append((time.perf_counter() - started) * 1000)
            assert outcome.get("status") == "ready"
    finally:
        await consumer.close()

    report = {
        "samples": sample_count,
        "upsert_storage_p95_ms": round(_p95(upsert_storage_ms), 3),
        "upsert_api_p95_ms": round(_p95(upsert_api_ms), 3),
        "enqueue_p95_ms": round(_p95(enqueue_ms), 3),
        "claim_p95_ms": round(_p95(claim_ms), 3),
        "provider_p95_ms": round(_p95(provider_ms), 3),
    }
    print(json.dumps(report, sort_keys=True))
    assert report["upsert_storage_p95_ms"] <= 10.0
