"""Temporal engine boundary tests."""

from __future__ import annotations

from types import SimpleNamespace
from unittest.mock import AsyncMock, MagicMock

import pytest
from contextunity.worker.core.exceptions import WorkerValidationError
from contextunity.worker.engines.huey_engine import HueyEngine
from contextunity.worker.engines.temporal_engine import TemporalEngine
from contextunity.worker.jobs.embedding_enrichment_contracts import (
    EmbeddingEnrichmentWorkflowRequest,
)


@pytest.mark.asyncio
async def test_embedding_start_uses_operator_retry_policy_and_queue(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """StartWorkflow cannot inject retry settings or a different queue."""
    import contextunity.worker.config as config

    monkeypatch.setattr(
        config,
        "get_config",
        lambda: SimpleNamespace(embedding_enrichment=SimpleNamespace(max_attempts=3, initial_backoff_seconds=1.0)),
    )
    client = MagicMock()
    client.start_workflow = AsyncMock(return_value=SimpleNamespace(id="workflow-1", result_run_id="run-1"))
    engine = TemporalEngine("temporal:7233")
    engine._client = client
    unit = MagicMock()
    unit.unit_id = "unit-1"

    await engine.start_workflow(
        unit=unit,
        workflow_type="EmbeddingEnrichmentSweepWorkflow",
        tenant_id="tenant-a",
        task_queue="caller-controlled",
        workflow_args=[{"tenant_id": "tenant-a"}],
    )

    client.start_workflow.assert_awaited_once_with(
        "EmbeddingEnrichmentSweepWorkflow",
        args=[
            EmbeddingEnrichmentWorkflowRequest(
                tenant_id="tenant-a",
                max_attempts=3,
                initial_backoff_seconds=1.0,
            )
        ],
        id="tenant-a:platform:EmbeddingEnrichmentSweepWorkflow-unit-1",
        task_queue="embedding-enrichment",
    )


@pytest.mark.asyncio
async def test_embedding_start_rejects_caller_retry_override(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    import contextunity.worker.config as config

    monkeypatch.setattr(
        config,
        "get_config",
        lambda: SimpleNamespace(embedding_enrichment=SimpleNamespace(max_attempts=3, initial_backoff_seconds=1.0)),
    )
    engine = TemporalEngine("temporal:7233")
    engine._client = MagicMock()

    with pytest.raises(WorkerValidationError, match="no caller-controlled settings"):
        await engine.start_workflow(
            unit=SimpleNamespace(unit_id="unit-1"),
            workflow_type="EmbeddingEnrichmentSweepWorkflow",
            tenant_id="tenant-a",
            task_queue="caller-controlled",
            workflow_args=[{"max_attempts": 10}],
        )


@pytest.mark.asyncio
async def test_memory_synthesis_rejects_payload_tenant_mismatch() -> None:
    engine = TemporalEngine("temporal:7233")
    engine._client = MagicMock()

    with pytest.raises(WorkerValidationError, match="authorized tenant"):
        await engine.start_workflow(
            unit=SimpleNamespace(unit_id="unit-1"),
            workflow_type="MemorySynthesisWorkflow",
            tenant_id="tenant-a",
            task_queue="caller-controlled",
            workflow_args=[{"tenant_id": "tenant-b"}],
        )


@pytest.mark.asyncio
async def test_completed_status_returns_structured_domain_result() -> None:
    handle = MagicMock()
    handle.describe = AsyncMock(return_value=SimpleNamespace(status=SimpleNamespace(name="COMPLETED")))
    handle.result = AsyncMock(return_value={"status": "skipped", "tenant_id": "tenant-a", "reason": "disabled"})
    client = MagicMock()
    client.get_workflow_handle.return_value = handle
    engine = TemporalEngine("temporal:7233")
    engine._client = client

    result = await engine.get_task_status("workflow-1")

    assert result == {
        "workflow_id": "workflow-1",
        "status": "skipped",
        "execution_status": "completed",
        "engine": "temporal",
        "result": {"status": "skipped", "tenant_id": "tenant-a", "reason": "disabled"},
    }


@pytest.mark.asyncio
async def test_completed_domain_envelope_matches_huey(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    domain_result = {"status": "skipped", "tenant_id": "tenant-a", "reason": "disabled"}
    monkeypatch.setattr(
        "contextunity.worker.jobs.workflow_dispatch.run_prepared_workflow",
        AsyncMock(return_value=domain_result),
    )
    huey_result = await HueyEngine().start_workflow(
        unit=SimpleNamespace(unit_id="unit-1"),
        workflow_type="MemorySynthesisWorkflow",
        tenant_id="tenant-a",
        task_queue="caller-controlled",
        workflow_args=[{"tenant_id": "tenant-a"}],
    )

    handle = MagicMock()
    handle.describe = AsyncMock(return_value=SimpleNamespace(status=SimpleNamespace(name="COMPLETED")))
    handle.result = AsyncMock(return_value=domain_result)
    client = MagicMock()
    client.get_workflow_handle.return_value = handle
    temporal = TemporalEngine("temporal:7233")
    temporal._client = client
    temporal_result = await temporal.get_task_status("workflow-1")

    for key in ("status", "execution_status", "result"):
        assert temporal_result[key] == huey_result[key]
