"""Thin Temporal adapter for the Brain-owned Consolidation Workflow."""

from __future__ import annotations

from datetime import timedelta

from contextunity.core.consolidation import ConsolidationJob, ConsolidationWorkerResult
from contextunity.worker.core.registry import WorkerRegistry
from pydantic import BaseModel, ConfigDict, Field
from temporalio import activity, workflow
from temporalio.common import RetryPolicy

from .consolidation_runtime import run_consolidation_cycle


class ConsolidationWorkflowInput(BaseModel):
    """Worker-private, replay-stable input for one Temporal consolidation run."""

    model_config = ConfigDict(extra="forbid", frozen=True)

    job: ConsolidationJob
    max_activity_attempts: int = Field(ge=1, le=3)


def consolidation_temporal_input(job: ConsolidationJob) -> ConsolidationWorkflowInput:
    """Resolve the C0 activity retry budget after public job validation."""
    from contextunity.worker.config import get_config

    config = get_config()
    if not config.consolidation_cycle.enabled or job.tenant_id not in config.tenant_ids:
        raise ValueError("ConsolidationWorkflow is disabled by Worker policy")
    return ConsolidationWorkflowInput(
        job=job,
        max_activity_attempts=config.consolidation_cycle.max_activity_attempts,
    )


@activity.defn(name="contextunity.worker.consolidation.run")
async def run_consolidation_activity(job: ConsolidationJob) -> ConsolidationWorkerResult:
    """Run one idempotent, engine-neutral consolidation activity body."""
    return await run_consolidation_cycle(job)


@workflow.defn(name="ConsolidationWorkflow")
class ConsolidationWorkflow:
    """Temporal wrapper that delegates consolidation execution to one activity."""

    @workflow.run
    async def run(self, request: ConsolidationWorkflowInput) -> ConsolidationWorkerResult:
        """Execute the bounded activity with an explicit Temporal deadline."""
        return await workflow.execute_activity(
            run_consolidation_activity,
            args=[request.job],
            start_to_close_timeout=timedelta(minutes=5),
            retry_policy=RetryPolicy(maximum_attempts=request.max_activity_attempts),
        )


def register_all(registry: WorkerRegistry) -> None:
    """Register the Consolidation Workflow and its only execution activity."""
    registry.register(
        name="consolidation",
        queue="consolidation",
        workflows=[ConsolidationWorkflow],
        activities=[run_consolidation_activity],
    )


__all__ = (
    "ConsolidationJob",
    "ConsolidationWorkflow",
    "ConsolidationWorkflowInput",
    "ConsolidationWorkerResult",
    "consolidation_temporal_input",
    "register_all",
    "run_consolidation_activity",
    "run_consolidation_cycle",
)
