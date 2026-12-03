"""
Temporal Worker Factory.

Creates and runs Temporal workers based on registered modules.
"""

from __future__ import annotations

import asyncio

from contextunity.core import get_contextunit_logger
from contextunity.core.exceptions import ConfigurationError
from contextunity.worker.core.exceptions import WorkerValidationError
from contextunity.worker.types import ActivityCallable, WorkflowClass
from temporalio.client import Client
from temporalio.worker import Worker

from .registry import get_registry

logger = get_contextunit_logger(__name__)


async def get_temporal_client(host: str | None = None) -> Client:
    """Get Temporal client connection (host from config if not provided)."""
    if host is None:
        from ..config import get_config

        host = get_config().temporal_host
    from .temporal_client import connect_temporal_client

    return await connect_temporal_client(host)


async def create_worker(
    client: Client,
    queue: str,
    workflows: list[WorkflowClass] | None = None,
    activities: list[ActivityCallable] | None = None,
) -> Worker:
    """Create a Temporal worker for one task queue."""
    from temporalio.worker.workflow_sandbox import SandboxedWorkflowRunner, SandboxRestrictions

    return Worker(
        client,
        task_queue=queue,
        workflows=workflows or [],
        activities=activities or [],
        workflow_runner=SandboxedWorkflowRunner(
            restrictions=SandboxRestrictions.default.with_passthrough_modules("contextunity")
        ),
    )


async def run_workers(
    modules: list[str] | None = None,
    temporal_host: str | None = None,
) -> None:
    """Run Temporal workers for specified modules."""
    registry = get_registry()
    registry.discover_plugins()

    selected_modules = frozenset(modules) if modules else None
    if modules:
        known = {m.name for m in registry.get_all_modules()}
        unknown_modules = sorted(set(modules) - known)
        if unknown_modules:
            unknown_names = ", ".join(unknown_modules)
            raise WorkerValidationError(f"Unknown worker module(s): {unknown_names}")

    queues = registry.get_queues()

    if not queues:
        raise ConfigurationError("No enabled worker queues are registered")

    client = await get_temporal_client(temporal_host)

    from contextunity.worker.config import get_config
    from contextunity.worker.jobs.embedding_enrichment import (
        EmbeddingEnrichmentSweepWorkflow,
    )
    from contextunity.worker.jobs.embedding_enrichment_runtime import workflow_request_for_tenant
    from contextunity.worker.jobs.memory_synthesis import MemorySynthesisWorkflow
    from contextunity.worker.jobs.memory_synthesis_runtime import (
        workflow_request_for_tenant as synthesis_request_for_tenant,
    )
    from contextunity.worker.schedules import ScheduleOverlap, create_schedule

    cfg = get_config()
    tenants = list(cfg.tenant_ids)
    if cfg.embedding_enrichment.enabled and (selected_modules is None or "embedding-enrichment" in selected_modules):
        for tenant in tenants:
            await create_schedule(
                client,
                f"embedding-enrichment-{tenant}",
                EmbeddingEnrichmentSweepWorkflow.__name__,
                "embedding-enrichment",
                cfg.embedding_enrichment.schedule_cron,
                args=[workflow_request_for_tenant(tenant).model_dump()],
                overlap=ScheduleOverlap.SKIP,
            )

    synthesis_scheduled = (
        cfg.memory_synthesis_enabled
        and cfg.memory_synthesis_trigger_mode in {"scheduled", "threshold"}
        and (selected_modules is None or "memory-synthesis" in selected_modules)
    )
    if synthesis_scheduled:
        for tenant in (item for item in tenants if not item.startswith("_")):
            await create_schedule(
                client,
                f"memory-synthesis-{tenant}",
                MemorySynthesisWorkflow.__name__,
                "memory-synthesis",
                cfg.memory_synthesis_schedule_cron,
                args=[synthesis_request_for_tenant(tenant)],
                overlap=ScheduleOverlap.SKIP,
            )

    workers: list[Worker] = []
    for queue, queue_modules in queues.items():
        if selected_modules is not None:
            queue_modules = [m for m in queue_modules if m.name in selected_modules]
            if not queue_modules:
                continue

        workflows: list[WorkflowClass] = []
        activities: list[ActivityCallable] = []
        for mod in queue_modules:
            workflows.extend(mod.workflows)
            activities.extend(mod.activities)

        if workflows or activities:
            worker = await create_worker(client, queue, workflows, activities)
            workers.append(worker)
            logger.info("Created worker for queue: %s", queue)
            logger.info("  Workflows: %s", [w.__name__ for w in workflows])
            logger.info("  Activities: %s", [a.__name__ for a in activities])

    if not workers:
        raise ConfigurationError("No workers were created from enabled worker modules")

    logger.info("--- Starting %d worker(s) ---", len(workers))
    # Mesh identity is gRPC "worker" only (no separate worker-temporal registration).
    _ = await asyncio.gather(*[w.run() for w in workers])


__all__ = ["create_worker", "get_temporal_client", "run_workers"]
