"""PATH L Huey engine: shared run_* dispatch, no simulate-success."""

from __future__ import annotations

from typing import Never
from uuid import UUID, uuid4

import pytest
from contextunity.core.config import reset_core_config
from contextunity.core.consolidation import ConsolidationJob, ConsolidationRequest
from contextunity.core.exceptions import ConfigurationError
from contextunity.core.narrowing import as_json_dict, as_str
from contextunity.core.sdk import ContextUnit
from contextunity.core.search_cells import SearchScope
from contextunity.core.types import ContextUnitPayload, JsonDict
from contextunity.worker.config import ConsolidationCycleConfig, WorkerConfig, reset_config, set_config
from contextunity.worker.core.exceptions import WorkerValidationError
from contextunity.worker.engines.huey_engine import HueyEngine
from contextunity.worker.jobs.workflow_dispatch import RegisteredWorkflowInvocation, run_registered_workflow

pytestmark = pytest.mark.unit


def _unit() -> ContextUnit:
    return ContextUnit(payload={})


def _consolidation_payload() -> ContextUnitPayload:
    """Build a Brain-issued request payload admitted by the C0 Worker gate."""
    request = ConsolidationRequest(
        operation_id=uuid4(),
        scope=SearchScope(mode="tenant"),
    )
    job = ConsolidationJob(
        run_id=uuid4(),
        tenant_id="acme",
        project_id="project-a",
        request=request,
        plan_digest=request.canonical_digest(),
    )
    return job.model_dump(mode="json")


async def _dispatch_workflow(
    engine: HueyEngine,
    *,
    workflow_type: str,
    task_queue: str,
    workflow_args: list[object],
) -> ContextUnitPayload:
    return await engine.start_workflow(
        unit=_unit(),
        workflow_type=workflow_type,
        tenant_id="acme",
        task_queue=task_queue,
        workflow_args=workflow_args,
    )


@pytest.mark.asyncio
@pytest.mark.parametrize(
    ("workflow_type, task_queue, workflow_args"),
    [
        pytest.param(
            "MemorySynthesisWorkflow",
            "memory-synthesis",
            [{"tenant_id": "acme", "trigger_mode": "admin"}],
            id="memory-synthesis",
        ),
        pytest.param(
            "EmbeddingEnrichmentSweepWorkflow",
            "embedding-enrichment",
            [{"tenant_id": "acme"}],
            id="embedding-enrichment",
        ),
    ],
)
async def test_huey_start_workflow_runs_registered_core(
    monkeypatch: pytest.MonkeyPatch,
    workflow_type: str,
    task_queue: str,
    workflow_args: list[object],
) -> None:
    """Registered PATH L workflows return the real disabled-runtime result."""
    monkeypatch.setenv("WORKER_MEMORY_SYNTHESIS_ENABLED", "false")
    monkeypatch.setenv("WORKER_EMBEDDING_ENRICHMENT_ENABLED", "false")
    reset_config()
    reset_core_config()

    engine = HueyEngine()
    result = await _dispatch_workflow(
        engine,
        workflow_type=workflow_type,
        task_queue=task_queue,
        workflow_args=workflow_args,
    )

    assert as_str(result["status"]) == "skipped"
    assert as_str(result["engine"]) == "huey"
    domain_result = as_json_dict(result["result"])
    assert as_str(domain_result["status"]) == "skipped"
    assert as_str(domain_result["tenant_id"]) == "acme"
    assert as_str(domain_result["reason"]) == "disabled"
    status = await engine.get_task_status(as_str(result["workflow_id"]))
    assert as_str(status["status"]) == "skipped"
    assert as_json_dict(status["result"]) == domain_result


