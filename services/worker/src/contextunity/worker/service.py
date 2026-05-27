"""WorkerService - gRPC service for contextunity.worker."""

from __future__ import annotations

import functools
import uuid
from typing import Any

# Import generated protobuf stubs — fail-closed: service MUST NOT start
# without gRPC contracts (Secure by Default).
from contextunity.core import (
    ContextUnit,
    contextunit_pb2,
    get_contextunit_logger,
    worker_pb2_grpc,
)
from contextunity.core.exceptions import SecurityError
from contextunity.core.grpc_errors import grpc_error_handler as core_unary_handler
from contextunity.core.sdk.service_helpers import parse_unit
from contextunity.worker.core.exceptions import WorkerValidationError

from .config import get_config

logger = get_contextunit_logger(__name__)


def _worker_error_response_factory(request: Any, context: Any, error: Exception) -> bytes:
    """Factory to create standardized ContextUnit error responses for Worker.

    Security errors return a generic message to avoid leaking internal details
    (tenant lists, scope mismatches, auth reasons). Full details are logged
    server-side and available via gRPC trailing metadata ``error-code``.
    """
    if isinstance(error, SecurityError):
        error_type = "permission_denied"
        # Never leak internal auth details in response payload
        error_msg = "Permission denied"
    elif isinstance(error, ValueError):
        error_type = "validation"
        error_msg = str(error) or "Validation error"
    elif isinstance(error, PermissionError):
        error_type = "permission_denied"
        error_msg = "Permission denied"
    else:
        error_type = type(error).__name__
        error_msg = f"Internal error: {type(error).__name__}"

    try:
        unit = parse_unit(request)
        trace_id = str(unit.trace_id)
    except Exception:
        trace_id = str(uuid.uuid4())

    response_unit = ContextUnit(
        payload={"error": error_msg, "error_type": error_type},
        trace_id=trace_id,
    )
    if contextunit_pb2:
        return response_unit.to_protobuf(contextunit_pb2)
    return response_unit.to_protobuf()


grpc_error_handler = functools.partial(core_unary_handler, response_factory=_worker_error_response_factory)


def _get_verified_token(context):
    """Get the verified token from VerifiedAuthContext (set by interceptor).

    Always fail-closed: no token = SecurityError → UNAUTHENTICATED.

    Returns:
        ContextToken — verified and non-expired.

    Raises:
        SecurityError: on missing/expired token (mapped to UNAUTHENTICATED by grpc_error_handler).
    """
    from contextunity.core.authz.context import get_auth_context

    auth_ctx = get_auth_context()
    if auth_ctx is not None:
        return auth_ctx.token

    raise SecurityError(
        "No verified auth context found — fail-closed security enforced",
        code="UNAUTHENTICATED",
    )


def _resolve_tenant_id(context, token, payload_tenant_id: str | None) -> str:
    """Derive the canonical tenant_id from the token (SPOT).

    The ``ContextToken`` is the single source of truth. ``payload_tenant_id``
    is a legacy/back-compat field: if provided, it MUST match the token's
    ``allowed_tenants`` — otherwise the RPC is rejected.

    Args:
        context: gRPC servicer context (for abort).
        token: Verified ContextToken.
        payload_tenant_id: Optional legacy tenant_id from the payload.

    Returns:
        Canonical tenant_id string.
    """
    allowed = tuple(getattr(token, "allowed_tenants", ()) or ())

    if payload_tenant_id:
        if allowed and payload_tenant_id not in allowed:
            raise SecurityError(
                f"Payload tenant_id '{payload_tenant_id}' not in token allowed_tenants={allowed} (SPOT violation)",
            )
        return payload_tenant_id

    if allowed:
        return allowed[0]

    raise SecurityError(
        "Cannot resolve tenant_id: token has no allowed_tenants and payload did not supply one.",
    )


