"""Required Docker-network proof for Worker runtime execution."""

from __future__ import annotations

import asyncio
import json
import os
import time
from typing import TYPE_CHECKING
from uuid import UUID, uuid4

import pytest
from contextunity.core.sdk.payload import get_int, get_required_str, get_str
from contextunity.core.types import is_json_dict

if TYPE_CHECKING:
    from contextunity.core.consolidation import ConsolidationRequest, ConsolidationRunExplanation
    from contextunity.core.tokens import ContextToken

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


def _consolidation_token() -> ContextToken:
    """Mint the project-bound write authority required by Brain consolidation."""
    from contextunity.core.signing import HmacBackend, set_signing_backend
    from contextunity.core.tokens import ProjectBound, TokenBuilder

    set_signing_backend(HmacBackend(PROJECT_ID, PLATFORM_SECRET))
    return TokenBuilder().mint_root(
        user_ctx={},
        permissions=("brain:read", "brain:write", "admin:write"),
        allowed_tenants=(PROJECT_TENANT,),
        project_binding=ProjectBound(PROJECT_ID),
        user_id="compose-evidence",
        ttl_s=300.0,
        agent_id="compose-evidence",
    )


async def _seed_active_source_evidence(*, token: ContextToken) -> UUID:
    """Ingest and resolve one active source-backed Cell through Brain's public SDK."""
    from contextunity.core.cell_source import (
        CellSourceCommand,
        CellSourceRecord,
        CellSourceSubject,
        KnowledgePresentation,
        KnowledgeSourceRef,
        NormalizationProfile,
    )
    from contextunity.core.sdk import BrainClient
    from contextunity.core.search_cells import SearchScope

    marker = f"consolidation cycle evidence {uuid4().hex}"
    client = BrainClient(host=BRAIN_URL, token=token)
    try:
        source = await client.ingest_document(
            command=CellSourceCommand(
                operation_id=uuid4(),
                subject=CellSourceSubject(tenant_id=PROJECT_TENANT, user_id="compose-evidence"),
                expected_revision_id=None,
                source=KnowledgeSourceRef(source_key=f"phase3-consolidation-{uuid4().hex}"),
                scope_path="project.consolidation",
                visibility="user",
                normalization_profile=NormalizationProfile(profile_id="knowledge", profile_version="1.0.0"),
                records=(
                    CellSourceRecord(
                        record_key="current",
                        search_text=marker,
                        presentation=KnowledgePresentation(filename="consolidation.md"),
                    ),
                ),
            )
        )
        cells = (
            await client.search_cells(
                tenant_id=PROJECT_TENANT,
                query_text=marker,
                scope=SearchScope(mode="exact", path="project.consolidation"),
                limit=1,
            )
        ).require_applied()
    finally:
        await client.close()

    assert (source.outcome, source.state, source.record_count) == ("created", "active", 1)
    assert len(cells) == 1
    return UUID(cells[0].id)


async def _wait_consolidation_terminal(
    *, request: ConsolidationRequest, run_id: UUID, token: ContextToken
) -> ConsolidationRunExplanation:
    """Reconcile one request and read its Worker-backed terminal run from Brain."""
    from contextunity.core.sdk import BrainClient

    deadline = time.monotonic() + 60.0
    client = BrainClient(
        host=BRAIN_URL,
        token=token,
    )
    try:
        while True:
            reconciled = await client.start_consolidation(request)
            assert reconciled.run_id == run_id
            explanation = await client.get_consolidation_run(run_id)
            assert explanation is not None
            if explanation.run.status not in {"dispatch_pending", "running"}:
                return explanation
            remaining = deadline - time.monotonic()
            if remaining <= 0:
                pytest.fail("Brain did not persist a terminal consolidation run within 60 seconds")
            await asyncio.sleep(min(0.25, remaining))
    finally:
        await client.close()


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
async def test_live_consolidation_cycle_uses_brain_dispatch_and_temporal_worker() -> None:
    """Exercise Brain-owned cycle dispatch, Temporal activity, and durable Brain readback."""
    if not COMPOSE_E2E_ENABLED:
        pytest.skip("CU_COMPOSE_E2E=1 and CU_PLATFORM_SECRET are required for the Worker live lane")

    from contextunity.core.consolidation import ConsolidationRequest
    from contextunity.core.engrams import EngramEvidenceUuidRef
    from contextunity.core.sdk import BrainClient
    from contextunity.core.search_cells import SearchScope

    token = _consolidation_token()
    evidence_id = await _seed_active_source_evidence(token=token)
    request = ConsolidationRequest(
        operation_id=uuid4(),
        scope=SearchScope(mode="tenant"),
        evidence_refs=(EngramEvidenceUuidRef(kind="brain_cell", id=evidence_id),),
    )
    brain = BrainClient(host=BRAIN_URL, token=token)
    try:
        started = await brain.start_consolidation(request)
    finally:
        await brain.close()

    assert started.status == "running"
    assert started.worker_workflow_id is not None
    terminal = await _wait_consolidation_terminal(request=request, run_id=started.run_id, token=token)

    run = terminal.run
    assert run.run_id == started.run_id
    assert run.worker_workflow_id == started.worker_workflow_id
    assert run.worker_run_id is not None
    assert (run.status, run.reason, run.engram) == ("review_required", "curation_rejected", None)
    assert run.lifecycle is not None
    assert run.lifecycle.run_id == run.run_id
    assert run.lifecycle.tenant_id == PROJECT_TENANT
    assert run.lifecycle.project_id == PROJECT_TENANT
    assert all(activity.state == "completed" for activity in run.lifecycle.activities)
    assert run.lifecycle.curation is not None
    assert run.lifecycle.curation.states == ("started", "review_required")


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
