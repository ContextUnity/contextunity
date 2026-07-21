"""Opt-in Docker-network proof for Phase 3 service boundaries."""

from __future__ import annotations

import asyncio
import json
import os
from uuid import uuid4

import pytest

from tests.integration_inproc.live_runtime_support import (
    _BRAIN_URL,
    _ENABLED,
    _MCP_URL,
    _PLATFORM_SECRET,
    _PROJECT_ID,
    _PROJECT_TENANT,
    _WORKER_URL,
    _enqueue,
    _run_command,
    _seed_cell,
    _status,
    _token,
)

pytestmark = pytest.mark.integration


@pytest.mark.asyncio
@pytest.mark.skipif(
    not _ENABLED,
    reason="set CU_COMPOSE_E2E=1 and CU_PLATFORM_SECRET for Docker-network evidence",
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
        "CU_PLATFORM_SECRET": _PLATFORM_SECRET,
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
    bearer = serialize_token(admin_token, backend=HmacBackend(_PROJECT_ID, _PLATFORM_SECRET))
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
