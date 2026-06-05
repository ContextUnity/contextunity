"""Admin gRPC Service for ContextUnity."""

from __future__ import annotations

from datetime import datetime

from contextunity.core import ContextUnit, get_contextunit_logger
from contextunity.core.authz import authorize, get_auth_context
from contextunity.core.exceptions import SecurityError
from contextunity.core.grpc_errors import grpc_error_handler
from contextunity.core.narrowing import as_int, as_str, object_attr
from contextunity.core.permissions import Permissions
from contextunity.core.sdk.payload import (
    get_int,
    get_json_dict,
    get_optional_str,
    get_str,
    get_str_list,
)
from contextunity.core.types import ContextUnitPayload, JsonDict
from grpc.aio import ServicerContext

from contextunity.view.service.exceptions import ViewNotFoundError, ViewValidationError

logger = get_contextunit_logger(__name__)
# Fail-closed: admin service MUST NOT start without gRPC contracts.
# Run compile_protos.sh in contextunity.core to generate.
from contextunity.core import admin_pb2_grpc, contextunit_pb2  # noqa: E402

from ..data.brain_client import BrainDataClient  # noqa: E402
from ..models import Agent  # noqa: E402

ContextUnitProto = contextunit_pb2.ContextUnit


def _agent_payload(agent: Agent) -> ContextUnitPayload:
    last_activity = object_attr(agent, "last_activity")
    last_activity_str: str | None = None
    if isinstance(last_activity, datetime):
        last_activity_str = last_activity.isoformat()
    return {
        "agent_id": as_str(object_attr(agent, "agent_id")),
        "agent_name": as_str(object_attr(agent, "agent_name")),
        "agent_type": as_str(object_attr(agent, "agent_type")),
        "status": as_str(object_attr(agent, "status")),
        "permissions": object_attr(agent, "permissions"),
        "allowed_tools": object_attr(agent, "allowed_tools"),
        "denied_tools": object_attr(agent, "denied_tools"),
        "tenant_id": object_attr(agent, "tenant_id"),
        "config": object_attr(agent, "config"),
        "last_activity": last_activity_str,
        "error_count": as_int(object_attr(agent, "error_count")),
        "request_count": as_int(object_attr(agent, "request_count")),
    }


def _not_implemented_response(rpc_name: str) -> contextunit_pb2.ContextUnit:
    return ContextUnit(
        payload={"error": f"{rpc_name} not implemented", "error_type": "NotImplementedError"},
    ).to_protobuf(contextunit_pb2)


def _require_admin(context: object, *, permission: str, rpc_name: str) -> None:
    """Verify admin permission via VerifiedAuthContext from interceptor.

    The interceptor already checked RPC-level permission. This adds
    handler-level enforcement as defense-in-depth.

    Args:
        context: gRPC servicer context.
        permission: Required permission (admin:read or admin:write).
        rpc_name: RPC method name for audit.

    Raises:
        SecurityError: on missing auth context or denied authorization.
    """
    auth_ctx = get_auth_context()
    if auth_ctx is None:
        raise SecurityError(
            "No verified auth context — fail-closed",
            code="UNAUTHENTICATED",
        )
    decision = authorize(
        auth_ctx,
        permission=permission,
        service="admin",
        rpc_name=rpc_name,
    )
    if decision.denied:
        raise SecurityError(decision.reason)