@pytest.mark.asyncio
async def test_huey_start_workflow_persists_runtime_failure(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Enabled registered execution stores an honest public runtime failure."""
    monkeypatch.setenv("WORKER_EMBEDDING_ENRICHMENT_ENABLED", "true")
    monkeypatch.setenv("WORKER_TENANTS", "acme")
    reset_config()
    reset_core_config()

    def unavailable_brain_client(**_: object) -> Never:
        raise RuntimeError("brain unavailable")

    monkeypatch.setattr(
        "contextunity.worker.jobs.embedding_enrichment_runtime.create_brain_client",
        unavailable_brain_client,
    )
    engine = HueyEngine()
    result = await _dispatch_workflow(
        engine,
        workflow_type="EmbeddingEnrichmentSweepWorkflow",
        task_queue="embedding-enrichment",
        workflow_args=[{"tenant_id": "acme"}],
    )

    assert as_str(result["status"]) == "failed"
    assert as_str(result["execution_status"]) == "failed"
    assert as_str(result["engine"]) == "huey"
    assert as_str(result["error"]) == "workflow_failed"
    status = await engine.get_task_status(as_str(result["workflow_id"]))
    assert as_str(status["status"]) == "failed"
    assert as_str(status["error"]) == "workflow_failed"
    assert status == result


@pytest.mark.asyncio
async def test_huey_duplicate_consolidation_identity_reattaches_within_one_process(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """A retried stable identity never executes the local shared body twice."""
    dispatched: list[str] = []

    async def _run_once(invocation: RegisteredWorkflowInvocation) -> ContextUnitPayload:
        dispatched.append(invocation.workflow_type)
        return {"status": "no_change"}

    monkeypatch.setattr("contextunity.worker.jobs.workflow_dispatch.run_prepared_workflow", _run_once)
    engine = HueyEngine()
    identity = UUID("22222222-2222-4222-8222-222222222222")
    set_config(
        WorkerConfig(
            worker_tenants="acme",
            consolidation_cycle=ConsolidationCycleConfig(enabled=True),
        )
    )
    job_payload = _consolidation_payload()
    try:
        first = await engine.start_workflow(
            unit=_unit(),
            workflow_type="ConsolidationWorkflow",
            tenant_id="acme",
            task_queue="caller-controlled",
            workflow_args=[job_payload],
            resource_prefix="acme:project-a:",
            workflow_identity=str(identity),
        )
        replay = await engine.start_workflow(
            unit=_unit(),
            workflow_type="ConsolidationWorkflow",
            tenant_id="acme",
            task_queue="caller-controlled",
            workflow_args=[job_payload],
            resource_prefix="acme:project-a:",
            workflow_identity=str(identity),
        )
        set_config(WorkerConfig(worker_tenants="acme"))
        with pytest.raises(WorkerValidationError, match="disabled by Worker policy"):
            await engine.start_workflow(
                unit=_unit(),
                workflow_type="ConsolidationWorkflow",
                tenant_id="acme",
                task_queue="caller-controlled",
                workflow_args=[job_payload],
                resource_prefix="acme:project-a:",
                workflow_identity=str(identity),
            )
    finally:
        reset_config()

    workflow_id = f"acme:project-a:ConsolidationWorkflow-{identity}"
    assert dispatched == ["ConsolidationWorkflow"]
    assert first["workflow_id"] == workflow_id
    assert replay == {**first, "reattached": True}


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
    assert as_str(status["status"]) == "unknown"
    assert as_str(status["engine"]) == "huey"
    assert as_str(status["error"]) == "unknown_workflow_id"


@pytest.mark.asyncio
async def test_huey_register_schedules_fail_closed() -> None:
    """Non-empty schedule registration must fail closed on PATH L."""
    engine = HueyEngine()
    schedules: list[ContextUnitPayload] = [
        {"schedule_id": "s1", "workflow_name": "X", "task_queue": "q", "cron": "* * * * *"}
    ]
    with pytest.raises(ConfigurationError, match="RegisterSchedules is not supported on PATH L"):
        await engine.register_schedules(
            project_id="proj",
            tenant_id="acme",
            schedules=schedules,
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
    mismatch: JsonDict = {"tenant_id": "tenant-b"}
    with pytest.raises(WorkerValidationError, match="authorized tenant"):
        await run_registered_workflow(
            "MemorySynthesisWorkflow",
            [mismatch],
            tenant_id="tenant-a",
        )


@pytest.mark.asyncio
async def test_embedding_dispatch_rejects_caller_retry_overrides() -> None:
    """Embedding retry policy remains operator-owned on PATH L."""
    override: JsonDict = {"max_attempts": 10}
    with pytest.raises(WorkerValidationError, match="no caller-controlled settings"):
        await run_registered_workflow(
            "EmbeddingEnrichmentSweepWorkflow",
            [override],
            tenant_id="acme",
        )
