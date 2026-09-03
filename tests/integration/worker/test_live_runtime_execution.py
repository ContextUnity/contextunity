"""Required Docker-network proof for Worker runtime execution."""

from __future__ import annotations

import json
import os
from typing import TYPE_CHECKING
from uuid import uuid4

import pytest
from contextunity.core.sdk.payload import get_int, get_required_str, get_str
from contextunity.core.types import is_json_dict

if TYPE_CHECKING:
    from tests.integration_inproc.live_runtime_support import (
        _BRAIN_URL,
        _ENABLED,
        _PLATFORM_SECRET,
        _PROJECT_TENANT,
        _WORKER_URL,
        _enqueue,
        _run_command,
        _seed_cell,
        _status,
        _token,
        _wait_workflow_completed,
    )
else:
    from tests.integration_inproc.live_runtime_support import (
        _BRAIN_URL,
        _ENABLED,
        _PLATFORM_SECRET,
        _PROJECT_TENANT,
        _WORKER_URL,
        _enqueue,
        _run_command,
        _seed_cell,
        _status,
        _token,
        _wait_workflow_completed,
    )

pytestmark = [pytest.mark.integration, pytest.mark.integration_live]


@pytest.mark.asyncio
async def test_live_runtime_roundtrip(monkeypatch: pytest.MonkeyPatch) -> None:
    """Exercise real Brain, PATH L CLI, and PATH T Temporal service boundaries."""
    if not _ENABLED:
        pytest.skip("CU_COMPOSE_E2E=1 and CU_PLATFORM_SECRET are required for the Worker live lane")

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
    assert get_int(backlog, "failed") == 0

    project_cell = await _seed_cell(
        tenant_id=_PROJECT_TENANT,
        source_type="manual",
        content=f"embedding project evidence {uuid4().hex}",
        source_path="phase3/manual-embedding-evidence",
    )
    project_enqueue = await _enqueue(tenant_id=_PROJECT_TENANT, cell=project_cell)
    assert get_str(project_enqueue, "status") == "pending"

    worker_token = _token(
        permissions=("worker:execute", "worker:read"),
        tenants=(_PROJECT_TENANT,),
    )
    from contextunity.core.sdk import WorkerClient

    worker = WorkerClient(host=_WORKER_URL, token=worker_token)
    try:
        started = await worker.start_workflow(
            workflow_type="EmbeddingEnrichmentSweepWorkflow",
            task_queue="embedding-enrichment",
        )
        if not is_json_dict(started):
            pytest.fail("Worker start_workflow did not return a JSON object")
        workflow_id = get_required_str(started, "workflow_id", label="workflow_id")
        await _wait_workflow_completed(
            host=_WORKER_URL,
            token=worker_token,
            workflow_id=workflow_id,
        )
    finally:
        await worker.close()

    path_t = await _status(tenant_id=_PROJECT_TENANT, cell=project_cell)
    assert get_str(path_t, "status") == "ready"
    assert path_t["vector_present"] is True

    evidence = {
        "path_t": {
            "tenant": _PROJECT_TENANT,
            "status": get_str(path_t, "status"),
            "vector_present": path_t["vector_present"],
        },
    }
    print(json.dumps(evidence, sort_keys=True))
