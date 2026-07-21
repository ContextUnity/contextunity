"""PATH L Huey engine: shared run_* dispatch, no simulate-success."""

from __future__ import annotations

from types import SimpleNamespace
from unittest.mock import AsyncMock, MagicMock
from uuid import uuid4

import pytest
from contextunity.core.exceptions import ConfigurationError
from contextunity.worker.core.exceptions import WorkerValidationError
from contextunity.worker.engines.huey_engine import HueyEngine
from contextunity.worker.jobs.embedding_enrichment_contracts import (
    EmbeddingEnrichmentResult,
    EmbeddingEnrichmentWorkflowRequest,
)
from contextunity.worker.jobs.memory_synthesis_contracts import MemorySynthesisResult
from contextunity.worker.jobs.workflow_dispatch import (
    registered_workflow_types,
    run_registered_workflow,
)
from memory_synthesis_helpers import (
    FakeBrain,
    configure_memory_synthesis_env,
    conversation_record,
    reset_memory_synthesis_env,
)


def _unit() -> MagicMock:
    unit = MagicMock()
    unit.unit_id = uuid4()
    return unit


@pytest.mark.asyncio
async def test_huey_start_workflow_runs_memory_synthesis_core(monkeypatch: pytest.MonkeyPatch) -> None:
    """StartWorkflow must call run_memory_synthesis and return its wire result."""
    expected = MemorySynthesisResult(
        status="skipped",
        tenant_id="acme",
        run_id="run-1",
        reason="disabled",
    )
    run_mock = AsyncMock(return_value=expected)
    monkeypatch.setattr(
        "contextunity.worker.jobs.memory_synthesis_runtime.run_memory_synthesis",
        run_mock,
    )

    engine = HueyEngine()
    payload = {
        "tenant_id": "acme",
        "trigger_mode": "admin",
        "older_than_days": 30,
        "batch_size": 10,
    }
    result = await engine.start_workflow(
        unit=_unit(),
        workflow_type="MemorySynthesisWorkflow",
        tenant_id="acme",
        task_queue="memory-synthesis",
        workflow_args=[payload],
    )

    assert result["status"] == "skipped"
    assert result["engine"] == "huey"
    assert result["result"] == expected.model_dump()
    run_mock.assert_awaited_once()
    request = run_mock.await_args.args[0]
    assert request.tenant_id == "acme"
    assert request.trigger_mode == "admin"

    status = await engine.get_task_status(str(result["workflow_id"]))
    assert status["status"] == "skipped"
    assert status["result"] == expected.model_dump()


