"""WorkerService - gRPC service for contextunity.worker."""

from __future__ import annotations

from typing import ClassVar

from contextunity.core import (
    contextunit_pb2,
    get_contextunit_logger,
    worker_pb2_grpc,
)
from contextunity.core.exceptions import ConfigurationError, SecurityError
from contextunity.core.permissions import Permissions
from contextunity.core.sdk.execution_trace_artifacts import (
    ExecutionTraceArtifactArchiveReceipt,
    ProtectedExecutionTraceArtifactEnvelope,
)
from contextunity.core.sdk.payload import (
    get_dict_list,
    get_object_list,
    get_optional_str,
    get_required_str,
)
from contextunity.core.tokens import ContextToken, PlatformBound, ProjectBound
from contextunity.worker.decorators import grpc_error_handler
from contextunity.worker.helpers import make_response, parse_unit
from grpc.aio import ServicerContext
from pydantic import BaseModel, ConfigDict, Field

from .config import get_config
from .engines.base import BaseTaskEngine
from .trace_artifact_archive import S3TraceArtifactArchive

logger = get_contextunit_logger(__name__)


class _ArchiveArtifactPayload(BaseModel):
    model_config: ClassVar[ConfigDict] = ConfigDict(extra="forbid", hide_input_in_errors=True)

    offload_profile_id: str = Field(min_length=1, max_length=64, pattern=r"^[a-z][a-z0-9_-]*$")
    source_revision: int = Field(ge=2)
    envelope: ProtectedExecutionTraceArtifactEnvelope


class _ArchiveReceiptPayload(BaseModel):
    model_config: ClassVar[ConfigDict] = ConfigDict(extra="forbid", hide_input_in_errors=True)

    receipt: ExecutionTraceArtifactArchiveReceipt


ContextUnitProto = contextunit_pb2.ContextUnit


def _get_verified_token(_context: ServicerContext[ContextUnitProto, ContextUnitProto]) -> ContextToken:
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


def _resolve_tenant_id(
    _context: ServicerContext[ContextUnitProto, ContextUnitProto],
    token: ContextToken,
    payload_tenant_id: str | None,
) -> str:
    """Derive the canonical tenant_id from the token (SPOT).

    The ``ContextToken`` is the single source of truth. ``payload_tenant_id``
    is a legacy/back-compat field: if provided, it MUST match the token's
    ``allowed_tenants`` — otherwise the RPC is rejected.

    Args:
        _context: gRPC servicer context (reserved for future abort hooks).
        token: Verified ContextToken.
        payload_tenant_id: Optional legacy tenant_id from the payload.

    Returns:
        Canonical tenant_id string.
    """
    from contextunity.core.authz import resolve_token_tenant

    return resolve_token_tenant(
        token,
        requested_tenant_id=payload_tenant_id,
        boundary="Worker RPC",
    )


def _authorize_worker(
    _context: ServicerContext[ContextUnitProto, ContextUnitProto],
    token: ContextToken,
    *,
    permission: str,
    rpc_name: str,
    tenant_id: str | None = None,
) -> None:
    """Run canonical authorization check for a Worker RPC.

    Args:
        _context: gRPC servicer context (reserved for future abort hooks).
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


def _artifact_archive(profile_id: str) -> S3TraceArtifactArchive:
    for profile in get_config().trace_artifact_offload_profiles:
        if profile.profile_id == profile_id:
            return S3TraceArtifactArchive(profile)
    raise ConfigurationError("trace artifact offload profile is unavailable")


def _authorize_project(token: ContextToken, project_id: str) -> None:
    """Require the token's project binding to own the target project."""
    binding = token.project_binding
    if isinstance(binding, PlatformBound):
        return
    if isinstance(binding, ProjectBound) and binding.project_id == project_id:
        return
    raise SecurityError("Worker project binding denied")


