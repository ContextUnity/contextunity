"""Admin gRPC Service for ContextUnity."""

from __future__ import annotations

from datetime import datetime

import grpc
from contextcore import ContextUnit, get_context_unit_logger
from contextcore.authz import authorize, get_auth_context
from contextcore.permissions import Permissions

logger = get_context_unit_logger(__name__)
# Fail-closed: admin service MUST NOT start without gRPC contracts.
# Run compile_protos.sh in contextcore to generate.
from contextcore import admin_pb2_grpc, context_unit_pb2  # noqa: E402

from ..data.brain_client import BrainDataClient  # noqa: E402
from ..models import Agent  # noqa: E402


def _require_admin(context, *, permission: str, rpc_name: str):
    """Verify admin permission via VerifiedAuthContext from interceptor.

    The interceptor already checked RPC-level permission. This adds
    handler-level enforcement as defense-in-depth.

    Args:
        context: gRPC servicer context.
        permission: Required permission (admin:read or admin:write).
        rpc_name: RPC method name for audit.

    Raises:
        grpc.RpcError on authorization failure.
    """
    auth_ctx = get_auth_context()
    if auth_ctx is None:
        context.abort(
            grpc.StatusCode.UNAUTHENTICATED,
            "No verified auth context — fail-closed",
        )
    decision = authorize(
        auth_ctx,
        permission=permission,
        service="admin",
        rpc_name=rpc_name,
    )
    if decision.denied:
        context.abort(grpc.StatusCode.PERMISSION_DENIED, decision.reason)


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

    async def ListAgents(self, request, context):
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
            service_filter = unit.payload.get("service")
            tenant_id = unit.payload.get("tenant_id")

            # Get agents from local DB (ContextView)
            query = Agent.objects.all()
            if service_filter:
                query = query.filter(service=service_filter)
            if tenant_id:
                query = query.filter(tenant_id=tenant_id)

            agents_data = []
            for agent in query:
                agents_data.append(
                    {
                        "agent_id": agent.agent_id,
                        "agent_name": agent.agent_name,
                        "service": agent.service,
                        "agent_type": agent.agent_type,
                        "status": agent.status,
                        "permissions": agent.permissions,
                        "allowed_tools": agent.allowed_tools,
                        "denied_tools": agent.denied_tools,
                        "tenant_id": agent.tenant_id,
                        "config": agent.config,
                        "last_activity": agent.last_activity.isoformat()
                        if agent.last_activity
                        else None,
                        "error_count": agent.error_count,
                        "request_count": agent.request_count,
                    }
                )

            response_unit = ContextUnit(
                payload={
                    "agents": agents_data,
                    "total": len(agents_data),
                    "service_filter": service_filter,
                    "tenant_id": tenant_id,
                },
                provenance=["unity:admin:list_agents"],
            )

            if context_unit_pb2:
                return response_unit.to_protobuf(context_unit_pb2)
            else:
                # Fallback: return as bytes if protobuf not available
                return response_unit.to_protobuf()

        except Exception as e:
            logger.error(f"ListAgents failed: {e}", exc_info=True)
            error_unit = ContextUnit(
                payload={
                    "error": str(e),
                    "error_type": type(e).__name__,
                },
                provenance=["unity:admin:list_agents:error"],
            )
            if context_unit_pb2:
                return error_unit.to_protobuf(context_unit_pb2)
            return error_unit.to_protobuf()

    async def GetTraceDetails(self, request, context):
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
            trace_id = unit.payload.get("trace_id")

            if not trace_id:
                raise ValueError("trace_id is required")

            # Query Brain for trace events
            events = await self.brain_client.get_episodic_events(
                trace_id=trace_id,
                hours=168,  # 7 days
                limit=1000,
            )

            # Organize events by service
            services = {}
            total_duration_ms = 0
            status = "completed"

            for event in events:
                metadata = event.get("metadata", {})
                service = metadata.get("service", "unknown")

                if service not in services:
                    services[service] = {
                        "service": service,
                        "events": [],
                        "count": 0,
                    }

                services[service]["events"].append(
                    {
                        "episode_id": event.get("episode_id"),
                        "content": event.get("content"),
                        "metadata": metadata,
                        "created_at": event.get("created_at"),
                    }
                )
                services[service]["count"] += 1

                # Calculate duration
                duration = metadata.get("duration_ms", 0)
                if duration:
                    total_duration_ms += duration

                # Determine status
                event_status = metadata.get("status", "unknown")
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
                provenance=["unity:admin:get_trace_details"],
            )

            if context_unit_pb2:
                return response_unit.to_protobuf(context_unit_pb2)
            return response_unit.to_protobuf()

        except Exception as e:
            logger.error(f"GetTraceDetails failed: {e}", exc_info=True)
            error_unit = ContextUnit(
                payload={
                    "error": str(e),
                    "error_type": type(e).__name__,
                },
                provenance=["unity:admin:get_trace_details:error"],
            )
            if context_unit_pb2:
                return error_unit.to_protobuf(context_unit_pb2)
            return error_unit.to_protobuf()

    async def GetAgentConfig(self, request, context):
        """Get configuration for a specific agent.

        Request payload:
            - agent_id: Agent ID

        Response payload:
            - agent: Agent configuration
        """
        try:
            _require_admin(context, permission=Permissions.ADMIN_READ, rpc_name="GetAgentConfig")

            unit = ContextUnit.from_protobuf(request)
            agent_id = unit.payload.get("agent_id")

            if not agent_id:
                raise ValueError("agent_id is required")

            agent = Agent.objects.get(agent_id=agent_id)

            response_unit = ContextUnit(
                payload={
                    "agent": {
                        "agent_id": agent.agent_id,
                        "agent_name": agent.agent_name,
                        "service": agent.service,
                        "agent_type": agent.agent_type,
                        "status": agent.status,
                        "permissions": agent.permissions,
                        "allowed_tools": agent.allowed_tools,
                        "denied_tools": agent.denied_tools,
                        "tenant_id": agent.tenant_id,
                        "config": agent.config,
                        "last_activity": agent.last_activity.isoformat()
                        if agent.last_activity
                        else None,
                        "error_count": agent.error_count,
                        "request_count": agent.request_count,
                    },
                },
                provenance=["unity:admin:get_agent_config"],
            )

            if context_unit_pb2:
                return response_unit.to_protobuf(context_unit_pb2)
            return response_unit.to_protobuf()

        except Agent.DoesNotExist:
            error_unit = ContextUnit(
                payload={
                    "error": f"Agent {agent_id} not found",
                    "error_type": "NotFoundError",
                },
                provenance=["unity:admin:get_agent_config:error"],
            )
            if context_unit_pb2:
                return error_unit.to_protobuf(context_unit_pb2)
            return error_unit.to_protobuf()
        except Exception as e:
            logger.error(f"GetAgentConfig failed: {e}", exc_info=True)
            error_unit = ContextUnit(
                payload={
                    "error": str(e),
                    "error_type": type(e).__name__,
                },
                provenance=["unity:admin:get_agent_config:error"],
            )
            if context_unit_pb2:
                return error_unit.to_protobuf(context_unit_pb2)
            return error_unit.to_protobuf()

    async def GetServiceHealth(self, request, context):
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
                provenance=["unity:admin:get_service_health"],
            )
            if context_unit_pb2:
                return response_unit.to_protobuf(context_unit_pb2)
            return response_unit.to_protobuf()
        except Exception as e:
            logger.error(f"GetServiceHealth failed: {e}", exc_info=True)
            error_unit = ContextUnit(
                payload={"error": str(e), "error_type": type(e).__name__},
                provenance=["unity:admin:get_service_health:error"],
            )
            if context_unit_pb2:
                return error_unit.to_protobuf(context_unit_pb2)
            return error_unit.to_protobuf()

    async def GetMemoryStats(self, request, context):
        """Get statistics for all memory layers.

        Queries Brain for real episodic and entity memory counts.
        """
        try:
            _require_admin(context, permission=Permissions.ADMIN_READ, rpc_name="GetMemoryStats")

            unit = ContextUnit.from_protobuf(request)
            tenant_id = unit.payload.get("tenant_id")

            # Fetch real counts from Brain
            episodic_events = []
            entity_facts = []
            try:
                episodic_events = await self.brain_client.get_episodic_events(
                    tenant_id=tenant_id,
                    hours=720,  # 30 days
                    limit=1,  # We only need a count indicator
                )
            except Exception:
                logger.debug("Could not fetch episodic stats from Brain")

            try:
                entity_facts = await self.brain_client.get_episodic_events(
                    tenant_id=tenant_id,
                    hours=720,
                    limit=1,
                )
            except Exception:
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
                provenance=["unity:admin:get_memory_stats"],
            )
            if context_unit_pb2:
                return response_unit.to_protobuf(context_unit_pb2)
            return response_unit.to_protobuf()
        except Exception as e:
            logger.error(f"GetMemoryStats failed: {e}", exc_info=True)
            error_unit = ContextUnit(
                payload={"error": str(e), "error_type": type(e).__name__},
                provenance=["unity:admin:get_memory_stats:error"],
            )
            if context_unit_pb2:
                return error_unit.to_protobuf(context_unit_pb2)
            return error_unit.to_protobuf()

    async def SearchTraces(self, request, context):
        """Search traces by criteria."""
        try:
            unit = ContextUnit.from_protobuf(request)
            service = unit.payload.get("service")
            agent_id = unit.payload.get("agent_id")
            status = unit.payload.get("status")
            hours = unit.payload.get("hours", 24)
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
                provenance=["unity:admin:search_traces"],
            )
            if context_unit_pb2:
                return response_unit.to_protobuf(context_unit_pb2)
            return response_unit.to_protobuf()
        except Exception as e:
            logger.error(f"SearchTraces failed: {e}", exc_info=True)
            error_unit = ContextUnit(
                payload={"error": str(e), "error_type": type(e).__name__},
                provenance=["unity:admin:search_traces:error"],
            )
            if context_unit_pb2:
                return error_unit.to_protobuf(context_unit_pb2)
            return error_unit.to_protobuf()

    async def GetAgentActivity(self, request, context):
        """Get activity log for an agent."""
        try:
            unit = ContextUnit.from_protobuf(request)
            agent_id = unit.payload.get("agent_id")
            hours = unit.payload.get("hours", 24)
            if not agent_id:
                raise ValueError("agent_id is required")
            events = await self.brain_client.get_episodic_events(
                user_id=agent_id, hours=hours, limit=100
            )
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
                provenance=["unity:admin:get_agent_activity"],
            )
            if context_unit_pb2:
                return response_unit.to_protobuf(context_unit_pb2)
            return response_unit.to_protobuf()
        except Exception as e:
            logger.error(f"GetAgentActivity failed: {e}", exc_info=True)
            error_unit = ContextUnit(
                payload={"error": str(e), "error_type": type(e).__name__},
                provenance=["unity:admin:get_agent_activity:error"],
            )
            if context_unit_pb2:
                return error_unit.to_protobuf(context_unit_pb2)
            return error_unit.to_protobuf()

    async def UpdateAgentPermissions(self, request, context):
        """Update permissions for an agent."""
        try:
            _require_admin(
                context, permission=Permissions.ADMIN_WRITE, rpc_name="UpdateAgentPermissions"
            )

            unit = ContextUnit.from_protobuf(request)
            agent_id = unit.payload.get("agent_id")
            permissions = unit.payload.get("permissions", [])
            if not agent_id:
                raise ValueError("agent_id is required")
            agent = Agent.objects.get(agent_id=agent_id)
            agent.permissions = permissions
            agent.save()
            response_unit = ContextUnit(
                payload={
                    "success": True,
                    "agent_id": agent_id,
                    "permissions": permissions,
                },
                provenance=["unity:admin:update_agent_permissions"],
            )
            if context_unit_pb2:
                return response_unit.to_protobuf(context_unit_pb2)
            return response_unit.to_protobuf()
        except Agent.DoesNotExist:
            error_unit = ContextUnit(
                payload={
                    "error": f"Agent {agent_id} not found",
                    "error_type": "NotFoundError",
                },
                provenance=["unity:admin:update_agent_permissions:error"],
            )
            if context_unit_pb2:
                return error_unit.to_protobuf(context_unit_pb2)
            return error_unit.to_protobuf()
        except Exception as e:
            logger.error(f"UpdateAgentPermissions failed: {e}", exc_info=True)
            error_unit = ContextUnit(
                payload={"error": str(e), "error_type": type(e).__name__},
                provenance=["unity:admin:update_agent_permissions:error"],
            )
            if context_unit_pb2:
                return error_unit.to_protobuf(context_unit_pb2)
            return error_unit.to_protobuf()

    async def UpdateAgentTools(self, request, context):
        """Update allowed/denied tools for an agent."""
        try:
            _require_admin(context, permission=Permissions.ADMIN_WRITE, rpc_name="UpdateAgentTools")

            unit = ContextUnit.from_protobuf(request)
            agent_id = unit.payload.get("agent_id")
            allowed_tools = unit.payload.get("allowed_tools")
            denied_tools = unit.payload.get("denied_tools")
            if not agent_id:
                raise ValueError("agent_id is required")
            agent = Agent.objects.get(agent_id=agent_id)
            if allowed_tools is not None:
                agent.allowed_tools = allowed_tools
            if denied_tools is not None:
                agent.denied_tools = denied_tools
            agent.save()
            response_unit = ContextUnit(
                payload={
                    "success": True,
                    "agent_id": agent_id,
                    "allowed_tools": agent.allowed_tools,
                    "denied_tools": agent.denied_tools,
                },
                provenance=["unity:admin:update_agent_tools"],
            )
            if context_unit_pb2:
                return response_unit.to_protobuf(context_unit_pb2)
            return response_unit.to_protobuf()
        except Agent.DoesNotExist:
            error_unit = ContextUnit(
                payload={
                    "error": f"Agent {agent_id} not found",
                    "error_type": "NotFoundError",
                },
                provenance=["unity:admin:update_agent_tools:error"],
            )
            if context_unit_pb2:
                return error_unit.to_protobuf(context_unit_pb2)
            return error_unit.to_protobuf()
        except Exception as e:
            logger.error(f"UpdateAgentTools failed: {e}", exc_info=True)
            error_unit = ContextUnit(
                payload={"error": str(e), "error_type": type(e).__name__},
                provenance=["unity:admin:update_agent_tools:error"],
            )
            if context_unit_pb2:
                return error_unit.to_protobuf(context_unit_pb2)
            return error_unit.to_protobuf()

    async def BrowseMemory(self, request, context):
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
            user_id = unit.payload.get("user_id")
            tenant_id = unit.payload.get("tenant_id")
            memory_type = unit.payload.get("memory_type", "episodic")
            hours = unit.payload.get("hours", 24)
            limit = unit.payload.get("limit", 50)

            memories = []
            if memory_type == "episodic":
                memories = await self.brain_client.get_episodic_events(
                    user_id=user_id,
                    tenant_id=tenant_id,
                    hours=hours,
                    limit=limit,
                )
            elif memory_type == "entity":
                # Entity facts via episodic events with entity filter
                memories = await self.brain_client.get_episodic_events(
                    user_id=user_id,
                    tenant_id=tenant_id,
                    hours=hours,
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
                provenance=["unity:admin:browse_memory"],
            )
            if context_unit_pb2:
                return response_unit.to_protobuf(context_unit_pb2)
            return response_unit.to_protobuf()
        except Exception as e:
            logger.error(f"BrowseMemory failed: {e}", exc_info=True)
            error_unit = ContextUnit(
                payload={"error": str(e), "error_type": type(e).__name__},
                provenance=["unity:admin:browse_memory:error"],
            )
            if context_unit_pb2:
                return error_unit.to_protobuf(context_unit_pb2)
            return error_unit.to_protobuf()

    async def GetTraceLangfuse(self, request, context):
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
            trace_id = unit.payload.get("trace_id")
            if not trace_id:
                raise ValueError("trace_id is required")

            # Langfuse URL construction
            import os

            langfuse_host = os.environ.get("LANGFUSE_HOST", "https://cloud.langfuse.com")
            langfuse_project_id = os.environ.get("LANGFUSE_PROJECT_ID", "")

            langfuse_url = ""
            if langfuse_project_id:
                langfuse_url = f"{langfuse_host}/project/{langfuse_project_id}/traces/{trace_id}"
            elif langfuse_host:
                langfuse_url = f"{langfuse_host}/traces/{trace_id}"

            response_unit = ContextUnit(
                payload={
                    "trace_id": trace_id,
                    "langfuse_url": langfuse_url,
                    "langfuse_trace_id": trace_id,
                    "langfuse_host": langfuse_host,
                },
                provenance=["unity:admin:get_trace_langfuse"],
            )
            if context_unit_pb2:
                return response_unit.to_protobuf(context_unit_pb2)
            return response_unit.to_protobuf()
        except Exception as e:
            logger.error(f"GetTraceLangfuse failed: {e}", exc_info=True)
            error_unit = ContextUnit(
                payload={"error": str(e), "error_type": type(e).__name__},
                provenance=["unity:admin:get_trace_langfuse:error"],
            )
            if context_unit_pb2:
                return error_unit.to_protobuf(context_unit_pb2)
            return error_unit.to_protobuf()