@pytest.mark.asyncio
async def test_huey_memory_synthesis_executes_shared_runtime_side_effects(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """PATH L dispatch must execute the shared runtime, not only resolve its name."""
    configure_memory_synthesis_env(monkeypatch, tenants="acme")

    class OwnedBrain(FakeBrain):
        async def close(self) -> None:
            return None

    record = conversation_record("record-1", metadata={"synapse_ids": ["syn-1"]})
    brain = OwnedBrain([record])
    monkeypatch.setattr(
        "contextunity.worker.jobs.memory_synthesis_runtime.create_brain_client",
        lambda **_kwargs: brain,
    )

    try:
        result = await HueyEngine().start_workflow(
            unit=_unit(),
            workflow_type="MemorySynthesisWorkflow",
            tenant_id="acme",
            task_queue="memory-synthesis",
            workflow_args=[{"tenant_id": "acme", "trigger_mode": "admin"}],
        )
    finally:
        reset_memory_synthesis_env()

    assert result["status"] == "completed"
    domain_result = result["result"]
    assert isinstance(domain_result, dict)
    assert domain_result["status"] == "completed"
    assert brain.upserts
    assert brain.q_updates
    assert brain.cleanup_conversation_record_ids == [str(record.record_id)]
    assert brain.prune_calls == 1


@pytest.mark.asyncio
async def test_huey_start_workflow_runs_embedding_core(monkeypatch: pytest.MonkeyPatch) -> None:
    """EmbeddingEnrichmentSweepWorkflow dispatches to run_embedding_enrichment."""
    expected = EmbeddingEnrichmentResult(
        status="skipped",
        tenant_id="acme",
        reason="disabled",
    )
    run_mock = AsyncMock(return_value=expected)
    monkeypatch.setattr(
        "contextunity.worker.jobs.embedding_enrichment_runtime.run_embedding_enrichment",
        run_mock,
    )

    engine = HueyEngine()
    result = await engine.start_workflow(
        unit=_unit(),
        workflow_type="EmbeddingEnrichmentSweepWorkflow",
        tenant_id="acme",
        task_queue="embedding-enrichment",
        workflow_args=[{"tenant_id": "acme"}],
    )

    assert result["status"] == "skipped"
    assert result["engine"] == "huey"
    assert result["result"] == expected.model_dump()
    run_mock.assert_awaited_once()
    request = run_mock.await_args.args[0]
    assert isinstance(request, EmbeddingEnrichmentWorkflowRequest)
    assert request.tenant_id == "acme"


@pytest.mark.asyncio
async def test_huey_unknown_workflow_type_fail_closed() -> None:
    """Unknown types must not report success."""
    engine = HueyEngine()
    with pytest.raises(WorkerValidationError, match="Unknown workflow type"):
        await engine.start_workflow(
            unit=_unit(),
            workflow_type="NotARealWorkflow",
            tenant_id="acme",
            task_queue="default",
            workflow_args=[],
        )


@pytest.mark.asyncio
async def test_huey_get_task_status_unknown_id_is_not_completed() -> None:
    """Missing workflow ids stay unknown — never invent completed."""
    engine = HueyEngine()
    status = await engine.get_task_status("missing-id")
    assert status["status"] == "unknown"
    assert status["engine"] == "huey"
    assert status["error"] == "unknown_workflow_id"


@pytest.mark.asyncio
async def test_huey_register_schedules_fail_closed() -> None:
    """Non-empty schedule registration must fail closed on PATH L."""
    engine = HueyEngine()
    with pytest.raises(ConfigurationError, match="RegisterSchedules is not supported on PATH L"):
        await engine.register_schedules(
            project_id="proj",
            tenant_id="acme",
            schedules=[{"schedule_id": "s1", "workflow_name": "X", "task_queue": "q", "cron": "* * * * *"}],
        )


@pytest.mark.asyncio
async def test_huey_register_schedules_empty_is_noop() -> None:
    engine = HueyEngine()
    assert await engine.register_schedules("proj", "acme", []) == 0


@pytest.mark.asyncio
async def test_dispatch_rejects_non_object_payload() -> None:
    with pytest.raises(WorkerValidationError, match="JSON object"):
        await run_registered_workflow(
            "MemorySynthesisWorkflow",
            ["not-a-dict"],
            tenant_id="acme",
        )


@pytest.mark.asyncio
async def test_memory_synthesis_dispatch_rejects_payload_tenant_mismatch() -> None:
    with pytest.raises(WorkerValidationError, match="authorized tenant"):
        await run_registered_workflow(
            "MemorySynthesisWorkflow",
            [{"tenant_id": "tenant-b"}],
            tenant_id="tenant-a",
        )


@pytest.mark.asyncio
async def test_embedding_dispatch_rejects_caller_retry_overrides() -> None:
    """Embedding retry policy remains operator-owned on PATH L."""
    with pytest.raises(WorkerValidationError, match="no caller-controlled settings"):
        await run_registered_workflow(
            "EmbeddingEnrichmentSweepWorkflow",
            [{"max_attempts": 10}],
            tenant_id="acme",
        )


def test_registered_types_cover_phase3_platform_jobs() -> None:
    types = registered_workflow_types()
    assert "MemorySynthesisWorkflow" in types
    assert "EmbeddingEnrichmentSweepWorkflow" in types


@pytest.mark.asyncio
async def test_run_embedding_enrichment_retry_then_ready(monkeypatch: pytest.MonkeyPatch, tmp_path) -> None:
    """Shared core orchestrates claim → retryable → ready without Temporal."""
    from contextunity.worker.jobs.embedding_enrichment_runtime import run_embedding_enrichment

    class _Brain:
        def __init__(self) -> None:
            self.attempts = 0

        async def claim_cell_embedding_jobs(self, *, tenant_id: str, limit: int):
            return [
                {
                    "job_id": "job-1",
                    "cell_id": "cell-1",
                    "content_hash": "sha256:one",
                    "profile": "default",
                    "lease_id": "lease-1",
                    "attempt": 1,
                }
            ]

        async def embed_claimed_cell(self, *, tenant_id: str, job_id: str, lease_id: str):
            self.attempts += 1
            if self.attempts == 1:
                return {"status": "retryable", "error_code": "provider_failure"}
            return {"status": "ready"}

        async def fail_cell_embedding_job(self, **kwargs):
            raise AssertionError("should not fail after ready")

    import contextunity.worker.config as config

    monkeypatch.setattr(
        config,
        "get_config",
        lambda: SimpleNamespace(
            embedding_enrichment=SimpleNamespace(
                enabled=True,
                batch_size=1,
                max_attempts=3,
                initial_backoff_seconds=0.0,
                dlq_path=str(tmp_path / "dlq.jsonl"),
            ),
            worker_tenants="tenant-a",
            brain_url="unused",
        ),
    )

    sleeps: list[float] = []

    async def _sleep(seconds: float) -> None:
        sleeps.append(seconds)

    brain = _Brain()
    result = await run_embedding_enrichment(
        EmbeddingEnrichmentWorkflowRequest(
            tenant_id="tenant-a",
            max_attempts=3,
            initial_backoff_seconds=0.5,
        ),
        brain=brain,
        sleep=_sleep,
    )

    assert result.status == "completed"
    assert result.claimed == 1
    assert result.ready == 1
    assert result.failed == 0
    assert brain.attempts == 2
    assert sleeps == [0.5]


@pytest.mark.asyncio
async def test_run_embedding_enrichment_terminal_writes_fail(monkeypatch: pytest.MonkeyPatch, tmp_path) -> None:
    from contextunity.worker.jobs.embedding_enrichment_runtime import run_embedding_enrichment

    class _Brain:
        def __init__(self) -> None:
            self.failures: list[str] = []

        async def claim_cell_embedding_jobs(self, *, tenant_id: str, limit: int):
            return [
                {
                    "job_id": "job-1",
                    "cell_id": "cell-1",
                    "content_hash": "sha256:one",
                    "profile": "default",
                    "lease_id": "lease-1",
                    "attempt": 1,
                }
            ]

        async def embed_claimed_cell(self, *, tenant_id: str, job_id: str, lease_id: str):
            return {"status": "retryable", "error_code": "dimension_mismatch"}

        async def fail_cell_embedding_job(self, *, tenant_id: str, job_id: str, lease_id: str, error_code: str):
            self.failures.append(error_code)
            return {"status": "failed"}

    import contextunity.worker.config as config

    monkeypatch.setattr(
        config,
        "get_config",
        lambda: SimpleNamespace(
            embedding_enrichment=SimpleNamespace(
                enabled=True,
                batch_size=1,
                max_attempts=3,
                initial_backoff_seconds=0.0,
                dlq_path=str(tmp_path / "dlq.jsonl"),
            ),
            worker_tenants="tenant-a",
            brain_url="unused",
        ),
    )

    brain = _Brain()
    result = await run_embedding_enrichment(
        EmbeddingEnrichmentWorkflowRequest(
            tenant_id="tenant-a",
            max_attempts=3,
            initial_backoff_seconds=0.1,
        ),
        brain=brain,
        sleep=AsyncMock(),
    )

    assert result.status == "completed"
    assert result.failed == 1
    assert result.dlq_events == 1
    assert brain.failures == ["dimension_mismatch"]
    assert "embedding_generation_failed" in (tmp_path / "dlq.jsonl").read_text(encoding="utf-8")


pytestmark = pytest.mark.unit