def _workflow_resource_prefix(token: ContextToken, tenant_id: str) -> str:
    binding = token.project_binding
    if isinstance(binding, ProjectBound):
        return f"{tenant_id}:{binding.project_id}:"
    if isinstance(binding, PlatformBound):
        return f"{tenant_id}:platform:"
    raise SecurityError("Worker workflow requires project or platform binding")


def _authorize_artifact_project(token: ContextToken, project_id: str) -> None:
    binding = token.project_binding
    if isinstance(binding, PlatformBound):
        return
    if isinstance(binding, ProjectBound) and binding.project_id == project_id:
        return
    raise SecurityError("trace artifact archive project binding denied")


class WorkerService(worker_pb2_grpc.WorkerServiceServicer):
    """gRPC service for contextunity.worker.

    Handles workflow triggers, status queries, schedule registration, and code
    execution requests via the ContextUnit protocol.

    Authorization is enforced at two layers:
    1. ``WorkerPermissionInterceptor`` — RPC-level permission check
    2. Handler-level — tenant binding and resource-level checks
    """

    brain_endpoint: str
    engine: BaseTaskEngine
    temporal_host: str | None

    def __init__(
        self,
        temporal_host: str | None = None,
        brain_endpoint: str | None = None,
        engine_override: BaseTaskEngine | None = None,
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
        self.temporal_host = None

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
    async def StartWorkflow(
        self,
        request: ContextUnitProto,
        context: ServicerContext[ContextUnitProto, ContextUnitProto],
    ) -> ContextUnitProto:
        """Start a durable workflow via Temporal or Huey."""
        unit = parse_unit(request)
        token = _get_verified_token(context)

        tenant_id = _resolve_tenant_id(
            context,
            token,
            get_optional_str(unit.payload, "tenant_id"),
        )
        _authorize_worker(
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

        response_payload = await self.engine.start_workflow(
            unit=unit,
            workflow_type=workflow_type,
            tenant_id=tenant_id,
            task_queue=task_queue,
            workflow_args=workflow_args,
            resource_prefix=_workflow_resource_prefix(token, tenant_id),
        )

        return make_response(
            payload=response_payload,
            parent_unit=unit,
        )

    @grpc_error_handler
    async def GetTaskStatus(
        self,
        request: ContextUnitProto,
        context: ServicerContext[ContextUnitProto, ContextUnitProto],
    ) -> ContextUnitProto:
        """Get status of a running workflow/task."""
        unit = parse_unit(request)
        token = _get_verified_token(context)
        tenant_id = _resolve_tenant_id(
            context,
            token,
            get_optional_str(unit.payload, "tenant_id"),
        )

        _authorize_worker(
            context,
            token,
            permission="worker:read",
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

        return make_response(
            payload=payload,
            parent_unit=unit,
        )

    @grpc_error_handler
    async def RegisterSchedules(
        self,
        request: ContextUnitProto,
        context: ServicerContext[ContextUnitProto, ContextUnitProto],
    ) -> ContextUnitProto:
        """Register project schedules into Temporal."""
        unit = parse_unit(request)
        token = _get_verified_token(context)

        tenant_id = _resolve_tenant_id(
            context,
            token,
            get_optional_str(unit.payload, "tenant_id"),
        )
        _authorize_worker(
            context,
            token,
            permission="worker:execute",
            rpc_name="RegisterSchedules",
            tenant_id=tenant_id,
        )

        project_id = get_required_str(unit.payload, "project_id")
        _authorize_project(token, project_id)
        schedules = get_dict_list(unit.payload, "schedules")

        registered_count = await self.engine.register_schedules(
            project_id=project_id,
            tenant_id=tenant_id,
            schedules=schedules,
        )

        return make_response(
            payload={
                "status": "ok",
                "registered_count": registered_count,
            },
            parent_unit=unit,
        )

    @grpc_error_handler
    async def ArchiveExecutionTraceArtifact(
        self,
        request: ContextUnitProto,
        context: ServicerContext[ContextUnitProto, ContextUnitProto],
    ) -> ContextUnitProto:
        """Persist opaque Shield ciphertext to one C0-selected offload profile."""
        unit = parse_unit(request)
        params = _ArchiveArtifactPayload.model_validate(unit.payload or {})
        token = _get_verified_token(context)
        tenant_id = _resolve_tenant_id(context, token, params.envelope.identity.tenant_id)
        _authorize_worker(
            context,
            token,
            permission=Permissions.WORKER_TRACE_ARTIFACT_ARCHIVE,
            rpc_name="ArchiveExecutionTraceArtifact",
            tenant_id=tenant_id,
        )
        _authorize_artifact_project(token, params.envelope.identity.project_id)
        receipt = await _artifact_archive(params.offload_profile_id).archive(
            params.envelope,
            source_revision=params.source_revision,
        )
        return make_response(payload=receipt.model_dump(mode="json"), parent_unit=unit)

    @grpc_error_handler
    async def RestoreExecutionTraceArtifact(
        self,
        request: ContextUnitProto,
        context: ServicerContext[ContextUnitProto, ContextUnitProto],
    ) -> ContextUnitProto:
        """Read and identity-verify one opaque archived envelope."""
        unit = parse_unit(request)
        params = _ArchiveReceiptPayload.model_validate(unit.payload or {})
        token = _get_verified_token(context)
        tenant_id = _resolve_tenant_id(context, token, params.receipt.identity.tenant_id)
        _authorize_worker(
            context,
            token,
            permission=Permissions.WORKER_TRACE_ARTIFACT_ARCHIVE,
            rpc_name="RestoreExecutionTraceArtifact",
            tenant_id=tenant_id,
        )
        _authorize_artifact_project(token, params.receipt.identity.project_id)
        envelope = await _artifact_archive(params.receipt.offload_profile_id).restore(params.receipt)
        return make_response(payload=envelope.model_dump(mode="json"), parent_unit=unit)

    @grpc_error_handler
    async def PurgeExecutionTraceArtifactArchive(
        self,
        request: ContextUnitProto,
        context: ServicerContext[ContextUnitProto, ContextUnitProto],
    ) -> ContextUnitProto:
        """Delete one exact archived ciphertext object after Brain authorization."""
        unit = parse_unit(request)
        params = _ArchiveReceiptPayload.model_validate(unit.payload or {})
        token = _get_verified_token(context)
        tenant_id = _resolve_tenant_id(context, token, params.receipt.identity.tenant_id)
        _authorize_worker(
            context,
            token,
            permission=Permissions.WORKER_TRACE_ARTIFACT_ARCHIVE,
            rpc_name="PurgeExecutionTraceArtifactArchive",
            tenant_id=tenant_id,
        )
        _authorize_artifact_project(token, params.receipt.identity.project_id)
        await _artifact_archive(params.receipt.offload_profile_id).purge(params.receipt)
        return make_response(
            payload={"artifact_id": str(params.receipt.artifact_id), "outcome": "purged"},
            parent_unit=unit,
        )

    @grpc_error_handler
    async def ExecuteCode(
        self,
        request: ContextUnitProto,
        context: ServicerContext[ContextUnitProto, ContextUnitProto],
    ) -> ContextUnitProto:
        """Execute a small segment of agent-generated code (sandboxed)."""
        unit = parse_unit(request)
        token = _get_verified_token(context)

        _authorize_worker(
            context,
            token,
            permission="worker:execute",
            rpc_name="ExecuteCode",
        )

        if unit.security and not token.can_write(unit.security):
            raise SecurityError(
                f"Token cannot write to SecurityScopes: {unit.security.write}",
            )

        _ = get_required_str(unit.payload, "code")

        # The Worker owns workflow/schedule infrastructure, not an arbitrary
        # code-execution engine.  Never return a success-shaped placeholder:
        # callers must receive an explicit fail-closed status until a reviewed
        # sandbox contract exists.
        raise ConfigurationError(
            "ExecuteCode is not available in ContextWorker",
        )


__all__ = ["WorkerService"]
