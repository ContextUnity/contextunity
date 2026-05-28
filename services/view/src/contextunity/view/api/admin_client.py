"""Admin Client for ContextUnity Admin API."""

from __future__ import annotations

from typing import TYPE_CHECKING, Any, List, Optional

from contextunity.core import ContextUnit, admin_pb2_grpc, contextunit_pb2, get_contextunit_logger
from contextunity.core.grpc_utils import create_channel
from contextunity.core.token_utils import create_grpc_metadata_with_token

if TYPE_CHECKING:
    from contextunity.core.config import SharedConfig

logger = get_contextunit_logger(__name__)


class AdminClient:
    """Client for ContextUnity Admin gRPC Service.

    Always sends a ContextToken in gRPC metadata so Brain can enforce
    access control. Use ``get_view_admin_token()`` from
    ``contextunity.api.admin_token`` as the default token.
    """

    def __init__(
        self,
        endpoint: str,
        mode: str = "grpc",
        token=None,
        config: "SharedConfig | None" = None,
    ):
        """Initialize the admin gRPC client.

        Args:
            endpoint (str): The endpoint parameter.
            mode (str): The mode parameter.
            token (Any): The security token for authentication.
        """
        self.endpoint = endpoint
        self.mode = mode
        self.config = config
        if token is None:
            from contextunity.view.api.admin_token import get_view_admin_token

            self._token = get_view_admin_token()
        else:
            self._token = token
        self._channel: Any = None
        self._stub: admin_pb2_grpc.AdminServiceStub | None = None

    async def _ensure_connected(self):
        """Ensure gRPC connection is established (TLS-aware via GRPC_TLS_ENABLED env var)."""
        if not self._channel:
            self._channel = create_channel(self.endpoint, config=self.config)
            self._stub = admin_pb2_grpc.AdminServiceStub(self._channel)
        assert self._stub is not None

    def _get_stub(self) -> Any:
        """Return the connected stub (must call _ensure_connected first)."""
        assert self._stub is not None, "Call _ensure_connected() before using the stub."
        return self._stub

    def _metadata(self) -> list[tuple[str, str]] | None:
        """Build gRPC metadata with token if available.

        Returns:
            list[tuple[str, str]] | None: A list of list[tuple[str, str]] | None.
        """
        if self._token is None:
            return None
        from contextunity.core.signing import get_signing_backend

        backend = get_signing_backend()
        return create_grpc_metadata_with_token(self._token, backend=backend)

    async def get_service_health(self) -> ContextUnit:
        """Get health status of all services.

        Returns:
            ContextUnit: An instance of ContextUnit.
        """
        await self._ensure_connected()

        unit = ContextUnit(
            payload={},
        )

        response = await self._get_stub().GetServiceHealth(
            unit.to_protobuf(contextunit_pb2),
            metadata=self._metadata(),
        )
        return ContextUnit.from_protobuf(response)

    async def get_service_metrics(self, service_endpoint: str) -> ContextUnit:
        """Get detailed metrics for a service.

        Args:
            service_endpoint (str): The service endpoint parameter.

        Returns:
            ContextUnit: An instance of ContextUnit.
        """
        await self._ensure_connected()

        unit = ContextUnit(
            payload={"service_endpoint": service_endpoint},
        )

        response = await self._get_stub().GetServiceMetrics(
            unit.to_protobuf(contextunit_pb2),
            metadata=self._metadata(),
        )
        return ContextUnit.from_protobuf(response)

    async def check_service_connectivity(self, service_endpoint: str) -> ContextUnit:
        """Test connectivity to a service.

        Args:
            service_endpoint (str): The service endpoint parameter.

        Returns:
            ContextUnit: An instance of ContextUnit.
        """
        await self._ensure_connected()

        unit = ContextUnit(
            payload={"service_endpoint": service_endpoint},
        )

        response = await self._get_stub().CheckServiceConnectivity(
            unit.to_protobuf(contextunit_pb2),
            metadata=self._metadata(),
        )
        return ContextUnit.from_protobuf(response)

    async def get_memory_stats(self, tenant_id: Optional[str] = None) -> ContextUnit:
        """Get statistics for all memory layers.

        Args:
            tenant_id (Optional[str]): The tenant id parameter.

        Returns:
            ContextUnit: An instance of ContextUnit.
        """
        await self._ensure_connected()

        unit = ContextUnit(
            payload={"tenant_id": tenant_id} if tenant_id else {},
        )

        response = await self._get_stub().GetMemoryStats(
            unit.to_protobuf(contextunit_pb2),
            metadata=self._metadata(),
        )
        return ContextUnit.from_protobuf(response)

    async def get_memory_layer_stats(
        self,
        layer: str,
        tenant_id: Optional[str] = None,
    ) -> ContextUnit:
        """Get statistics for a specific memory layer.

        Args:
            layer (str): The layer parameter.
            tenant_id (Optional[str]): The tenant id parameter.

        Returns:
            ContextUnit: An instance of ContextUnit.
        """
        await self._ensure_connected()

        unit = ContextUnit(
            payload={
                "layer": layer,
                "tenant_id": tenant_id,
            },
        )

        response = await self._get_stub().GetMemoryLayerStats(
            unit.to_protobuf(contextunit_pb2),
            metadata=self._metadata(),
        )
        return ContextUnit.from_protobuf(response)

    async def get_memory_usage(self, tenant_id: Optional[str] = None) -> ContextUnit:
        """Get memory usage breakdown.

        Args:
            tenant_id (Optional[str]): The tenant id parameter.

        Returns:
            ContextUnit: An instance of ContextUnit.
        """
        await self._ensure_connected()

        unit = ContextUnit(
            payload={"tenant_id": tenant_id} if tenant_id else {},
        )

        response = await self._get_stub().GetMemoryUsage(
            unit.to_protobuf(contextunit_pb2),
            metadata=self._metadata(),
        )
        return ContextUnit.from_protobuf(response)

    async def list_agents(self, service: Optional[str] = None) -> ContextUnit:
        """List all agents.

        Args:
            service (Optional[str]): The service parameter.

        Returns:
            ContextUnit: An instance of ContextUnit.
        """
        await self._ensure_connected()

        unit = ContextUnit(
            payload={"service": service} if service else {},
        )

        response = await self._get_stub().ListAgents(
            unit.to_protobuf(contextunit_pb2),
            metadata=self._metadata(),
        )
        return ContextUnit.from_protobuf(response)

    async def get_agent_config(self, agent_id: str) -> ContextUnit:
        """Get agent configuration.

        Args:
            agent_id (str): The agent id parameter.

        Returns:
            ContextUnit: An instance of ContextUnit.
        """
        await self._ensure_connected()

        unit = ContextUnit(
            payload={"agent_id": agent_id},
        )

        response = await self._get_stub().GetAgentConfig(
            unit.to_protobuf(contextunit_pb2),
            metadata=self._metadata(),
        )
        return ContextUnit.from_protobuf(response)

    async def update_agent_permissions(
        self,
        agent_id: str,
        permissions: List[str],
    ) -> ContextUnit:
        """Update agent permissions.

        Args:
            agent_id (str): The agent id parameter.
            permissions (List[str]): The permissions parameter.

        Returns:
            ContextUnit: An instance of ContextUnit.
        """
        await self._ensure_connected()

        unit = ContextUnit(
            payload={
                "agent_id": agent_id,
                "permissions": permissions,
            },
        )

        response = await self._get_stub().UpdateAgentPermissions(
            unit.to_protobuf(contextunit_pb2),
            metadata=self._metadata(),
        )
        return ContextUnit.from_protobuf(response)

    async def get_agent_activity(
        self,
        agent_id: str,
        hours: int = 24,
    ) -> ContextUnit:
        """Get agent activity log.

        Args:
            agent_id (str): The agent id parameter.
            hours (int): The hours parameter.

        Returns:
            ContextUnit: An instance of ContextUnit.
        """
        await self._ensure_connected()

        unit = ContextUnit(
            payload={
                "agent_id": agent_id,
                "hours": hours,
            },
        )

        response = await self._get_stub().GetAgentActivity(
            unit.to_protobuf(contextunit_pb2),
            metadata=self._metadata(),
        )
        return ContextUnit.from_protobuf(response)

    async def get_trace_details(self, trace_id: str) -> ContextUnit:
        """Get trace details.

        Args:
            trace_id (str): The trace id parameter.

        Returns:
            ContextUnit: An instance of ContextUnit.
        """
        await self._ensure_connected()

        unit = ContextUnit(
            payload={"trace_id": trace_id},
        )

        response = await self._get_stub().GetTraceDetails(
            unit.to_protobuf(contextunit_pb2),
            metadata=self._metadata(),
        )
        return ContextUnit.from_protobuf(response)

    async def search_traces(
        self,
        service: Optional[str] = None,
        agent_id: Optional[str] = None,
        status: Optional[str] = None,
        hours: int = 24,
    ) -> ContextUnit:
        """Search traces.

        Args:
            service (Optional[str]): The service parameter.
            agent_id (Optional[str]): The agent id parameter.
            status (Optional[str]): The status parameter.
            hours (int): The hours parameter.

        Returns:
            ContextUnit: An instance of ContextUnit.
        """
        await self._ensure_connected()

        payload: dict[str, Any] = {"hours": hours}
        if service:
            payload["service"] = service
        if agent_id:
            payload["agent_id"] = agent_id
        if status:
            payload["status"] = status

        unit = ContextUnit(
            payload=payload,
        )

        response = await self._get_stub().SearchTraces(
            unit.to_protobuf(contextunit_pb2),
            metadata=self._metadata(),
        )
        return ContextUnit.from_protobuf(response)

    async def get_trace_chain_of_thought(self, trace_id: str) -> ContextUnit:
        """Get trace chain of thought.

        Args:
            trace_id (str): The trace id parameter.

        Returns:
            ContextUnit: An instance of ContextUnit.
        """
        await self._ensure_connected()

        unit = ContextUnit(
            payload={"trace_id": trace_id},
        )

        response = await self._get_stub().GetTraceChainOfThought(
            unit.to_protobuf(contextunit_pb2),
            metadata=self._metadata(),
        )
        return ContextUnit.from_protobuf(response)

    async def get_trace_langfuse(self, trace_id: str) -> ContextUnit:
        """Get Langfuse cross-reference URL for a trace.

        Args:
            trace_id (str): The trace id parameter.

        Returns:
            ContextUnit: An instance of ContextUnit.
        """
        await self._ensure_connected()

        unit = ContextUnit(
            payload={"trace_id": trace_id},
        )

        response = await self._get_stub().GetTraceLangfuse(
            unit.to_protobuf(contextunit_pb2),
            metadata=self._metadata(),
        )
        return ContextUnit.from_protobuf(response)

    async def browse_memory(
        self,
        user_id: Optional[str] = None,
        tenant_id: Optional[str] = None,
        memory_type: str = "episodic",
        hours: int = 24,
        limit: int = 50,
    ) -> ContextUnit:
        """Browse memory contents for a user or agent.

        Args:
            user_id (Optional[str]): The user id parameter.
            tenant_id (Optional[str]): The tenant id parameter.
            memory_type (str): The memory type parameter.
            hours (int): The hours parameter.
            limit (int): The limit parameter.

        Returns:
            ContextUnit: An instance of ContextUnit.
        """
        await self._ensure_connected()

        payload = {
            "memory_type": memory_type,
            "hours": hours,
            "limit": limit,
        }
        if user_id:
            payload["user_id"] = user_id
        if tenant_id:
            payload["tenant_id"] = tenant_id

        unit = ContextUnit(
            payload=payload,
        )

        response = await self._get_stub().BrowseMemory(
            unit.to_protobuf(contextunit_pb2),
            metadata=self._metadata(),
        )
        return ContextUnit.from_protobuf(response)

    async def get_system_analytics(self, hours: int = 24) -> ContextUnit:
        """Get system analytics.

        Args:
            hours (int): The hours parameter.

        Returns:
            ContextUnit: An instance of ContextUnit.
        """
        await self._ensure_connected()

        unit = ContextUnit(
            payload={"hours": hours},
        )

        response = await self._get_stub().GetSystemAnalytics(
            unit.to_protobuf(contextunit_pb2),
            metadata=self._metadata(),
        )
        return ContextUnit.from_protobuf(response)

    async def get_error_analytics(self, hours: int = 24) -> ContextUnit:
        """Get error analytics.

        Args:
            hours (int): The hours parameter.

        Returns:
            ContextUnit: An instance of ContextUnit.
        """
        await self._ensure_connected()

        unit = ContextUnit(
            payload={"hours": hours},
        )

        response = await self._get_stub().GetErrorAnalytics(
            unit.to_protobuf(contextunit_pb2),
            metadata=self._metadata(),
        )
        return ContextUnit.from_protobuf(response)

    async def get_performance_analytics(self, hours: int = 24) -> ContextUnit:
        """Get performance analytics.

        Args:
            hours (int): The hours parameter.

        Returns:
            ContextUnit: An instance of ContextUnit.
        """
        await self._ensure_connected()

        unit = ContextUnit(
            payload={"hours": hours},
        )

        response = await self._get_stub().GetPerformanceAnalytics(
            unit.to_protobuf(contextunit_pb2),
            metadata=self._metadata(),
        )
        return ContextUnit.from_protobuf(response)

    async def detect_errors(self) -> ContextUnit:
        """Detect errors.

        Returns:
            ContextUnit: An instance of ContextUnit.
        """
        await self._ensure_connected()

        unit = ContextUnit(
            payload={},
        )

        response = await self._get_stub().DetectErrors(
            unit.to_protobuf(contextunit_pb2),
            metadata=self._metadata(),
        )
        return ContextUnit.from_protobuf(response)

    async def heal_service(
        self,
        service_endpoint: str,
        error_type: Optional[str] = None,
    ) -> ContextUnit:
        """Heal a service.

        Args:
            service_endpoint (str): The service endpoint parameter.
            error_type (Optional[str]): The error type parameter.

        Returns:
            ContextUnit: An instance of ContextUnit.
        """
        await self._ensure_connected()

        payload = {"service_endpoint": service_endpoint}
        if error_type:
            payload["error_type"] = error_type

        unit = ContextUnit(
            payload=payload,
        )

        response = await self._get_stub().HealService(
            unit.to_protobuf(contextunit_pb2),
            metadata=self._metadata(),
        )
        return ContextUnit.from_protobuf(response)

    async def get_healing_status(
        self,
        service_endpoint: Optional[str] = None,
    ) -> ContextUnit:
        """Get healing status.

        Args:
            service_endpoint (Optional[str]): The service endpoint parameter.

        Returns:
            ContextUnit: An instance of ContextUnit.
        """
        await self._ensure_connected()

        unit = ContextUnit(
            payload={"service_endpoint": service_endpoint} if service_endpoint else {},
        )

        response = await self._get_stub().GetHealingStatus(
            unit.to_protobuf(contextunit_pb2),
            metadata=self._metadata(),
        )
        return ContextUnit.from_protobuf(response)

    async def get_service_logs(
        self,
        service_endpoint: str,
        lines: int = 100,
    ) -> ContextUnit:
        """Get service logs.

        Args:
            service_endpoint (str): The service endpoint parameter.
            lines (int): The lines parameter.

        Returns:
            ContextUnit: An instance of ContextUnit.
        """
        await self._ensure_connected()

        unit = ContextUnit(
            payload={
                "service_endpoint": service_endpoint,
                "lines": lines,
            },
        )

        response = await self._get_stub().GetServiceLogs(
            unit.to_protobuf(contextunit_pb2),
            metadata=self._metadata(),
        )
        return ContextUnit.from_protobuf(response)

    async def restart_agent(self, agent_id: str) -> ContextUnit:
        """Restart an agent.

        Args:
            agent_id (str): The agent id parameter.

        Returns:
            ContextUnit: An instance of ContextUnit.
        """
        await self._ensure_connected()

        unit = ContextUnit(
            payload={"agent_id": agent_id},
        )

        response = await self._get_stub().RestartAgent(
            unit.to_protobuf(contextunit_pb2),
            metadata=self._metadata(),
        )
        return ContextUnit.from_protobuf(response)

    async def pause_agent(self, agent_id: str) -> ContextUnit:
        """Pause an agent.

        Args:
            agent_id (str): The agent id parameter.

        Returns:
            ContextUnit: An instance of ContextUnit.
        """
        await self._ensure_connected()

        unit = ContextUnit(
            payload={"agent_id": agent_id},
        )

        response = await self._get_stub().PauseAgent(
            unit.to_protobuf(contextunit_pb2),
            metadata=self._metadata(),
        )
        return ContextUnit.from_protobuf(response)

    async def resume_agent(self, agent_id: str) -> ContextUnit:
        """Resume an agent.

        Args:
            agent_id (str): The agent id parameter.

        Returns:
            ContextUnit: An instance of ContextUnit.
        """
        await self._ensure_connected()

        unit = ContextUnit(
            payload={"agent_id": agent_id},
        )

        response = await self._get_stub().ResumeAgent(
            unit.to_protobuf(contextunit_pb2),
            metadata=self._metadata(),
        )
        return ContextUnit.from_protobuf(response)
