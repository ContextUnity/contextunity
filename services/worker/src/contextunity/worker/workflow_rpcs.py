"""Worker workflow RPC boundary shared by the production service composition root."""

from __future__ import annotations

from typing import Protocol
from uuid import UUID

from contextunity.core import contextunit_pb2
from contextunity.core.consolidation_worker_auth import is_consolidation_worker_execute_token
from contextunity.core.exceptions import SecurityError
from contextunity.core.permissions import Permissions
from contextunity.core.sdk.payload import get_object_list, get_optional_str, get_required_str
from contextunity.core.tokens import ContextToken, ProjectBound
from contextunity.worker.core.exceptions import WorkerValidationError
from contextunity.worker.decorators import grpc_error_handler
from contextunity.worker.helpers import make_response, parse_unit
from grpc.aio import ServicerContext

from .engines.base import BaseTaskEngine

ContextUnitProto = contextunit_pb2.ContextUnit


class _WorkflowService(Protocol):
    """Composition-root dependencies required by workflow RPC handlers."""

    engine: BaseTaskEngine

    def get_verified_token(
        self,
        context: ServicerContext[ContextUnitProto, ContextUnitProto],
    ) -> ContextToken: ...

    def resolve_tenant_id(
        self,
        context: ServicerContext[ContextUnitProto, ContextUnitProto],
        token: ContextToken,
        payload_tenant_id: str | None,
    ) -> str: ...

    def authorize_worker(
        self,
        context: ServicerContext[ContextUnitProto, ContextUnitProto],
        token: ContextToken,
        *,
        permission: str,
        rpc_name: str,
        tenant_id: str | None = None,
    ) -> None: ...

    def workflow_resource_prefix(self, token: ContextToken, tenant_id: str) -> str: ...


class WorkerWorkflowRpcMixin:
    """Own Worker workflow admission, identity, and status RPC behavior."""

    @grpc_error_handler
    async def StartWorkflow(
        self: _WorkflowService,
        request: ContextUnitProto,
        context: ServicerContext[ContextUnitProto, ContextUnitProto],
    ) -> ContextUnitProto:
        """Start one authorized registered workflow through the configured engine."""
        unit = parse_unit(request)
        token = self.get_verified_token(context)
        tenant_id = self.resolve_tenant_id(
            context,
            token,
            get_optional_str(unit.payload, "tenant_id"),
        )
        self.authorize_worker(
            context,
            token,
            permission="worker:execute",
            rpc_name="StartWorkflow",
            tenant_id=tenant_id,
        )
        if unit.security and not token.can_write(unit.security):
            raise SecurityError(
                f"Token cannot write to SecurityScopes: {unit.security.write}",
            )

        workflow_type = get_required_str(unit.payload, "workflow_type")
        task_queue_raw = unit.payload.get("task_queue")
        task_queue = task_queue_raw if isinstance(task_queue_raw, str) else f"{tenant_id}-tasks"
        workflow_args = get_object_list(unit.payload, "args")
        if workflow_type == "ConsolidationWorkflow":
            binding = token.project_binding
            if not isinstance(binding, ProjectBound) or not is_consolidation_worker_execute_token(
                token, tenant_id=tenant_id
            ):
                raise SecurityError("ConsolidationWorkflow requires Brain dispatch authority")
            from .jobs.workflow_dispatch import prepare_registered_workflow

            _ = prepare_registered_workflow(
                workflow_type,
                workflow_args,
                tenant_id=tenant_id,
                authorized_project_id=binding.project_id,
            )
        workflow_identity: str | None = None
        if "workflow_identity" in unit.payload:
            workflow_identity_raw = unit.payload["workflow_identity"]
            if not isinstance(workflow_identity_raw, str):
                raise WorkerValidationError("workflow_identity must be a UUID string")
            try:
                workflow_identity = str(UUID(workflow_identity_raw))
            except ValueError as exc:
                raise WorkerValidationError("workflow_identity must be a UUID string") from exc

        response_payload = await self.engine.start_workflow(
            unit=unit,
            workflow_type=workflow_type,
            tenant_id=tenant_id,
            task_queue=task_queue,
            workflow_args=workflow_args,
            resource_prefix=self.workflow_resource_prefix(token, tenant_id),
            workflow_identity=workflow_identity,
        )
        return make_response(payload=response_payload, parent_unit=unit)

    @grpc_error_handler
    async def GetWorkflowCapability(
        self: _WorkflowService,
        request: ContextUnitProto,
        context: ServicerContext[ContextUnitProto, ContextUnitProto],
    ) -> ContextUnitProto:
        """Return one Worker-owned admission decision without starting a workflow."""
        unit = parse_unit(request)
        token = self.get_verified_token(context)
        tenant_id = self.resolve_tenant_id(
            context,
            token,
            get_optional_str(unit.payload, "tenant_id"),
        )
        self.authorize_worker(
            context,
            token,
            permission=Permissions.WORKER_READ,
            rpc_name="GetWorkflowCapability",
            tenant_id=tenant_id,
        )
        if unit.security and not token.can_read(unit.security):
            raise SecurityError(
                f"Token cannot read from SecurityScopes: {unit.security.read}",
            )
        workflow_type = get_required_str(unit.payload, "workflow_type")
        from .jobs.workflow_dispatch import workflow_capability

        return make_response(
            payload={
                "workflow_type": workflow_type,
                "enabled": workflow_capability(workflow_type, tenant_id=tenant_id),
            },
            parent_unit=unit,
        )

    @grpc_error_handler
    async def GetTaskStatus(
        self: _WorkflowService,
        request: ContextUnitProto,
        context: ServicerContext[ContextUnitProto, ContextUnitProto],
    ) -> ContextUnitProto:
        """Get one authorized workflow status without mutating engine state."""
        unit = parse_unit(request)
        token = self.get_verified_token(context)
        tenant_id = self.resolve_tenant_id(
            context,
            token,
            get_optional_str(unit.payload, "tenant_id"),
        )
        self.authorize_worker(
            context,
            token,
            permission=Permissions.WORKER_READ,
            rpc_name="GetTaskStatus",
            tenant_id=tenant_id,
        )
        if unit.security and not token.can_read(unit.security):
            raise SecurityError(
                f"Token cannot read from SecurityScopes: {unit.security.read}",
            )

        workflow_id = get_required_str(unit.payload, "workflow_id")
        binding = token.project_binding
        expected_prefix = f"{tenant_id}:{binding.project_id}:" if isinstance(binding, ProjectBound) else f"{tenant_id}:"
        if not workflow_id.startswith(expected_prefix):
            raise SecurityError("Workflow does not belong to the authorized tenant/project")
        payload = await self.engine.get_task_status(workflow_id)
        return make_response(payload=payload, parent_unit=unit)


__all__ = ("WorkerWorkflowRpcMixin",)
