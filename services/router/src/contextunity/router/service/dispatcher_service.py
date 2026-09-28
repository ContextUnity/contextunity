"""Dispatcher Agent gRPC Service.
Implements RouterService dispatcher methods with ContextUnit protocol
and SecurityScopes-based access control.
Registrations are persisted to Redis so that Router restarts
automatically restore all project tools and graphs.
The class is composed from mixins:
- ExecutionMixin:   ExecuteAgent, ExecuteDispatcher, StreamDispatcher
- RegistrationMixin: RegisterManifest, graph management
- PersistenceMixin:  Redis-backed registration persistence and recovery
"""

from __future__ import annotations

from contextunity.core import contextunit_pb2, get_contextunit_logger, router_pb2_grpc
from contextunity.core.authz.context import get_auth_context
from contextunity.core.engram_audience import ProjectEngramAudience, TenantEngramAudience
from contextunity.core.engram_operations import encode_engram_operation_receipt
from contextunity.core.exceptions import SecurityError
from contextunity.core.manifest.tenants import parse_allowed_tenants_field
from contextunity.core.project_binding import ProjectBound
from contextunity.core.router_engram_consolidation import (
    decode_engram_consolidation_request,
    decode_operation_ref,
)
from grpc.aio import ServicerContext

from contextunity.router.cortex.consolidation.models import (
    EngramAudience,
    EngramConsolidationRequest,
    EngramOperationRef,
)
from contextunity.router.cortex.consolidation.runner import EngramConsolidationRunner
from contextunity.router.cortex.consolidation.service import (
    ConsolidationTarget,
    ConsolidationTimer,
    EngramConsolidationService,
)
from contextunity.router.service.decorators import grpc_error_handler
from contextunity.router.service.execution_ports import (
    DispatcherExecutionPorts,
    default_dispatcher_execution_ports,
)
from contextunity.router.service.helpers import make_response, parse_unit
from contextunity.router.service.mixins import (
    ExecutionMixin,
    FaultSpoolMixin,
    IntrospectionMixin,
    PersistenceMixin,
    RegistrationMixin,
    StreamMixin,
)
from contextunity.router.service.mixins.execution.types import (
    ProjectConfigMap,
    ProjectGraphMap,
    ProjectToolMap,
    RouterCallbackMap,
)

logger = get_contextunit_logger(__name__)


