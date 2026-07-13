"""Memory Synthesis Workflow foundation for Phase 3 M06."""

from __future__ import annotations

from datetime import timedelta

from contextunity.core.types import ContextUnitPayload
from contextunity.worker.core.registry import WorkerRegistry
from temporalio import activity, workflow
from temporalio.common import RetryPolicy

from .memory_synthesis_contracts import MemorySynthesisCandidate, MemorySynthesisRequest, MemorySynthesisResult
from .memory_synthesis_extract import dedupe_candidates, extract_candidate_cells
from .memory_synthesis_runtime import (
    default_cli_tenant,
    reset_tenant_round_robin,
    run_memory_synthesis,
    run_to_wire,
)

_ACTIVITY_RETRY = RetryPolicy(maximum_attempts=1)


@activity.defn(name="contextunity.worker.memory_synthesis.run")
async def run_memory_synthesis_activity(request: MemorySynthesisRequest) -> ContextUnitPayload:
    """Temporal activity wrapper for one Memory Synthesis run."""
    return run_to_wire(await run_memory_synthesis(request))


@workflow.defn(name="MemorySynthesisWorkflow")
class MemorySynthesisWorkflow:
    """Temporal workflow that executes bounded memory synthesis as one activity."""

    @workflow.run
    async def run(self, request: MemorySynthesisRequest) -> ContextUnitPayload:
        """Run one Memory Synthesis workflow instance."""
        return await workflow.execute_activity(
            run_memory_synthesis_activity,
            args=[request],
            start_to_close_timeout=timedelta(minutes=10),
            retry_policy=_ACTIVITY_RETRY,
        )


def register_all(registry: WorkerRegistry) -> None:
    """Register Memory Synthesis workflow and activity."""
    registry.register(
        name="memory-synthesis",
        queue="memory-synthesis",
        workflows=[MemorySynthesisWorkflow],
        activities=[run_memory_synthesis_activity],
    )


__all__ = [
    "MemorySynthesisCandidate",
    "MemorySynthesisRequest",
    "MemorySynthesisResult",
    "MemorySynthesisWorkflow",
    "dedupe_candidates",
    "default_cli_tenant",
    "extract_candidate_cells",
    "register_all",
    "reset_tenant_round_robin",
    "run_memory_synthesis",
    "run_memory_synthesis_activity",
    "run_to_wire",
]
