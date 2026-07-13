"""Opt-in Docker-network proof for Phase 3 service boundaries."""

from __future__ import annotations

import asyncio
import json
import os
import time
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from pathlib import Path
from typing import TYPE_CHECKING
from uuid import uuid4

import pytest

if TYPE_CHECKING:
    from contextunity.core.sdk import BrainClient

pytestmark = pytest.mark.integration

_PROJECT_SECRET = os.environ.get("CU_PROJECT_SECRET", "")
_ENABLED = os.environ.get("CU_COMPOSE_E2E") == "1" and bool(_PROJECT_SECRET)
_REAL_LLM_ENABLED = _ENABLED and os.environ.get("CU_CP3_REAL_LLM") == "1"
_PROJECT_ID = "phase3-evidence"
_PROJECT_TENANT = "phase3-evidence"
_BRAIN_URL = os.environ.get("CU_BRAIN_GRPC_URL", "brain:50051")
_WORKER_URL = os.environ.get("CU_WORKER_GRPC_URL", "worker:50052")
_MCP_URL = os.environ.get("CU_FORGE_MCP_URL", "http://forge-mcp:8301/mcp")


def test_runtime_manifest_contract() -> None:
    """Keep Docker evidence configuration valid before any service starts."""
    import yaml
    from contextunity.core.manifest.models import ContextUnityProject

    manifest_path = Path(__file__).parents[1] / "fixtures" / "phase3" / "runtime_manifest.yaml"
    raw = yaml.safe_load(manifest_path.read_text(encoding="utf-8"))

    manifest = ContextUnityProject.model_validate(raw)

    assert manifest.project.id == _PROJECT_ID


def _p95(samples: list[float]) -> float:
    """Return nearest-rank p95 milliseconds for a non-empty sample."""
    ordered = sorted(samples)
    return ordered[max(0, int(len(ordered) * 0.95) - 1)]


def _token(
    *,
    permissions: tuple[str, ...],
    tenants: tuple[str, ...],
    user_id: str | None = None,
):
    """Mint a test-only HMAC token accepted by the explicitly configured stack."""
    from contextunity.core.signing import HmacBackend, set_signing_backend
    from contextunity.core.tokens import TokenBuilder

    set_signing_backend(HmacBackend(_PROJECT_ID, _PROJECT_SECRET))
    return TokenBuilder().mint_root(
        user_ctx={},
        permissions=permissions,
        allowed_tenants=tenants,
        user_id=user_id,
        ttl_s=300.0,
        agent_id="compose-evidence",
    )


@asynccontextmanager
async def _brain_client(permissions: tuple[str, ...], tenants: tuple[str, ...]) -> AsyncIterator[BrainClient]:
    """Open a real Brain SDK client against the Compose service."""
    from contextunity.core.sdk import BrainClient

    client = BrainClient(host=_BRAIN_URL, token=_token(permissions=permissions, tenants=tenants))
    try:
        yield client
    finally:
        await client.close()


async def _seed_cell(
    *,
    tenant_id: str,
    source_type: str,
    content: str,
    source_path: str,
) -> dict[str, object]:
    """Create a unique canonical cell through the public Brain SDK."""
    permissions = ("brain:read", "brain:write", "docs:read", "docs:write", "admin:read")
    async with _brain_client(permissions, (tenant_id,)) as client:
        result = await client.upsert_cell(
            tenant_id=tenant_id,
            cell_id=str(uuid4()),
            cell_kind="documentation" if tenant_id == "_doc" else "fact",
            content=content,
            content_hash=f"sha256:{uuid4().hex}",
            source_type=source_type,
            metadata={"source_path": source_path},
            visibility="internal" if tenant_id == "_doc" else "tenant",
        )
    return dict(result)


async def _status(*, tenant_id: str, cell: dict[str, object]) -> dict[str, object]:
    """Read the canonical embedding status over Brain gRPC."""
    cell_id = cell.get("id")
    content_hash = cell.get("content_hash")
    assert isinstance(cell_id, str)
    assert isinstance(content_hash, str)
    permissions = ("brain:read", "docs:read") if tenant_id == "_doc" else ("brain:read",)
    async with _brain_client(permissions, (tenant_id,)) as client:
        return dict(
            await client.get_cell_embedding_status(
                tenant_id=tenant_id,
                cell_id=cell_id,
                content_hash=content_hash,
            )
        )


async def _enqueue(*, tenant_id: str, cell: dict[str, object]) -> dict[str, object]:
    """Enqueue one existing cell through the public producer contract."""
    cell_id = cell.get("id")
    content_hash = cell.get("content_hash")
    assert isinstance(cell_id, str)
    assert isinstance(content_hash, str)
    async with _brain_client(("brain:write",), (tenant_id,)) as client:
        return dict(
            await client.enqueue_cell_embedding(
                tenant_id=tenant_id,
                cell_id=cell_id,
                content_hash=content_hash,
            )
        )


