"""Required Docker-network proof for Worker runtime execution."""

from __future__ import annotations

import json
import os
import time
from typing import TYPE_CHECKING
from uuid import uuid4

import pytest
from contextunity.core.sdk.payload import get_int, get_required_str, get_str
from contextunity.core.types import is_json_dict

if TYPE_CHECKING:
    from tests.integration.live_runtime_support import (
        BRAIN_URL,
        COMPOSE_E2E_ENABLED,
        PLATFORM_SECRET,
        PROJECT_ID,
        PROJECT_TENANT,
        WORKER_URL,
        brain_client,
        enqueue_cell_embedding,
        nearest_rank_p95,
        run_command,
        seed_cell,
        status_cell_embedding,
        token,
        wait_workflow_completed,
    )
else:
    from tests.integration.live_runtime_support import (
        BRAIN_URL,
        COMPOSE_E2E_ENABLED,
        PLATFORM_SECRET,
        PROJECT_ID,
        PROJECT_TENANT,
        WORKER_URL,
        brain_client,
        enqueue_cell_embedding,
        nearest_rank_p95,
        run_command,
        seed_cell,
        status_cell_embedding,
        token,
        wait_workflow_completed,
    )

pytestmark = [pytest.mark.integration, pytest.mark.integration_live]


@pytest.mark.asyncio
async def test_live_runtime_roundtrip(monkeypatch: pytest.MonkeyPatch) -> None:
    """Exercise real Brain, PATH L CLI, and PATH T Temporal service boundaries."""
    if not COMPOSE_E2E_ENABLED:
        pytest.skip("CU_COMPOSE_E2E=1 and CU_PLATFORM_SECRET are required for the Worker live lane")

    monkeypatch.setenv("CU_ROUTER_DLQ0_PATH", "/tmp/router-dlq0.jsonl")
    from contextunity.router.core.config.main import reset_core_config as reset_router_config

    reset_router_config()

    command_env = {
        **os.environ,
        "CU_PLATFORM_SECRET": PLATFORM_SECRET,
        "CU_BRAIN_GRPC_URL": BRAIN_URL,
        "CU_WORKER_GRPC_URL": WORKER_URL,
        "WORKER_EMBEDDING_ENRICHMENT_ENABLED": "true",
        "WORKER_EMBEDDING_BATCH_SIZE": "1000",
        "WORKER_TENANTS": f"{PROJECT_TENANT},_doc",
    }
    project_cell = await seed_cell(
        tenant_id=PROJECT_TENANT,
        source_type="manual",
        content=f"embedding project evidence {uuid4().hex}",
        source_path="phase3/manual-embedding-evidence",
    )
    project_enqueue = await enqueue_cell_embedding(tenant_id=PROJECT_TENANT, cell=project_cell)
    assert get_str(project_enqueue, "status") == "pending"
    backlog = await run_command(
        "contextworker",
        "embedding-enrichment",
        "--tenant",
        PROJECT_TENANT,
        env=command_env,
    )
    assert get_int(backlog, "failed") == 0
    assert get_int(backlog, "claimed") >= 1
    assert get_int(backlog, "ready") >= 1
    path_l = await status_cell_embedding(tenant_id=PROJECT_TENANT, cell=project_cell)
    assert get_str(path_l, "status") == "ready"
    assert path_l["vector_present"] is True
    assert get_required_str(path_l, "cell_id", label="path_l.cell_id") == get_required_str(
        project_cell, "id", label="project_cell.id"
    )
    assert get_required_str(path_l, "content_hash", label="path_l.content_hash") == get_required_str(
        project_cell, "content_hash", label="project_cell.content_hash"
    )

    temporal_cell = await seed_cell(
        tenant_id=PROJECT_TENANT,
        source_type="manual",
        content=f"embedding temporal evidence {uuid4().hex}",
        source_path="phase3/temporal-embedding-evidence",
    )
    temporal_enqueue = await enqueue_cell_embedding(tenant_id=PROJECT_TENANT, cell=temporal_cell)
    assert get_str(temporal_enqueue, "status") == "pending"

    worker_token = token(
        permissions=("worker:execute", "worker:read"),
        tenants=(PROJECT_TENANT,),
    )
    from contextunity.core.sdk import WorkerClient

    worker = WorkerClient(host=WORKER_URL, token=worker_token)
    try:
        workflow_identity = uuid4()
        caller_identity = f"EmbeddingEnrichmentSweepWorkflow-{workflow_identity}"
        started = await worker.start_workflow(
            workflow_type="EmbeddingEnrichmentSweepWorkflow",
            task_queue="embedding-enrichment",
            workflow_identity=workflow_identity,
        )
        if not is_json_dict(started):
            pytest.fail("Worker start_workflow did not return a JSON object")
        workflow_id = get_required_str(started, "workflow_id", label="workflow_id")
        expected_workflow_id = f"{PROJECT_TENANT}:{PROJECT_ID}:{caller_identity}"
        assert workflow_id == expected_workflow_id
        completed = await wait_workflow_completed(
            host=WORKER_URL,
            token=worker_token,
            workflow_id=workflow_id,
        )
        assert get_required_str(completed, "workflow_id", label="completed.workflow_id") == expected_workflow_id
        assert get_str(completed, "status") == "completed"
    finally:
        await worker.close()

    path_t = await status_cell_embedding(tenant_id=PROJECT_TENANT, cell=temporal_cell)
    assert get_str(path_t, "status") == "ready"
    assert path_t["vector_present"] is True
    assert get_required_str(path_t, "cell_id", label="path_t.cell_id") == get_required_str(
        temporal_cell, "id", label="temporal_cell.id"
    )
    assert get_required_str(path_t, "content_hash", label="path_t.content_hash") == get_required_str(
        temporal_cell, "content_hash", label="temporal_cell.content_hash"
    )

    evidence = {
        "path_l": {
            "tenant": PROJECT_TENANT,
            "status": get_str(path_l, "status"),
            "vector_present": path_l["vector_present"],
        },
        "path_t": {
            "tenant": PROJECT_TENANT,
            "status": get_str(path_t, "status"),
            "vector_present": path_t["vector_present"],
        },
    }
    print(json.dumps(evidence, sort_keys=True))


