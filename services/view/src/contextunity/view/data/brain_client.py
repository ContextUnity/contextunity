"""BrainDataClient — Client for reading data from contextunity.brain via gRPC."""

from contextunity.core import get_contextunit_logger
from contextunity.core.narrowing import as_int, as_json_dict, as_json_dict_list, as_str
from contextunity.core.sdk import BrainClient
from contextunity.core.sdk.payload import get_int
from contextunity.core.types import JsonDict, JsonValue

logger = get_contextunit_logger(__name__)


class BrainDataClient:
    """Client for reading data from Brain via gRPC.

    Uses BrainClient SDK methods:
    - get_traces: execution traces (already recorded by reflect_dispatcher)
    - get_recent_episodes: episodic events (newly added to reflect_dispatcher)
    - get_episode_stats: memory statistics
    """

    def __init__(
        self,
        brain_endpoint: str = "",
        redis_url: str = "",
        cache_ttl: int = 60,
        key_prefix: str = "contextunity.view:cache:",
        tenant_id: str | None = None,
    ):
        """Initialize BrainDataClient.

        Args:
            brain_endpoint: Brain gRPC endpoint (legacy fallback)
            redis_url: Redis connection URL
            cache_ttl: Cache TTL in seconds
            key_prefix: Prefix for cache keys
            tenant_id: Tenant to discover (if None, discovers shared/any)
        """
        self._brain_endpoint = brain_endpoint if brain_endpoint else None
        self._default_tenant = tenant_id or "default"
        self._brain_clients: dict[str, BrainClient] = {}

    def _brain_client(self, tenant_id: str | None = None) -> BrainClient:
        """Return a read-only Brain client scoped to the requested tenant."""
        tenant = tenant_id or self._default_tenant
        if tenant not in self._brain_clients:
            from contextunity.view.core.brain_token import get_brain_service_token

            self._brain_clients[tenant] = BrainClient(
                tenant_id=tenant,
                host=self._brain_endpoint,
                token=get_brain_service_token(allowed_tenants=(tenant,)),
            )
        return self._brain_clients[tenant]

    async def get_agent_executions(
        self,
        agent_id: str | None = None,
        tenant_id: str | None = None,
        hours: int = 24,
        limit: int = 100,
    ) -> list[JsonDict]:
        """Get agent executions from Brain traces.

        Reads from Brain's trace table (populated by reflect_dispatcher).
        """
        try:
            tenant = tenant_id or self._default_tenant
            traces = await self._brain_client(tenant).get_traces(
                tenant_id=tenant,
                agent_id=agent_id,
                limit=limit,
            )

            executions: list[JsonDict] = []
            for t in traces:
                trace = as_json_dict(t)
                tool_calls = as_json_dict_list(trace.get("tool_calls"))
                token_usage = as_json_dict(trace.get("token_usage"))

                total_tokens = get_int(token_usage, "input_tokens", 0) + get_int(
                    token_usage, "output_tokens", 0
                )

                tool_call_values: list[JsonValue] = [entry for entry in tool_calls]

                executions.append(
                    {
                        "execution_id": as_str(trace.get("id")),
                        "agent_id": as_str(trace.get("agent_id")),
                        "tenant_id": tenant,
                        "session_id": as_str(trace.get("session_id")),
                        "trace_id": as_str(trace.get("id")),
                        "status": "completed",
                        "task": {},
                        "result": None,
                        "error": None,
                        "duration_ms": as_int(trace.get("timing_ms")),
                        "tokens_used": total_tokens,
                        "cost_usd": 0,
                        "started_at": trace.get("created_at"),
                        "completed_at": trace.get("created_at"),
                        "tool_calls": tool_call_values,
                        "graph_name": as_str(trace.get("graph_name")),
                        "platform": as_str(trace.get("platform")),
                        "iterations": as_int(trace.get("iterations")),
                    }
                )

            return executions

        except Exception as e:
            logger.error("Agent executions query failed: %s", e, exc_info=True)
            return []

    async def get_episode_stats(
        self,
        tenant_id: str = "default",
    ) -> JsonDict:
        """Get episode statistics from Brain."""
        try:
            stats = await self._brain_client(tenant_id).get_episode_stats(tenant_id=tenant_id)
            return as_json_dict(stats)
        except Exception as e:
            logger.error("Episode stats query failed: %s", e, exc_info=True)
            return {"total": 0, "oldest": None, "newest": None}

    async def get_recent_episodes(
        self,
        tenant_id: str = "default",
        user_id: str = "*",
        limit: int = 50,
    ) -> list[JsonDict]:
        """Get recent episodic events from Brain."""
        try:
            episodes = await self._brain_client(tenant_id).get_recent_episodes(
                tenant_id=tenant_id,
                user_id=user_id,
                limit=limit,
            )
            return [as_json_dict(ep) for ep in episodes]
        except Exception as e:
            logger.error("Recent episodes query failed: %s", e, exc_info=True)
            return []

    async def get_episodic_events(
        self,
        user_id: str | None = None,
        tenant_id: str | None = None,
        limit: int = 100,
    ) -> list[JsonDict]:
        """Get episodic events from Brain (forwarding to get_recent_episodes).

        This adapter is used by the Admin gRPC service for trace/event browsing.

        Args:
            user_id: Optional user/agent ID filter.
            tenant_id: Optional tenant filter.
            limit: Max results.

        Returns:
            List of episode dicts.
        """
        return await self.get_recent_episodes(
            tenant_id=tenant_id or "default",
            user_id=user_id or "*",
            limit=limit,
        )

    async def brain_search(
        self,
        query: str,
        tenant_id: str = "default",
        limit: int = 10,
    ) -> list[JsonDict]:
        """Semantic search across Brain knowledge."""
        try:
            results = await self._brain_client(tenant_id).search(
                query_text=query,
                tenant_id=tenant_id,
                limit=limit,
            )
            return [as_json_dict(r) for r in results]
        except Exception as e:
            logger.error("Brain search failed: %s", e, exc_info=True)
            return []

    async def get_traces(
        self,
        trace_id: str | None = None,
        tenant_id: str | None = None,
        service: str | None = None,
        hours: int = 24,
        limit: int = 100,
    ) -> list[JsonDict]:
        """Get traces from Brain."""
        try:
            tenant = tenant_id or self._default_tenant
            traces = await self._brain_client(tenant).get_traces(
                tenant_id=tenant,
                limit=limit,
            )
            return [as_json_dict(t) for t in traces]
        except Exception as e:
            logger.error("Traces query failed: %s", e, exc_info=True)
            return []

    async def close(self):
        """Close connections."""
        for client in self._brain_clients.values():
            await client.close()


def get_brain_client() -> BrainDataClient:
    """Factory: create BrainDataClient from resolved endpoints.

    Uses centralized endpoint resolution (settings → Redis → default).
    """

    from contextunity.view.core.endpoints import get_brain_endpoint

    return BrainDataClient(
        brain_endpoint=get_brain_endpoint(),
        key_prefix="contextunity.view:cache:",
    )