async def _run_router_auto_extract() -> dict[str, object]:
    """Execute the Router production caller against the live Brain service."""
    from contextunity.router.cortex.memory.auto_extract import run_auto_extract
    from contextunity.router.cortex.memory.auto_extract_contracts import (
        AutoExtractJob,
        ConversationMessage,
        compute_conversation_hash,
    )
    from contextunity.router.cortex.memory.auto_extract_policy import ResolvedAutoExtractPolicy

    content = f"A durable project fact {uuid4().hex}"
    user_id = "phase3-evidence-user"
    episode_id = f"episode-{uuid4().hex}"
    messages = [ConversationMessage(role="user", content=content)]
    job = AutoExtractJob(
        tenant_id=_PROJECT_TENANT,
        user_id=user_id,
        session_id="phase3-evidence-session",
        graph_run_id="phase3-evidence-run",
        episode_id=episode_id,
        messages=messages,
        conversation_hash=compute_conversation_hash(messages),
    )
    from contextunity.router.core.config import get_core_config

    configured = get_core_config()
    extraction_model = configured.memory.auto_extract.extraction_model.strip() or configured.models.default_llm
    policy = ResolvedAutoExtractPolicy(
        enabled=True,
        graph_completion_enabled=True,
        graph_completion_hash_dedup=True,
        user_message_enabled=True,
        user_message_cooldown_seconds=0,
        min_messages=1,
        max_facts_per_extraction=1,
        max_cost_usd=configured.memory.auto_extract.max_cost_usd,
        confidence_threshold=0.6,
        extraction_model=extraction_model,
    )

    permissions = ("brain:read", "brain:write", "memory:write")
    router_token = _token(
        permissions=permissions,
        tenants=(_PROJECT_TENANT,),
        user_id=user_id,
    )
    from contextunity.core.sdk import BrainClient

    client = BrainClient(host=_BRAIN_URL, token=router_token)
    try:
        for attempt in range(3):
            result = await run_auto_extract(
                job,
                access_token=router_token,
                policy=policy,
                brain_client=client,
            )
            if result["accepted"] == 1:
                break
            if result.get("reason") != "braincell_write_failed":
                pytest.fail(f"auto-extract rejected live input: {result}")
            await asyncio.sleep(0.25 * (attempt + 1))
        else:
            pytest.fail(f"auto-extract BrainCell write did not recover: {result}")
        cells = await client.query_cells(
            tenant_id=_PROJECT_TENANT,
            source_type="auto_extract",
            metadata_filter={"conversation_hash": job.conversation_hash},
            limit=1,
            user_id=user_id,
        )
    finally:
        await client.close()
    assert len(cells) == 1
    assert cells[0].get("source_ref") == episode_id
    return dict(cells[0])


async def _run_command(*args: str, env: dict[str, str]) -> dict[str, object]:
    """Run a real installed CLI command and parse its JSON report."""
    process = await asyncio.create_subprocess_exec(
        *args,
        env=env,
        stdout=asyncio.subprocess.PIPE,
        stderr=asyncio.subprocess.PIPE,
    )
    try:
        stdout, stderr = await asyncio.wait_for(process.communicate(), timeout=180.0)
    except TimeoutError:
        process.kill()
        await process.wait()
        pytest.fail(f"command timed out after 180 seconds: {' '.join(args)}")
    assert process.returncode == 0, stderr.decode("utf-8", errors="replace")
    payload = json.loads(stdout.decode("utf-8"))
    assert isinstance(payload, dict)
    return payload


