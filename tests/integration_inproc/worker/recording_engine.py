"""Recording task engine, bound tokens and client factory for Worker transport suites."""

from __future__ import annotations

from contextunity.core import TokenBuilder, WorkerClient
from contextunity.core.permissions import Permissions
from contextunity.core.sdk.contextunit import ContextUnit
from contextunity.core.tokens import ContextToken, ProjectBound
from contextunity.core.types import ContextUnitPayload
from contextunity.worker.engines.base import BaseTaskEngine
from contextunity.worker.schedules import ScheduleRegistrationMode

SECRET = "test-secret-1234"


class RecordingEngine(BaseTaskEngine):
    def __init__(self) -> None:
        self.started: list[tuple[str, str, str, list[object], str]] = []
        self.workflow_identities: list[str | None] = []
        self.registered_schedules: list[tuple[str, str, list[ContextUnitPayload]]] = []
        self.registration_modes: list[ScheduleRegistrationMode] = []
        self.calls: list[str] = []

    async def start_workflow(
        self,
        unit: ContextUnit,
        workflow_type: str,
        tenant_id: str,
        task_queue: str,
        workflow_args: list[object],
        **kwargs: object,
    ) -> ContextUnitPayload:
        _ = unit
        resource_prefix = kwargs["resource_prefix"]
        assert isinstance(resource_prefix, str)
        workflow_identity = kwargs.get("workflow_identity")
        assert workflow_identity is None or isinstance(workflow_identity, str)
        self.calls.append("start_workflow")
        self.started.append((workflow_type, tenant_id, task_queue, workflow_args, resource_prefix))
        self.workflow_identities.append(workflow_identity)
        return {"status": "started"}

    async def get_task_status(self, workflow_id: str) -> ContextUnitPayload:
        _ = workflow_id
        self.calls.append("get_task_status")
        raise AssertionError("denied status requests must not reach the engine")

    async def register_schedules(
        self,
        project_id: str,
        tenant_id: str,
        schedules: list[ContextUnitPayload],
        mode: ScheduleRegistrationMode = ScheduleRegistrationMode.UPSERT,
    ) -> int:
        self.calls.append("register_schedules")
        self.registered_schedules.append((project_id, tenant_id, schedules))
        self.registration_modes.append(mode)
        return len(schedules)


def bound_token(
    builder: TokenBuilder,
    *,
    tenants: tuple[str, ...] = ("tenant-a",),
    project_id: str = "proj-a",
    permissions: tuple[str, ...] = (Permissions.WORKER_EXECUTE, Permissions.WORKER_READ),
) -> ContextToken:
    return builder.mint_root(
        user_ctx={},
        permissions=permissions,
        allowed_tenants=tenants,
        project_binding=ProjectBound(project_id),
        ttl_s=3600.0,
    )


def worker_client(addr: str, token: ContextToken) -> WorkerClient:
    return WorkerClient(host=addr, token=token)
