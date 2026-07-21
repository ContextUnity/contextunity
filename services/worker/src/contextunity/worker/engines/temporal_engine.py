"""Temporal task execution engine."""

from __future__ import annotations

from typing import TYPE_CHECKING, override

from contextunity.core import ContextUnit, get_contextunit_logger
from contextunity.core.types import ContextUnitPayload, is_object_dict
from pydantic import BaseModel

from .base import BaseTaskEngine

if TYPE_CHECKING:
    from temporalio.client import Client

logger = get_contextunit_logger(__name__)


def _normalize_workflow_result(value: object) -> ContextUnitPayload:
    """Normalize Temporal's decoded domain result to the shared L3 payload."""
    if isinstance(value, BaseModel):
        value = value.model_dump()
    if not is_object_dict(value):
        raise TypeError("Workflow result must be an object payload")
    return value


class TemporalEngine(BaseTaskEngine):
    """Task engine backed by Temporal.io (Production standard)."""

    temporal_host: str
    _client: Client | None

    def __init__(self, temporal_host: str) -> None:
        """Initialize the Temporal.io execution engine."""
        self.temporal_host = temporal_host
        self._client = None

    async def _get_client(self) -> Client:
        """Get or create Temporal client."""
        if self._client is None:
            from contextunity.worker.core.temporal_client import connect_temporal_client

            self._client = await connect_temporal_client(self.temporal_host)
        return self._client

    @override
    async def start_workflow(
        self,
        unit: ContextUnit,
        workflow_type: str,
        tenant_id: str,
        task_queue: str,
        workflow_args: list[object],
        **kwargs: object,
    ) -> ContextUnitPayload:
        """Start a durable workflow in Temporal."""
        resource_prefix = kwargs.get("resource_prefix")
        if not isinstance(resource_prefix, str) or not resource_prefix:
            resource_prefix = f"{tenant_id}:platform:"
        from contextunity.worker.jobs.workflow_dispatch import prepare_registered_workflow

        invocation = prepare_registered_workflow(
            workflow_type,
            workflow_args,
            tenant_id=tenant_id,
        )
        workflow_type = invocation.workflow_type
        task_queue = invocation.task_queue
        workflow_args = [invocation.request]
        client = await self._get_client()

        logger.info("Starting workflow '%s' on queue '%s' via Temporal", workflow_type, task_queue)
        handle = await client.start_workflow(
            workflow_type,
            args=workflow_args,
            id=f"{resource_prefix}{workflow_type}-{unit.unit_id}",
            task_queue=task_queue,
        )

        return {
            "workflow_id": handle.id,
            "run_id": handle.result_run_id,
            "status": "started",
            "engine": "temporal",
        }

    @override
    async def get_task_status(self, workflow_id: str) -> ContextUnitPayload:
        """Get workflow status from Temporal."""
        client = await self._get_client()
        handle = client.get_workflow_handle(workflow_id)
        description = await handle.describe()

        status_map = {
            "RUNNING": "running",
            "COMPLETED": "completed",
            "FAILED": "failed",
            "CANCELLED": "cancelled",
            "TERMINATED": "terminated",
            "CONTINUED_AS_NEW": "running",
            "TIMED_OUT": "failed",
        }

        raw_status = description.status
        status = status_map.get(raw_status.name if raw_status else "", "unknown")

        payload: ContextUnitPayload = {
            "workflow_id": workflow_id,
            "status": status,
            "engine": "temporal",
        }

        if status == "completed":
            try:
                result = _normalize_workflow_result(await handle.result())
                payload["execution_status"] = "completed"
                payload["result"] = result
                domain_status = result.get("status")
                if isinstance(domain_status, str):
                    payload["status"] = domain_status
            except Exception:
                logger.exception("Failed to read completed workflow result")
                payload["status"] = "failed"
                payload["execution_status"] = "completed"
                payload["error"] = "invalid_workflow_result"

        if status == "failed":
            payload["error"] = "workflow_failed"

        return payload

    @override
    async def register_schedules(
        self,
        project_id: str,
        tenant_id: str,
        schedules: list[ContextUnitPayload],
    ) -> int:
        """Register schedules in Temporal."""
        _ = project_id, tenant_id
        client = await self._get_client()
        from contextunity.worker.jobs.workflow_dispatch import prepare_registered_workflow
        from contextunity.worker.schedules import create_schedule, schedule_config_from_wire

        registered_count = 0
        for sched_data in schedules:
            try:
                config = schedule_config_from_wire(sched_data)
                invocation = prepare_registered_workflow(
                    config.workflow_name,
                    list(config.args or []),
                    tenant_id=tenant_id,
                )
                schedule_id = f"{tenant_id}:{project_id}:{config.schedule_id}"
                _ = await create_schedule(
                    client,
                    schedule_id=schedule_id,
                    workflow=invocation.workflow_type,
                    task_queue=invocation.task_queue,
                    cron=config.cron,
                    args=[invocation.request.model_dump(mode="json")],
                    workflow_id=f"{tenant_id}:{project_id}:{config.schedule_id}-scheduled",
                )
                registered_count += 1
            except Exception as exc:
                sched_id = sched_data.get("id")
                logger.error("Failed to register schedule %s: %s", sched_id, exc)

        return registered_count