def _authorize_worker(context, token, *, permission: str, rpc_name: str, tenant_id: str | None = None):
    """Run canonical authorization check for a Worker RPC.

    Args:
        context: gRPC servicer context (for abort).
        token: Verified ContextToken.
        permission: Required permission string.
        rpc_name: RPC method name (for audit).
        tenant_id: Target tenant to check binding (optional).

    Raises:
        SecurityError: On authorization failure.
    """
    from contextunity.core.authz import authorize, get_auth_context

    auth_ctx = get_auth_context()
    decision = authorize(
        auth_ctx if auth_ctx is not None else token,
        permission=permission,
        tenant_id=tenant_id,
        service="worker",
        rpc_name=rpc_name,
    )
    if decision.denied:
        raise SecurityError(decision.reason)


class WorkerService(worker_pb2_grpc.WorkerServiceServicer):
    """gRPC service for contextunity.worker.

    Handles workflow triggers, status queries, schedule registration, and code
    execution requests via the ContextUnit protocol.

    Authorization is enforced at two layers:
    1. ``WorkerPermissionInterceptor`` — RPC-level permission check
    2. Handler-level — tenant binding and resource-level checks
    """

    def __init__(
        self, temporal_host: str | None = None, brain_endpoint: str | None = None, engine_override: Any = None
    ):
        """Initialize WorkerService.

        Args:
            temporal_host: Temporal server host (default: localhost:7233)
            brain_endpoint: Brain gRPC endpoint override. When omitted, uses
                the resolved Worker configuration value.
            engine_override: Optional explicit engine instance (used for Local Supervisor)
        """
        cfg = get_config()
        self.brain_endpoint = brain_endpoint or cfg.brain_endpoint

        if engine_override is not None:
            self.engine = engine_override
            logger.info("Worker is using an injected engine override (Local Supervisor)")
        elif cfg.worker_engine == "huey":
            from .engines.huey_engine import HueyEngine

            self.engine = HueyEngine()
            logger.info("Worker is using HueyEngine (Local Mode)")
        else:
            from .engines.temporal_engine import TemporalEngine

            self.temporal_host = temporal_host or cfg.temporal_host
            self.engine = TemporalEngine(self.temporal_host)
            logger.info("Worker is using TemporalEngine (Production Mode)")

    @grpc_error_handler
    async def StartWorkflow(self, request, context):
        """Start a durable workflow via Temporal or Huey.

        Request payload:
            - workflow_type: registered workflow name
            - args: workflow arguments
            - task_queue: target Temporal/Huey queue

        Tenant identity is derived from the ContextToken (SPOT). A legacy
        ``tenant_id`` in payload is accepted but MUST match the token.

        Response payload:
            - workflow_id: Temporal workflow ID
            - run_id: Temporal run ID
            - status: "started"
        """
        unit = parse_unit(request)
        token = _get_verified_token(context)

        tenant_id = _resolve_tenant_id(context, token, unit.payload.get("tenant_id") or None)
        _authorize_worker(
            context,
            token,
            permission="worker:execute",
            rpc_name="StartWorkflow",
            tenant_id=tenant_id,
        )

        # Unit-level scope check
        if unit.security and not token.can_write(unit.security):
            raise SecurityError(
                f"Token cannot write to SecurityScopes: {unit.security.write}",
            )

        workflow_type = unit.payload.get("workflow_type")
        task_queue = unit.payload.get("task_queue", f"{tenant_id}-tasks")
        workflow_args = unit.payload.get("args", [])

        # Delegate to selected engine
        response_payload = await self.engine.start_workflow(
            unit=unit,
            workflow_type=workflow_type,
            tenant_id=tenant_id,
            task_queue=task_queue,
            workflow_args=workflow_args,
        )

        # Create response unit
        response_unit = ContextUnit(
            payload=response_payload,
            trace_id=unit.trace_id,
        )

        if contextunit_pb2:
            return response_unit.to_protobuf(contextunit_pb2)
        return response_unit.to_protobuf()

    @grpc_error_handler
    async def GetTaskStatus(self, request, context):
        """Get status of a running workflow/task.

        Request payload:
            - workflow_id: Temporal/Huey workflow ID

        Tenant identity is derived from the ContextToken (SPOT).

        Response payload:
            - status: "running", "completed", "failed"
            - result: Workflow result (if completed)
            - error: Error message (if failed)
        """
        unit = parse_unit(request)
        token = _get_verified_token(context)
        tenant_id = _resolve_tenant_id(context, token, unit.payload.get("tenant_id") or None)

        _authorize_worker(
            context,
            token,
            permission="worker:read",
            rpc_name="GetTaskStatus",
            tenant_id=tenant_id,
        )

        # Unit-level scope check
        if unit.security and not token.can_read(unit.security):
            raise SecurityError(
                f"Token cannot read from SecurityScopes: {unit.security.read}",
            )

        workflow_id = unit.payload.get("workflow_id")
        if not workflow_id:
            raise WorkerValidationError("workflow_id is required")

        payload = await self.engine.get_task_status(workflow_id)

        response_unit = ContextUnit(
            payload=payload,
            trace_id=unit.trace_id,
        )

        if contextunit_pb2:
            return response_unit.to_protobuf(contextunit_pb2)
        return response_unit.to_protobuf()

    @grpc_error_handler
    async def RegisterSchedules(self, request, context):
        """Register project schedules into Temporal.

        Request payload:
            - project_id: Project identifier
            - schedules: List of schedule dictionaries

        Tenant identity is derived from the ContextToken (SPOT).

        Response payload:
            - status: "ok"
            - registered_count: Number of schedules registered
        """
        unit = parse_unit(request)
        token = _get_verified_token(context)

        tenant_id = _resolve_tenant_id(context, token, unit.payload.get("tenant_id") or None)
        _authorize_worker(
            context,
            token,
            permission="worker:execute",
            rpc_name="RegisterSchedules",
            tenant_id=tenant_id,
        )

        project_id = unit.payload.get("project_id")
        schedules = unit.payload.get("schedules", [])

        if not project_id:
            raise WorkerValidationError("project_id is required")

        registered_count = await self.engine.register_schedules(
            project_id=project_id, tenant_id=tenant_id, schedules=schedules
        )

        response_unit = ContextUnit(
            payload={
                "status": "ok",
                "registered_count": registered_count,
            },
            trace_id=unit.trace_id,
        )

        if contextunit_pb2:
            return response_unit.to_protobuf(contextunit_pb2)
        return response_unit.to_protobuf()

    @grpc_error_handler
    async def ExecuteCode(self, request, context):
        """Execute a small segment of agent-generated code (sandboxed).

        Request payload:
            - code: Code to execute
            - language: "python" (default)
            - timeout: Timeout in seconds (default: 30)

        Response payload:
            - result: Execution result
            - stdout: Standard output
            - stderr: Standard error
        """
        unit = parse_unit(request)
        token = _get_verified_token(context)

        _authorize_worker(
            context,
            token,
            permission="worker:execute",
            rpc_name="ExecuteCode",
        )

        # Unit-level scope check
        if unit.security and not token.can_write(unit.security):
            raise SecurityError(
                f"Token cannot write to SecurityScopes: {unit.security.write}",
            )

        code = unit.payload.get("code")
        if not code:
            raise WorkerValidationError("code is required")

        # TODO: Implement sandboxed code execution
        # For now, return placeholder
        logger.warning("ExecuteCode not yet implemented, returning placeholder")

        response_unit = ContextUnit(
            payload={
                "result": None,
                "stdout": "",
                "stderr": "ExecuteCode not yet implemented",
            },
            trace_id=unit.trace_id,
        )

        if contextunit_pb2:
            return response_unit.to_protobuf(contextunit_pb2)
        return response_unit.to_protobuf()


__all__ = ["WorkerService"]