class DispatcherService(
    ExecutionMixin,
    FaultSpoolMixin,
    IntrospectionMixin,
    RegistrationMixin,
    StreamMixin,
    PersistenceMixin,
    router_pb2_grpc.RouterServiceServicer,
):
    """Dispatcher Agent gRPC Service implementation.

    Composes execution, registration, and persistence concerns
    via mixin classes while inheriting from the gRPC servicer.
    """

    def __init__(
        self,
        *,
        execution_ports: DispatcherExecutionPorts | None = None,
        engram_consolidation: EngramConsolidationService | None = None,
    ) -> None:
        """Initialize per-project state maps for tools, graphs, and streams."""
        self._execution_ports = execution_ports or default_dispatcher_execution_ports()
        # Track registered tools per project for cleanup
        self._project_tools: ProjectToolMap = {}
        self._project_graphs: ProjectGraphMap = {}
        self._project_configs: ProjectConfigMap = {}
        # Per-graph router_callbacks for ExecuteNode authorization
        # project_id → {graph_key → [node_names exposed for direct execution]}
        self._project_router_callbacks: RouterCallbackMap = {}
        if engram_consolidation is None:
            from contextunity.router.core.config import get_core_config

            engram_consolidation = EngramConsolidationService(get_core_config)
        self._engram_consolidation = engram_consolidation
        self._engram_consolidation_runner = EngramConsolidationRunner(engram_consolidation)

    @staticmethod
    def _engram_producer_project(
        tenant_id: str, audience_project_id: str | None
    ) -> tuple[str, str | None]:
        """Bind a public operation to the verified caller's exact project and tenant."""
        auth = get_auth_context()
        if (
            auth is None
            or not isinstance(auth.project_binding, ProjectBound)
            or auth.project_id is None
        ):
            raise SecurityError("Engram consolidation requires an exact signed ProjectBound caller")
        if tenant_id not in auth.effective_tenants:
            raise SecurityError("Engram consolidation tenant is outside signed caller scope")
        if audience_project_id is not None and audience_project_id != auth.project_id:
            raise SecurityError("Engram consolidation audience differs from signed caller project")
        return auth.project_id, auth.token.user_id

    @staticmethod
    def _require_router_engram_audience(audience: object) -> EngramAudience:
        """Reject Core's User audience before Router creates a Brain client."""
        if isinstance(audience, (ProjectEngramAudience, TenantEngramAudience)):
            return audience
        raise SecurityError(
            "Router Engram consolidation supports only Project and Tenant audiences"
        )

    def active_engram_scopes(self) -> tuple[ConsolidationTarget, ...]:
        """Expose registered Project scopes and one Tenant candidate per registered producer."""
        scopes: list[ConsolidationTarget] = []
        tenants_by_project: dict[str, tuple[str, ...]] = {}
        for project_id, config in sorted(self._project_configs.items()):
            tenant_ids = tuple(
                sorted(set(parse_allowed_tenants_field(config.get("allowed_tenants")) or ()))
            )
            tenants_by_project[project_id] = tenant_ids
            for tenant_id in tenant_ids:
                scopes.append(
                    ConsolidationTarget(
                        audience=ProjectEngramAudience(
                            kind="project",
                            tenant_id=tenant_id,
                            project_id=project_id,
                        ),
                        producer_project_id=project_id,
                    )
                )

        # Tenant authority can be assigned to any registered project. Try each
        # exact producer in stable order; the timer deduplicates after a receipt.
        for tenant_id in sorted(
            {tenant_id for tenants in tenants_by_project.values() for tenant_id in tenants}
        ):
            for project_id, tenant_ids in tenants_by_project.items():
                if tenant_id in tenant_ids:
                    scopes.append(
                        ConsolidationTarget(
                            audience=TenantEngramAudience(kind="tenant", tenant_id=tenant_id),
                            producer_project_id=project_id,
                        )
                    )
        return tuple(scopes)

    def consolidation_timer(self) -> "ConsolidationTimer":
        """Create the process-local timer after registration restoration succeeds."""
        from contextunity.router.cortex.consolidation.service import ConsolidationTimer

        return ConsolidationTimer(
            self._engram_consolidation_runner,
            self.active_engram_scopes,
            self._engram_consolidation.settings,
        )

    @grpc_error_handler
    async def RunEngramConsolidation(
        self,
        request: contextunit_pb2.ContextUnit,
        context: ServicerContext[contextunit_pb2.ContextUnit, contextunit_pb2.ContextUnit],
    ) -> contextunit_pb2.ContextUnit:
        """Start one explicitly scoped operation and return Brain's current receipt."""
        unit = parse_unit(request)
        core_request = decode_engram_consolidation_request(unit.payload or {})
        audience = self._require_router_engram_audience(core_request.audience)
        consolidation_request = EngramConsolidationRequest(
            operation_id=core_request.operation_id,
            audience=audience,
        )
        audience_project_id = (
            audience.project_id if isinstance(audience, ProjectEngramAudience) else None
        )
        producer_project_id, user_id = self._engram_producer_project(
            audience.tenant_id,
            audience_project_id,
        )
        receipt = await self._engram_consolidation_runner.run(
            consolidation_request,
            initiator_user_id=user_id,
            producer_project_id=producer_project_id,
        )
        return make_response(
            payload=encode_engram_operation_receipt(receipt),
            trace_id=str(unit.trace_id),
            security=unit.security,
        )

    @grpc_error_handler
    async def GetEngramConsolidationStatus(
        self,
        request: contextunit_pb2.ContextUnit,
        context: ServicerContext[contextunit_pb2.ContextUnit, contextunit_pb2.ContextUnit],
    ) -> contextunit_pb2.ContextUnit:
        """Read the current Brain receipt for the caller's exact audience."""
        unit = parse_unit(request)
        core_reference = decode_operation_ref(unit.payload or {})
        audience = self._require_router_engram_audience(core_reference.audience)
        reference = EngramOperationRef(
            kind=core_reference.kind,
            operation_id=core_reference.operation_id,
            audience=audience,
        )
        audience_project_id = (
            audience.project_id if isinstance(audience, ProjectEngramAudience) else None
        )
        producer_project_id, _ = self._engram_producer_project(
            audience.tenant_id,
            audience_project_id,
        )
        receipt = await self._engram_consolidation.status(
            reference, producer_project_id=producer_project_id
        )
        return make_response(
            payload=encode_engram_operation_receipt(receipt),
            trace_id=str(unit.trace_id),
            security=unit.security,
        )

    @grpc_error_handler
    async def ExplainEngramConsolidation(
        self,
        request: contextunit_pb2.ContextUnit,
        context: ServicerContext[contextunit_pb2.ContextUnit, contextunit_pb2.ContextUnit],
    ) -> contextunit_pb2.ContextUnit:
        """Explain through the same Brain-owned receipt as the status RPC."""
        return await self.GetEngramConsolidationStatus(request, context)


__all__ = ["DispatcherService"]