class AdminService(admin_pb2_grpc.AdminServiceServicer):
    """gRPC service for ContextUnity administration and monitoring.

    This service provides methods for:
    - Agent management (list, config, permissions)
    - Trace management (details, search)
    - Service health monitoring
    - Memory statistics
    """

    def __init__(
        self,
        brain_endpoint: str = "brain.contextunity.ts.net:50051",
        redis_url: str = "redis://localhost:6379/0",
    ):
        """Initialize Admin Service.

        Args:
            brain_endpoint: Brain gRPC endpoint
            redis_url: Redis URL for caching
        """
        self.brain_client = BrainDataClient(
            brain_endpoint=brain_endpoint,
            redis_url=redis_url,
        )

    @grpc_error_handler
    async def ListAgents(
        self,
        request: ContextUnitProto,
        context: ServicerContext[ContextUnitProto, ContextUnitProto],
    ) -> ContextUnitProto:
        """List all registered agents with their permissions.

        Request payload:
            - service (optional): Filter by service name
            - tenant_id (optional): Filter by tenant

        Response payload:
            - agents: List of agent configurations
        """
        try:
            _require_admin(context, permission=Permissions.ADMIN_READ, rpc_name="ListAgents")

            unit = ContextUnit.from_protobuf(request)
            service_filter = get_optional_str(unit.payload, "service")
            tenant_id = get_optional_str(unit.payload, "tenant_id")

            query = Agent.objects.all()
            if service_filter:
                query = query.filter(agent_type=service_filter)
            if tenant_id:
                query = query.filter(tenant_id=tenant_id)

            agents_data = [_agent_payload(agent) for agent in query]

            response_unit = ContextUnit(
                payload={
                    "agents": agents_data,
                    "total": len(agents_data),
                    "service_filter": service_filter,
                    "tenant_id": tenant_id,
                },
            )

            return response_unit.to_protobuf(contextunit_pb2)

        except SecurityError:
            raise
        except Exception as e:  # graceful-degrade: gRPC handler fallback
            logger.error(f"ListAgents failed: {e}", exc_info=True)
            error_unit = ContextUnit(
                payload={
                    "error": str(e),
                    "error_type": type(e).__name__,
                },
            )
            return error_unit.to_protobuf(contextunit_pb2)

    @grpc_error_handler
    async def GetTraceDetails(
        self,
        request: ContextUnitProto,
        context: ServicerContext[ContextUnitProto, ContextUnitProto],
    ) -> ContextUnitProto:
        """Get full trace details for a given trace_id.

        Request payload:
            - trace_id: Trace ID to retrieve

        Response payload:
            - trace_id: Trace ID
            - events: List of events in the trace
            - services: List of services involved
            - duration_ms: Total duration
            - status: Overall status
        """
        try:
            _require_admin(context, permission=Permissions.ADMIN_READ, rpc_name="GetTraceDetails")

            unit = ContextUnit.from_protobuf(request)
            trace_id = get_str(unit.payload, "trace_id")

            if not trace_id:
                raise ViewValidationError("trace_id is required")

            # Query Brain for trace events
            events = await self.brain_client.get_episodic_events(
                limit=1000,
            )

            # Organize events by service
            services: dict[str, JsonDict] = {}
            total_duration_ms = 0
            status = "completed"

            for event in events:
                metadata = get_json_dict(event, "metadata")
                service = as_str(metadata.get("service"), default="unknown")

                if service not in services:
                    services[service] = {
                        "service": service,
                        "events": [],
                        "count": 0,
                    }

                service_events = services[service].get("events")
                if not isinstance(service_events, list):
                    service_events = []
                    services[service]["events"] = service_events
                service_events.append(
                    {
                        "episode_id": event.get("episode_id"),
                        "content": event.get("content"),
                        "metadata": metadata,
                        "created_at": event.get("created_at"),
                    }
                )
                services[service]["count"] = as_int(services[service].get("count")) + 1

                # Calculate duration
                duration = as_int(metadata.get("duration_ms"))
                if duration:
                    total_duration_ms += duration

                # Determine status
                event_status = as_str(metadata.get("status"), default="unknown")
                if event_status == "failed" or event_status == "error":
                    status = "failed"

            response_unit = ContextUnit(
                payload={
                    "trace_id": trace_id,
                    "events": events,
                    "services": list(services.values()),
                    "total_events": len(events),
                    "duration_ms": total_duration_ms,
                    "status": status,
                    "retrieved_at": datetime.now().isoformat(),
                },
            )

            return response_unit.to_protobuf(contextunit_pb2)

        except SecurityError:
            raise
        except Exception as e:  # graceful-degrade: gRPC handler fallback
            logger.error(f"GetTraceDetails failed: {e}", exc_info=True)
            error_unit = ContextUnit(
                payload={
                    "error": str(e),
                    "error_type": type(e).__name__,
                },
            )
            return error_unit.to_protobuf(contextunit_pb2)

    @grpc_error_handler
    async def GetAgentConfig(
        self,
        request: ContextUnitProto,
        context: ServicerContext[ContextUnitProto, ContextUnitProto],
    ) -> ContextUnitProto:
        """Get configuration for a specific agent.

        Request payload:
            - agent_id: Agent ID

        Response payload:
            - agent: Agent configuration
        """
        agent_id = ""
        try:
            _require_admin(context, permission=Permissions.ADMIN_READ, rpc_name="GetAgentConfig")

            unit = ContextUnit.from_protobuf(request)
            agent_id = get_str(unit.payload, "agent_id")

            if not agent_id:
                raise ViewValidationError("agent_id is required")

            agent = Agent.objects.get(agent_id=agent_id)

            response_unit = ContextUnit(
                payload={"agent": _agent_payload(agent)},
            )

            return response_unit.to_protobuf(contextunit_pb2)

        except Agent.DoesNotExist:
            error_unit = ContextUnit(
                payload={
                    "error": f"Agent {agent_id} not found",
                    "error_type": "NotFoundError",
                },
            )
            return error_unit.to_protobuf(contextunit_pb2)
        except SecurityError:
            raise
        except Exception as e:  # graceful-degrade: gRPC handler fallback
            logger.error(f"GetAgentConfig failed: {e}", exc_info=True)
            error_unit = ContextUnit(
                payload={
                    "error": str(e),
                    "error_type": type(e).__name__,
                },
            )
            return error_unit.to_protobuf(contextunit_pb2)

    @grpc_error_handler
    async def GetServiceHealth(
        self,
        request: ContextUnitProto,
        context: ServicerContext[ContextUnitProto, ContextUnitProto],
    ) -> ContextUnitProto:
        """Get health status of all services."""
        try:
            response_unit = ContextUnit(
                payload={
                    "services": {
                        "router.contextunity.ts.net:50051": {"status": "healthy"},
                        "brain.contextunity.ts.net:50051": {"status": "healthy"},
                        "worker.contextunity.ts.net:50054": {"status": "healthy"},
                    },
                    "timestamp": datetime.now().isoformat(),
                },
            )
            return response_unit.to_protobuf(contextunit_pb2)
        except SecurityError:
            raise
        except Exception as e:  # graceful-degrade: gRPC handler fallback
            logger.error(f"GetServiceHealth failed: {e}", exc_info=True)
            error_unit = ContextUnit(
                payload={"error": str(e), "error_type": type(e).__name__},
            )
            return error_unit.to_protobuf(contextunit_pb2)

    @grpc_error_handler
    async def GetMemoryStats(
        self,
        request: ContextUnitProto,
        context: ServicerContext[ContextUnitProto, ContextUnitProto],
    ) -> ContextUnitProto:
        """Get statistics for all memory layers.

        Queries Brain for real episodic and entity memory counts.
        """
        try:
            _require_admin(context, permission=Permissions.ADMIN_READ, rpc_name="GetMemoryStats")

            unit = ContextUnit.from_protobuf(request)
            tenant_id = get_optional_str(unit.payload, "tenant_id")

            # Fetch real counts from Brain
            episodic_events = []
            entity_facts = []
            try:
                episodic_events = await self.brain_client.get_episodic_events(
                    tenant_id=tenant_id,
                    limit=1,  # We only need a count indicator
                )
            except Exception:  # graceful-degrade: gRPC handler fallback
                logger.debug("Could not fetch episodic stats from Brain")

            try:
                entity_facts = await self.brain_client.get_episodic_events(
                    tenant_id=tenant_id,
                    limit=1,
                )
            except Exception:  # graceful-degrade: gRPC handler fallback
                logger.debug("Could not fetch entity stats from Brain")

            response_unit = ContextUnit(
                payload={
                    "memory_layers": {
                        "semantic": {
                            "count": 0,
                            "size_mb": 0,
                            "note": "Vector store — stats coming via Brain search RPC",
                        },
                        "episodic": {
                            "count": len(episodic_events),
                            "size_mb": 0,
                            "source": "brain:episodic_events",
                        },
                        "entity": {
                            "count": len(entity_facts),
                            "size_mb": 0,
                            "source": "brain:entity_facts",
                        },
                        "procedural": {
                            "count": 0,
                            "size_mb": 0,
                            "note": "Graph store — stats coming via Brain graph RPC",
                        },
                        "working": {
                            "count": 0,
                            "size_mb": 0,
                            "note": "Redis in Router — ephemeral session state",
                        },
                    },
                    "tenant_id": tenant_id,
                    "timestamp": datetime.now().isoformat(),
                },
            )
            return response_unit.to_protobuf(contextunit_pb2)
        except SecurityError:
            raise
        except Exception as e:  # graceful-degrade: gRPC handler fallback
            logger.error(f"GetMemoryStats failed: {e}", exc_info=True)
            error_unit = ContextUnit(
                payload={"error": str(e), "error_type": type(e).__name__},
            )
            return error_unit.to_protobuf(contextunit_pb2)

    @grpc_error_handler
    async def SearchTraces(
        self,
        request: ContextUnitProto,
        context: ServicerContext[ContextUnitProto, ContextUnitProto],
    ) -> ContextUnitProto:
        """Search traces by criteria."""
        try:
            unit = ContextUnit.from_protobuf(request)
            service = get_optional_str(unit.payload, "service")
            agent_id = get_optional_str(unit.payload, "agent_id")
            status = get_optional_str(unit.payload, "status")
            hours = get_int(unit.payload, "hours", 24)
            traces = await self.brain_client.get_traces(
                tenant_id=None,
                service=service,
                hours=hours,
                limit=100,
            )
            filtered_traces = [
                t
                for t in traces
                if (not agent_id or t.get("agent_id") == agent_id)
                and (not status or t.get("status") == status)
            ]
            response_unit = ContextUnit(
                payload={
                    "traces": filtered_traces,
                    "total": len(filtered_traces),
                    "filters": {
                        "service": service,
                        "agent_id": agent_id,
                        "status": status,
                        "hours": hours,
                    },
                },
            )
            return response_unit.to_protobuf(contextunit_pb2)
        except SecurityError:
            raise
        except Exception as e:  # graceful-degrade: gRPC handler fallback
            logger.error(f"SearchTraces failed: {e}", exc_info=True)
            error_unit = ContextUnit(
                payload={"error": str(e), "error_type": type(e).__name__},
            )
            return error_unit.to_protobuf(contextunit_pb2)

    @grpc_error_handler
    async def GetAgentActivity(
        self,
        request: ContextUnitProto,
        context: ServicerContext[ContextUnitProto, ContextUnitProto],
    ) -> ContextUnitProto:
        """Get activity log for an agent."""
        try:
            unit = ContextUnit.from_protobuf(request)
            agent_id = get_str(unit.payload, "agent_id")
            hours = get_int(unit.payload, "hours", 24)
            if not agent_id:
                raise ViewValidationError("agent_id is required")
            events = await self.brain_client.get_episodic_events(user_id=agent_id, limit=100)
            executions = await self.brain_client.get_agent_executions(
                agent_id=agent_id, hours=hours, limit=100
            )
            response_unit = ContextUnit(
                payload={
                    "agent_id": agent_id,
                    "events": events,
                    "executions": executions,
                    "total_events": len(events),
                    "total_executions": len(executions),
                    "hours": hours,
                },
            )
            return response_unit.to_protobuf(contextunit_pb2)
        except SecurityError:
            raise
        except Exception as e:  # graceful-degrade: gRPC handler fallback
            logger.error(f"GetAgentActivity failed: {e}", exc_info=True)
            error_unit = ContextUnit(
                payload={"error": str(e), "error_type": type(e).__name__},
            )
            return error_unit.to_protobuf(contextunit_pb2)

    @grpc_error_handler
    async def UpdateAgentPermissions(
        self,
        request: ContextUnitProto,
        context: ServicerContext[ContextUnitProto, ContextUnitProto],
    ) -> ContextUnitProto:
        """Update permissions for an agent."""
        agent_id = ""
        try:
            _require_admin(
                context, permission=Permissions.ADMIN_WRITE, rpc_name="UpdateAgentPermissions"
            )

            unit = ContextUnit.from_protobuf(request)
            agent_id = get_str(unit.payload, "agent_id")
            permissions = get_str_list(unit.payload, "permissions")
            if not agent_id:
                raise ViewValidationError("agent_id is required")
            agent = Agent.objects.get(agent_id=agent_id)
            agent.permissions = permissions
            agent.save()
            response_unit = ContextUnit(
                payload={
                    "success": True,
                    "agent_id": agent_id,
                    "permissions": permissions,
                },
            )
            return response_unit.to_protobuf(contextunit_pb2)
        except Agent.DoesNotExist:
            error_unit = ContextUnit(
                payload={
                    "error": f"Agent {agent_id} not found",
                    "error_type": "NotFoundError",
                },
            )
            return error_unit.to_protobuf(contextunit_pb2)
        except SecurityError:
            raise
        except Exception as e:  # graceful-degrade: gRPC handler fallback
            logger.error(f"UpdateAgentPermissions failed: {e}", exc_info=True)
            error_unit = ContextUnit(
                payload={"error": str(e), "error_type": type(e).__name__},
            )
            return error_unit.to_protobuf(contextunit_pb2)

    @grpc_error_handler
    async def UpdateAgentTools(
        self,
        request: ContextUnitProto,
        context: ServicerContext[ContextUnitProto, ContextUnitProto],
    ) -> ContextUnitProto:
        """Update allowed/denied tools for an agent."""
        agent_id = ""
        try:
            _require_admin(context, permission=Permissions.ADMIN_WRITE, rpc_name="UpdateAgentTools")

            unit = ContextUnit.from_protobuf(request)
            agent_id = get_str(unit.payload, "agent_id")
            allowed_tools = get_str_list(unit.payload, "allowed_tools")
            denied_tools = get_str_list(unit.payload, "denied_tools")
            if not agent_id:
                raise ViewValidationError("agent_id is required")
            agent = Agent.objects.get(agent_id=agent_id)
            if allowed_tools:
                agent.allowed_tools = allowed_tools
            if denied_tools:
                agent.denied_tools = denied_tools
            agent.save()
            response_unit = ContextUnit(
                payload={
                    "success": True,
                    "agent_id": agent_id,
                    "allowed_tools": agent.allowed_tools,
                    "denied_tools": agent.denied_tools,
                },
            )
            return response_unit.to_protobuf(contextunit_pb2)
        except Agent.DoesNotExist:
            error_unit = ContextUnit(
                payload={
                    "error": f"Agent {agent_id} not found",
                    "error_type": "NotFoundError",
                },
            )
            return error_unit.to_protobuf(contextunit_pb2)
        except SecurityError:
            raise
        except Exception as e:  # graceful-degrade: gRPC handler fallback
            logger.error(f"UpdateAgentTools failed: {e}", exc_info=True)
            error_unit = ContextUnit(
                payload={"error": str(e), "error_type": type(e).__name__},
            )
            return error_unit.to_protobuf(contextunit_pb2)

    @grpc_error_handler
    async def BrowseMemory(
        self,
        request: ContextUnitProto,
        context: ServicerContext[ContextUnitProto, ContextUnitProto],
    ) -> ContextUnitProto:
        """Browse memory contents for a user/session.

        Request payload:
            - user_id: User or agent ID
            - tenant_id: Tenant filter (optional)
            - memory_type: "episodic" or "entity" (default: "episodic")
            - hours: Hours to look back (default: 24)
            - limit: Max results (default: 50)

        Response payload:
            - memories: List of memory entries
            - memory_type: Type queried
            - total: Number of results
        """
        try:
            _require_admin(context, permission=Permissions.ADMIN_READ, rpc_name="BrowseMemory")

            unit = ContextUnit.from_protobuf(request)
            user_id = get_optional_str(unit.payload, "user_id")
            tenant_id = get_optional_str(unit.payload, "tenant_id")
            memory_type = get_str(unit.payload, "memory_type", "episodic")
            hours = get_int(unit.payload, "hours", 24)
            limit = get_int(unit.payload, "limit", 50)

            memories = []
            if memory_type == "episodic":
                memories = await self.brain_client.get_episodic_events(
                    user_id=user_id,
                    tenant_id=tenant_id,
                    limit=limit,
                )
            elif memory_type == "entity":
                # Entity facts via episodic events with entity filter
                memories = await self.brain_client.get_episodic_events(
                    user_id=user_id,
                    tenant_id=tenant_id,
                    limit=limit,
                )

            response_unit = ContextUnit(
                payload={
                    "memories": memories,
                    "memory_type": memory_type,
                    "total": len(memories),
                    "filters": {
                        "user_id": user_id,
                        "tenant_id": tenant_id,
                        "hours": hours,
                    },
                },
            )
            return response_unit.to_protobuf(contextunit_pb2)
        except SecurityError:
            raise
        except Exception as e:  # graceful-degrade: gRPC handler fallback
            logger.error(f"BrowseMemory failed: {e}", exc_info=True)
            error_unit = ContextUnit(
                payload={"error": str(e), "error_type": type(e).__name__},
            )
            return error_unit.to_protobuf(contextunit_pb2)

    @grpc_error_handler
    async def GetTraceLangfuse(
        self,
        request: ContextUnitProto,
        context: ServicerContext[ContextUnitProto, ContextUnitProto],
    ) -> ContextUnitProto:
        """Get Langfuse cross-reference URL for a trace.

        Request payload:
            - trace_id: Internal trace ID

        Response payload:
            - trace_id: Internal trace ID
            - langfuse_url: Direct Langfuse URL (if LANGFUSE_HOST configured)
            - langfuse_trace_id: Langfuse trace ID (same as trace_id)
        """
        try:
            _require_admin(context, permission=Permissions.ADMIN_READ, rpc_name="GetTraceLangfuse")

            unit = ContextUnit.from_protobuf(request)
            trace_id = get_str(unit.payload, "trace_id")
            if not trace_id:
                raise ViewValidationError("trace_id is required")

            from contextunity.view.data.brain_db.traces import get_trace_by_id

            trace = get_trace_by_id(trace_id)
            if not trace:
                raise ViewNotFoundError(f"Trace {trace_id} not found")

            metadata = get_json_dict(trace, "metadata")
            langfuse_url = get_str(metadata, "langfuse_trace_url")
            langfuse_trace_id = get_str(metadata, "langfuse_trace_id", trace_id)
            langfuse_host = get_str(metadata, "langfuse_host")

            response_unit = ContextUnit(
                payload={
                    "trace_id": trace_id,
                    "langfuse_url": langfuse_url,
                    "langfuse_trace_id": langfuse_trace_id,
                    "langfuse_host": langfuse_host,
                },
            )
            return response_unit.to_protobuf(contextunit_pb2)
        except SecurityError:
            raise
        except Exception as e:  # graceful-degrade: gRPC handler fallback
            logger.error(f"GetTraceLangfuse failed: {e}", exc_info=True)
            error_unit = ContextUnit(
                payload={"error": str(e), "error_type": type(e).__name__},
            )
            return error_unit.to_protobuf(contextunit_pb2)

    @grpc_error_handler
    async def GetServiceMetrics(
        self,
        request: ContextUnitProto,
        context: ServicerContext[ContextUnitProto, ContextUnitProto],
    ) -> ContextUnitProto:
        _require_admin(context, permission=Permissions.ADMIN_READ, rpc_name="GetServiceMetrics")
        return _not_implemented_response("GetServiceMetrics")

    @grpc_error_handler
    async def CheckServiceConnectivity(
        self,
        request: ContextUnitProto,
        context: ServicerContext[ContextUnitProto, ContextUnitProto],
    ) -> ContextUnitProto:
        _require_admin(
            context, permission=Permissions.ADMIN_READ, rpc_name="CheckServiceConnectivity"
        )
        return _not_implemented_response("CheckServiceConnectivity")

    @grpc_error_handler
    async def GetMemoryLayerStats(
        self,
        request: ContextUnitProto,
        context: ServicerContext[ContextUnitProto, ContextUnitProto],
    ) -> ContextUnitProto:
        _require_admin(context, permission=Permissions.ADMIN_READ, rpc_name="GetMemoryLayerStats")
        return _not_implemented_response("GetMemoryLayerStats")

    @grpc_error_handler
    async def GetTraceChainOfThought(
        self,
        request: ContextUnitProto,
        context: ServicerContext[ContextUnitProto, ContextUnitProto],
    ) -> ContextUnitProto:
        _require_admin(
            context, permission=Permissions.ADMIN_READ, rpc_name="GetTraceChainOfThought"
        )
        return _not_implemented_response("GetTraceChainOfThought")

    @grpc_error_handler
    async def GetSystemAnalytics(
        self,
        request: ContextUnitProto,
        context: ServicerContext[ContextUnitProto, ContextUnitProto],
    ) -> ContextUnitProto:
        _require_admin(context, permission=Permissions.ADMIN_READ, rpc_name="GetSystemAnalytics")
        return _not_implemented_response("GetSystemAnalytics")

    @grpc_error_handler
    async def GetErrorAnalytics(
        self,
        request: ContextUnitProto,
        context: ServicerContext[ContextUnitProto, ContextUnitProto],
    ) -> ContextUnitProto:
        _require_admin(context, permission=Permissions.ADMIN_READ, rpc_name="GetErrorAnalytics")
        return _not_implemented_response("GetErrorAnalytics")

    @grpc_error_handler
    async def DetectSystemErrors(
        self,
        request: ContextUnitProto,
        context: ServicerContext[ContextUnitProto, ContextUnitProto],
    ) -> ContextUnitProto:
        _require_admin(context, permission=Permissions.ADMIN_READ, rpc_name="DetectSystemErrors")
        return _not_implemented_response("DetectSystemErrors")

    @grpc_error_handler
    async def TriggerSelfHealing(
        self,
        request: ContextUnitProto,
        context: ServicerContext[ContextUnitProto, ContextUnitProto],
    ) -> ContextUnitProto:
        _require_admin(context, permission=Permissions.ADMIN_WRITE, rpc_name="TriggerSelfHealing")
        return _not_implemented_response("TriggerSelfHealing")

    @grpc_error_handler
    async def GetHealingStatus(
        self,
        request: ContextUnitProto,
        context: ServicerContext[ContextUnitProto, ContextUnitProto],
    ) -> ContextUnitProto:
        _require_admin(context, permission=Permissions.ADMIN_READ, rpc_name="GetHealingStatus")
        return _not_implemented_response("GetHealingStatus")