@pytest.mark.asyncio
@pytest.mark.skipif(
    not _ENABLED,
    reason="set CU_COMPOSE_E2E=1 and CU_PROJECT_SECRET for Docker-network evidence",
)
async def test_live_runtime_roundtrip(monkeypatch: pytest.MonkeyPatch) -> None:
    """Exercise real MCP/admin, PATH L CLI, and PATH T Temporal service boundaries."""
    from contextunity.core.sdk import WorkerClient
    from contextunity.core.signing import HmacBackend
    from contextunity.core.token_utils import serialize_token
    from fastmcp import Client

    monkeypatch.setenv("CU_ROUTER_DLQ0_PATH", "/tmp/router-dlq0.jsonl")
    from contextunity.router.core.config.main import reset_core_config as reset_router_config

    reset_router_config()

    command_env = {
        **os.environ,
        "CU_PROJECT_SECRET": _PROJECT_SECRET,
        "CU_BRAIN_GRPC_URL": _BRAIN_URL,
        "CU_WORKER_GRPC_URL": _WORKER_URL,
        "WORKER_EMBEDDING_ENRICHMENT_ENABLED": "true",
        "WORKER_EMBEDDING_BATCH_SIZE": "1000",
        "WORKER_TENANTS": f"{_PROJECT_TENANT},_doc",
    }
    backlog = await _run_command(
        "contextworker",
        "embedding-enrichment",
        "--tenant",
        _PROJECT_TENANT,
        env=command_env,
    )
    assert backlog.get("failed") == 0

    documentation_source_path = f"phase3/documentation-{uuid4().hex}.md"
    project_cell = await _seed_cell(
        tenant_id=_PROJECT_TENANT,
        source_type="manual",
        content=f"embedding project evidence {uuid4().hex}",
        source_path="phase3/manual-embedding-evidence",
    )
    doc_cell = await _seed_cell(
        tenant_id="_doc",
        source_type="documentation",
        content="live documentation evidence",
        source_path=documentation_source_path,
    )
    project_enqueue = await _enqueue(tenant_id=_PROJECT_TENANT, cell=project_cell)
    assert project_enqueue["status"] == "pending"

    admin_token = _token(
        permissions=("admin:all", "admin:read", "brain:read", "brain:write", "docs:read", "docs:write"),
        tenants=(_PROJECT_TENANT, "_doc"),
    )
    bearer = serialize_token(admin_token, backend=HmacBackend(_PROJECT_ID, _PROJECT_SECRET))
    async with Client(_MCP_URL, auth=bearer) as mcp:
        cells_result = await mcp.call_tool("get_cells", {"tenant_id": _PROJECT_TENANT, "limit": 10})
        stats_result = await mcp.call_tool("get_memory_layer_stats", {"tenant_id": _PROJECT_TENANT})
        document_result = await mcp.call_tool("get_doc", {"source_path": documentation_source_path})
    cells = cells_result.structured_content
    stats = stats_result.structured_content
    document = document_result.structured_content
    assert isinstance(cells, dict)
    cells = cells.get("result")
    assert isinstance(cells, list)
    assert any(cell.get("id") == project_cell["id"] for cell in cells if isinstance(cell, dict))
    assert isinstance(stats, dict)
    assert stats["cells"]["by_source_type"]["manual"] >= 1
    assert isinstance(document, dict)
    assert document["source_path"] == documentation_source_path
    assert document["chunk_count"] == 1

    enqueue_report = await _run_command(
        "contextunity",
        "docs",
        "embed",
        "--tenant",
        "_doc",
        "--url",
        _BRAIN_URL,
        "--token",
        bearer,
        "--source-path",
        documentation_source_path,
        "--json",
        env=command_env,
    )
    embedding = enqueue_report.get("embedding")
    assert isinstance(embedding, dict)
    counts = embedding.get("counts")
    assert isinstance(counts, dict)
    assert counts.get("accepted") == 1

    total_claimed = 0
    total_ready = 0
    for _ in range(10):
        consume_report = await _run_command(
            "contextworker",
            "embedding-enrichment",
            "--tenant",
            "_doc",
            env=command_env,
        )
        claimed = consume_report.get("claimed")
        ready = consume_report.get("ready")
        assert isinstance(claimed, int)
        assert isinstance(ready, int)
        total_claimed += claimed
        total_ready += ready
        path_l = await _status(tenant_id="_doc", cell=doc_cell)
        if path_l["status"] == "ready":
            break
    else:
        pytest.fail("PATH L did not make the current documentation cell ready")
    assert total_claimed >= 1
    assert total_ready >= 1
    assert path_l["status"] == "ready"
    assert path_l["vector_present"] is True

    worker_token = _token(
        permissions=("worker:execute", "worker:read"),
        tenants=(_PROJECT_TENANT,),
    )
    worker = WorkerClient(host=_WORKER_URL, token=worker_token)
    try:
        started = await worker.start_workflow(
            workflow_type="EmbeddingEnrichmentSweepWorkflow",
            task_queue="embedding-enrichment",
        )
        workflow_id = started.get("workflow_id")
        assert isinstance(workflow_id, str)
        for _ in range(60):
            result = await worker.get_task_status(workflow_id)
            if result.get("status") == "completed":
                break
            await asyncio.sleep(1)
        else:
            pytest.fail("Temporal embedding workflow did not complete within 60 seconds")
    finally:
        await worker.close()

    path_t = await _status(tenant_id=_PROJECT_TENANT, cell=project_cell)
    assert path_t["status"] == "ready"
    assert path_t["vector_present"] is True

    evidence = {
        "forge_mcp": {
            "project_cell_found": True,
            "cells": stats["cells"],
            "document_chunk_count": document["chunk_count"],
        },
        "path_l": {
            "tenant": "_doc",
            "status": path_l["status"],
            "vector_present": path_l["vector_present"],
        },
        "path_t": {
            "tenant": _PROJECT_TENANT,
            "status": path_t["status"],
            "vector_present": path_t["vector_present"],
        },
    }
    print(json.dumps(evidence, sort_keys=True))


@pytest.mark.asyncio
@pytest.mark.skipif(
    not _REAL_LLM_ENABLED,
    reason="set CU_COMPOSE_E2E=1, CU_CP3_REAL_LLM=1, provider credentials, and catalog config",
)
async def test_live_router_auto_extract_uses_configured_llm() -> None:
    """Prove the production extractor without a test seam or model stub."""
    cell = await _run_router_auto_extract()

    assert cell.get("id")
    assert cell.get("content")


@pytest.mark.asyncio
@pytest.mark.skipif(
    not _ENABLED,
    reason="set CU_COMPOSE_E2E=1 and CU_PROJECT_SECRET for Docker-network evidence",
)
async def test_live_runtime_latency_baseline() -> None:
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

    dsn = os.environ["BRAIN_TEST_DSN"]
    store = PostgresBrainStore(dsn=dsn)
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
        await store.close()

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
