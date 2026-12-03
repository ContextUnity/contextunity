"""Temporal task execution engine."""

from __future__ import annotations

import asyncio
from typing import TYPE_CHECKING, override
from uuid import UUID

from contextunity.core import ContextUnit, get_contextunit_logger
from contextunity.core.types import ContextUnitPayload, is_object_dict
from contextunity.worker.core.exceptions import WorkerScheduleBusyError, WorkerValidationError
from contextunity.worker.schedules import ScheduleRegistrationMode
from pydantic import BaseModel
from temporalio.common import WorkflowIDReusePolicy
from temporalio.exceptions import WorkflowAlreadyStartedError

from .base import BaseTaskEngine

if TYPE_CHECKING:
    from contextunity.worker.jobs.workflow_dispatch import RegisteredWorkflowInvocation
    from contextunity.worker.schedules import ScheduleConfig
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
        workflow_identity_raw = kwargs.get("workflow_identity")
        if workflow_identity_raw is None:
            workflow_identity = str(unit.unit_id)
        elif not isinstance(workflow_identity_raw, str):
            raise WorkerValidationError("workflow_identity must be a UUID string")
        else:
            try:
                workflow_identity = str(UUID(workflow_identity_raw))
            except ValueError as exc:
                raise WorkerValidationError("workflow_identity must be a UUID string") from exc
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
        workflow_id = f"{resource_prefix}{workflow_type}-{workflow_identity}"
        try:
            handle = await client.start_workflow(
                workflow_type,
                args=workflow_args,
                id=workflow_id,
                task_queue=task_queue,
                id_reuse_policy=WorkflowIDReusePolicy.REJECT_DUPLICATE,
            )
        except WorkflowAlreadyStartedError as exc:
            # A stable Brain run identity makes dispatch retry safe: Temporal
            # owns the existing execution (running or closed), so never start
            # a second one; report the original run instead.
            handle = client.get_workflow_handle(workflow_id)
            return {
                "workflow_id": handle.id,
                "run_id": exc.run_id or handle.result_run_id,
                "status": "started",
                "engine": "temporal",
                "reattached": True,
            }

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
            "CANCELED": "failed",
            "TERMINATED": "failed",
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
        mode: ScheduleRegistrationMode = ScheduleRegistrationMode.UPSERT,
    ) -> int:
        """Validate a batch, then write it under the tenant/project registration lock.

        ``replace`` also deletes every ``tenant:project:`` schedule absent from the
        batch (all of them for an empty batch); ``upsert`` never deletes. A failed
        batch rolls back the schedules it created and re-raises the original error.
        The lock is released on every exit after acquisition.
        """
        from contextunity.worker.jobs.workflow_dispatch import prepare_registered_workflow
        from contextunity.worker.schedules import (
            acquire_registration_lock,
            create_schedule,
            delete_absent_schedules,
            delete_schedule_once,
            is_registration_lock_id,
            release_registration_lock_once,
            schedule_config_from_wire,
        )

        if not project_id or not tenant_id or ":" in project_id or ":" in tenant_id:
            raise WorkerValidationError("Schedule tenant and project IDs must be nonempty names without colons")
        prefix = f"{tenant_id}:{project_id}:"
        prepared_schedules: list[tuple[ScheduleConfig, RegisteredWorkflowInvocation]] = []
        for sched_data in schedules:
            try:
                config = schedule_config_from_wire(sched_data)
                invocation = prepare_registered_workflow(
                    config.workflow_name,
                    list(config.args or []),
                    tenant_id=tenant_id,
                )
            except WorkerValidationError:
                raise
            except ValueError as exc:
                raise WorkerValidationError("Invalid schedule configuration") from exc
            if ":" in config.schedule_id:
                raise WorkerValidationError("Schedule ID must not contain a colon")
            if is_registration_lock_id(f"{prefix}{config.schedule_id}"):
                raise WorkerValidationError("Schedule ID uses a reserved Worker namespace")
            if config.task_queue is not None and config.task_queue != invocation.task_queue:
                raise WorkerValidationError("Schedule task_queue must match the registered workflow queue")
            prepared_schedules.append((config, invocation))

        if not prepared_schedules and mode is ScheduleRegistrationMode.UPSERT:
            return 0
        client = await self._get_client()
        lock_id = await acquire_registration_lock(client, tenant_id, project_id)
        created_schedule_ids: list[str] = []
        try:
            for config, invocation in prepared_schedules:
                _ = await create_schedule(
                    client,
                    schedule_id=f"{prefix}{config.schedule_id}",
                    workflow=invocation.workflow_type,
                    task_queue=invocation.task_queue,
                    cron=config.cron,
                    args=[invocation.request.model_dump(mode="json")],
                    workflow_id=f"{prefix}{config.schedule_id}-scheduled",
                    overlap=config.overlap,
                    timezone=config.timezone,
                    created_schedule_ids=created_schedule_ids,
                )
            if mode is ScheduleRegistrationMode.REPLACE:
                keep_ids = {f"{prefix}{config.schedule_id}" for config, _ in prepared_schedules}
                _ = await delete_absent_schedules(client, prefix, keep_ids)
        except (Exception, asyncio.CancelledError) as primary_error:
            cleanup_failed_ids: list[str] = []
            for schedule_id in reversed(created_schedule_ids):
                try:
                    await delete_schedule_once(client, schedule_id)
                except Exception:
                    cleanup_failed_ids.append(schedule_id)
                    logger.exception("Failed to remove created schedule %s after batch failure", schedule_id)
            if cleanup_failed_ids:
                primary_error.add_note(f"Schedule rollback failed for: {', '.join(cleanup_failed_ids)}")
            try:
                await release_registration_lock_once(client, lock_id)
            except WorkerScheduleBusyError as release_error:
                release_error.add_note(f"Original registration failure: {primary_error!r}")
                raise release_error from primary_error
            raise

        await release_registration_lock_once(client, lock_id)
        return len(prepared_schedules)
