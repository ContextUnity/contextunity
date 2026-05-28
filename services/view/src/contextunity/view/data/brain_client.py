"""BrainDataClient — Client for reading data from contextunity.brain via gRPC."""

from typing import Any, Dict, List, Optional

from contextunity.core import get_contextunit_logger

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
        tenant_id: Optional[str] = None,
    ):
        """Initialize BrainDataClient.

        Args:
            brain_endpoint: Brain gRPC endpoint (legacy fallback)
            redis_url: Redis connection URL
            cache_ttl: Cache TTL in seconds
            key_prefix: Prefix for cache keys
            tenant_id: Tenant to discover (if None, discovers shared/any)
        """
        from contextunity.core import BrainClient

        from contextunity.view.core.brain_token import get_brain_service_token

        self.brain = BrainClient(
            tenant_id=tenant_id,
            host=brain_endpoint if brain_endpoint else None,
            token=get_brain_service_token(),
        )

    async def get_agent_executions(
        self,
        agent_id: Optional[str] = None,
        tenant_id: Optional[str] = None,
        hours: int = 24,
        limit: int = 100,
    ) -> List[Dict[str, Any]]:
        """Get agent executions from Brain traces.

        Reads from Brain's trace table (populated by reflect_dispatcher).
        """
        try:
            traces = await self.brain.get_traces(
                tenant_id=tenant_id or "default",
                agent_id=agent_id,
                limit=limit,
            )

            executions = []
            for t in traces:
                tool_calls = t.get("tool_calls", [])
                token_usage = t.get("token_usage", {})

                total_tokens = token_usage.get("input_tokens", 0) + token_usage.get(
                    "output_tokens", 0
                )

                executions.append(
                    {
                        "execution_id": t.get("id", ""),
                        "agent_id": t.get("agent_id", ""),
                        "tenant_id": tenant_id or "default",
                        "session_id": t.get("session_id", ""),
                        "trace_id": t.get("id", ""),
                        "status": "completed",
                        "task": {},
                        "result": None,
                        "error": None,
                        "duration_ms": t.get("timing_ms", 0),
                        "tokens_used": total_tokens,
                        "cost_usd": 0,
                        "started_at": t.get("created_at"),
                        "completed_at": t.get("created_at"),
                        "tool_calls": tool_calls,
                        "graph_name": t.get("graph_name", ""),
                        "platform": t.get("platform", ""),
                        "iterations": t.get("iterations", 0),
                    }
                )

            return executions

        except Exception as e:
            logger.error("Agent executions query failed: %s", e, exc_info=True)
            return []

    async def get_episode_stats(
        self,
        tenant_id: str = "default",
    ) -> Dict[str, Any]:
        """Get episode statistics from Brain."""
        try:
            stats = await self.brain.get_episode_stats(tenant_id=tenant_id)
            return dict(stats)
        except Exception as e:
            logger.error("Episode stats query failed: %s", e, exc_info=True)
            return {"total": 0, "oldest": None, "newest": None}

    async def get_recent_episodes(
        self,
        tenant_id: str = "default",
        user_id: str = "*",
        limit: int = 50,
    ) -> List[Dict[str, Any]]:
        """Get recent episodic events from Brain."""
        try:
            episodes = await self.brain.get_recent_episodes(
                tenant_id=tenant_id,
                user_id=user_id,
                limit=limit,
            )
            return [dict(ep) for ep in episodes]
        except Exception as e:
            logger.error("Recent episodes query failed: %s", e, exc_info=True)
            return []

    async def get_episodic_events(
        self,
        user_id: Optional[str] = None,
        tenant_id: Optional[str] = None,
        limit: int = 100,
    ) -> List[Dict[str, Any]]:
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
    ) -> List[Dict[str, Any]]:
        """Semantic search across Brain knowledge."""
        try:
            results = await self.brain.search(
                query_text=query,
                tenant_id=tenant_id,
                limit=limit,
            )
            return [dict(r) for r in results]
        except Exception as e:
            logger.error("Brain search failed: %s", e, exc_info=True)
            return []

    async def get_traces(
        self,
        trace_id: Optional[str] = None,
        tenant_id: Optional[str] = None,
        service: Optional[str] = None,
        hours: int = 24,
        limit: int = 100,
    ) -> List[Dict[str, Any]]:
        """Get traces from Brain."""
        try:
            traces = await self.brain.get_traces(
                tenant_id=tenant_id or "default",
                limit=limit,
            )
            return [dict(t) for t in traces]
        except Exception as e:
            logger.error("Traces query failed: %s", e, exc_info=True)
            return []

    async def close(self):
        """Close connections."""
        pass


def get_brain_client() -> BrainDataClient:
    """Factory: create BrainDataClient from resolved endpoints.

    Uses centralized endpoint resolution (settings → Redis → default).
    """

    from contextunity.view.core.endpoints import get_brain_endpoint

    return BrainDataClient(
        brain_endpoint=get_brain_endpoint(),
        key_prefix="contextunity.view:cache:",
    )