@pytest.mark.asyncio
@pytest.mark.skipif(
    not COMPOSE_E2E_ENABLED,
    reason="set CU_COMPOSE_E2E=1 and CU_PLATFORM_SECRET for Docker-network evidence",
)
async def test_live_runtime_latency_baseline(brain_test_dsn: str) -> None:
    """Measure Compose Brain and live PostgreSQL clocks independently."""
    from contextunity.core.sdk import BrainClient

    from tests.integration.brain.postgres.support import migrated_postgres_store

    tenant_id = f"latency-baseline-{uuid4().hex}"
    schema = f"live_runtime_latency_{uuid4().hex}"
    sample_count = 30
    upsert_storage_ms: list[float] = []
    upsert_api_ms: list[float] = []
    enqueue_ms: list[float] = []
    claim_ms: list[float] = []
    provider_ms: list[float] = []

    async with migrated_postgres_store(brain_test_dsn, schema) as store:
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

    async with brain_client(("brain:read", "brain:write"), (tenant_id,)) as producer:
        for index in range(5 + sample_count):
            started = time.perf_counter()
            cell = await producer.upsert_cell(
                tenant_id=tenant_id,
                cell_id=str(uuid4()),
                cell_kind="fact",
                content=f"latency sample {index} {uuid4().hex}",
                source_type="manual",
            )
            if index >= 5:
                upsert_api_ms.append((time.perf_counter() - started) * 1000)
            cell_id = get_required_str(cell, "id", label="cell.id")
            content_hash = get_required_str(cell, "content_hash", label="cell.content_hash")
            started = time.perf_counter()
            accepted = await producer.enqueue_cell_embedding(
                tenant_id=tenant_id, cell_id=cell_id, content_hash=content_hash
            )
            if index >= 5:
                enqueue_ms.append((time.perf_counter() - started) * 1000)
            assert get_str(accepted, "status") == "pending"

    consumer = BrainClient(host=BRAIN_URL, token=token(permissions=("brain:embed",), tenants=(tenant_id,)))
    try:
        for index in range(5 + sample_count):
            started = time.perf_counter()
            jobs = await consumer.claim_cell_embedding_jobs(tenant_id=tenant_id, limit=1)
            if index >= 5:
                claim_ms.append((time.perf_counter() - started) * 1000)
            assert len(jobs) == 1
            job_id = get_required_str(jobs[0], "job_id", label="job.job_id")
            lease_id = get_required_str(jobs[0], "lease_id", label="job.lease_id")
            started = time.perf_counter()
            outcome = await consumer.embed_claimed_cell(tenant_id=tenant_id, job_id=job_id, lease_id=lease_id)
            if index >= 5:
                provider_ms.append((time.perf_counter() - started) * 1000)
            assert get_str(outcome, "status") == "ready"
    finally:
        await consumer.close()

    report = {
        "samples": sample_count,
        "upsert_storage_p95_ms": round(nearest_rank_p95(upsert_storage_ms), 3),
        "upsert_api_p95_ms": round(nearest_rank_p95(upsert_api_ms), 3),
        "enqueue_p95_ms": round(nearest_rank_p95(enqueue_ms), 3),
        "claim_p95_ms": round(nearest_rank_p95(claim_ms), 3),
        "provider_p95_ms": round(nearest_rank_p95(provider_ms), 3),
    }
    print(json.dumps(report, sort_keys=True))
    assert report["upsert_storage_p95_ms"] <= 10.0
