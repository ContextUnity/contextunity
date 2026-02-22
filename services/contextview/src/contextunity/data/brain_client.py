"""BrainDataClient — Client for reading data from ContextBrain via gRPC."""

import logging
from typing import Any, Dict, List, Optional

logger = logging.getLogger(__name__)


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
        key_prefix: str = "contextview:cache:",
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
        from contextcore import SmartBrainClient

        from contextunity.core.brain_token import get_brain_service_token

        self.brain = SmartBrainClient(
            tenant_id=tenant_id,
            redis_url=redis_url,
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
                metadata = t.get("metadata", {})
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
                        "platform": metadata.get("platform", ""),
                        "iterations": metadata.get("iterations", 0),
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
            return stats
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
            return episodes
        except Exception as e:
            logger.error("Recent episodes query failed: %s", e, exc_info=True)
            return []

    async def brain_search(
        self,
        query: str,
        tenant_id: str = "default",
        limit: int = 10,
    ) -> List[Dict[str, Any]]:
        """Semantic search across Brain knowledge."""
        try:
            results = await self.brain.search(
                query=query,
                tenant_id=tenant_id,
                limit=limit,
            )
            return results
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
            return traces
        except Exception as e:
            logger.error("Traces query failed: %s", e, exc_info=True)
            return []

    async def close(self):
        """Close connections."""
        pass


def get_brain_client() -> BrainDataClient:
    """Factory: create BrainDataClient from Django settings.

    Reads CONTEXT_BRAIN_URL and REDIS_URL from Django settings.
    """
    from django.conf import settings

    brain_endpoint = settings.CONTEXT_BRAIN_URL
    brain_configs = getattr(settings, "BRAIN_CONFIGS", {})
    if brain_configs:
        brain_endpoint = list(brain_configs.values())[0]

    redis_url = getattr(settings, "REDIS_URL", "redis://localhost:6379/0")

    return BrainDataClient(
        brain_endpoint=brain_endpoint,
        redis_url=redis_url,
        key_prefix="contextview:cache:",
    )
