"""Huey PATH L engine: ``StartWorkflow`` → shared ``run_*``."""

from __future__ import annotations

import logging
from typing import TYPE_CHECKING, override
from uuid import UUID

from contextunity.core import ContextUnit
from contextunity.core.config import get_core_config
from contextunity.core.exceptions import ConfigurationError
from contextunity.core.types import ContextUnitPayload
from contextunity.worker.core.exceptions import WorkerValidationError
from contextunity.worker.schedules import ScheduleRegistrationMode

from .base import BaseTaskEngine

if TYPE_CHECKING:
    from huey import RedisHuey, SqliteHuey

logger = logging.getLogger(__name__)

_huey_instance: RedisHuey | None = None


def get_huey() -> RedisHuey:
    """Return singleton RedisHuey (requires REDIS_URL)."""
    global _huey_instance
    if _huey_instance is None:
        from urllib.parse import urlparse

        from huey import RedisHuey

        core_cfg = get_core_config()
        if not core_cfg.redis.url:
            raise ConfigurationError("REDIS_URL must be set to use Huey task engine.")

        parsed_url = urlparse(core_cfg.redis.url)
        host = parsed_url.hostname or "localhost"
        port = parsed_url.port or 6379
        password = parsed_url.password

        db = 0
        if parsed_url.path and len(parsed_url.path) > 1:
            try:
                db = int(parsed_url.path[1:])
            except ValueError:
                db = 0

        _huey_instance = RedisHuey(
            "contextunity_worker_local",
            host=host,
            port=port,
            password=password,
            db=db,
        )
        logger.info("Initialized RedisHuey locally on %s:%s/%s", host, port, db)
    return _huey_instance


class HueyEngine(BaseTaskEngine):
    """Local Huey engine with real ``run_*`` dispatch."""

    huey: RedisHuey | SqliteHuey | None

    def __init__(self, huey_instance: RedisHuey | SqliteHuey | None = None) -> None:
        """Optional Huey backend instance."""
        self.huey = huey_instance
        self._tasks: dict[str, ContextUnitPayload] = {}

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
        """Dispatch to shared ``run_*``; return honest status."""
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
        from contextunity.worker.jobs.workflow_dispatch import (
            prepare_registered_workflow,
            run_prepared_workflow,
        )

        workflow_id = f"{resource_prefix}{workflow_type}-{workflow_identity}"
        run_id = f"local-run-{workflow_identity}"
        invocation = prepare_registered_workflow(
            workflow_type,
            workflow_args,
            tenant_id=tenant_id,
        )
        existing = self._tasks.get(workflow_id)
        if existing is not None:
            return {**existing, "reattached": True}
        logger.info(
            "[PATH L/Huey] dispatch workflow=%s id=%s queue=%s tenant=%s",
            workflow_type,
            workflow_id,
            invocation.task_queue,
            tenant_id,
        )

        try:
            domain_result = await run_prepared_workflow(invocation)
        except WorkerValidationError:
            raise
        except Exception as exc:
            failed: ContextUnitPayload = {
                "workflow_id": workflow_id,
                "run_id": run_id,
                "status": "failed",
                "execution_status": "failed",
                "engine": "huey",
                "error": "workflow_failed",
            }
            self._tasks[workflow_id] = failed
            logger.exception(
                "[PATH L/Huey] workflow %s failed: %s",
                workflow_id,
                exc,
            )
            return failed

        domain_status = domain_result.get("status")
        status = domain_status if isinstance(domain_status, str) else "failed"
        completed: ContextUnitPayload = {
            "workflow_id": workflow_id,
            "run_id": run_id,
            "status": status,
            "execution_status": "completed",
            "engine": "huey",
            "result": domain_result,
        }
        self._tasks[workflow_id] = completed
        return completed

    @override
    async def get_task_status(self, workflow_id: str) -> ContextUnitPayload:
        """Return stored status for ``workflow_id``."""
        stored = self._tasks.get(workflow_id)
        if stored is not None:
            return stored
        return {
            "workflow_id": workflow_id,
            "status": "unknown",
            "engine": "huey",
            "error": "unknown_workflow_id",
        }

    @override
    async def register_schedules(
        self,
        project_id: str,
        tenant_id: str,
        schedules: list[ContextUnitPayload],
        mode: ScheduleRegistrationMode = ScheduleRegistrationMode.UPSERT,
    ) -> int:
        """Fail-closed unless ``schedules`` is empty."""
        _ = project_id, tenant_id, mode
        if not schedules:
            return 0
        raise ConfigurationError(
            "RegisterSchedules is not supported on PATH L (WORKER_ENGINE=huey). "
            "Use Temporal (WORKER_ENGINE=temporal) for durable schedules, or trigger "
            "jobs via CLI: contextworker memory-synthesis / "
            "contextworker embedding-enrichment.",
        )


__all__ = ["HueyEngine", "get_huey"]
