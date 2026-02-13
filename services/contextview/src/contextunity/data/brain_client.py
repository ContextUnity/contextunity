"""BrainDataClient — Client for reading data from ContextBrain via gRPC."""

import json
import logging
from typing import Any, Dict, List, Optional

import redis.asyncio as redis
from contextcore import BrainClient, ContextUnit

logger = logging.getLogger(__name__)


class BrainDataClient:
    """Client for reading data from Brain via gRPC with Redis caching."""

    def __init__(
        self,
        brain_endpoint: str,
        redis_url: str,
        cache_ttl: int = 60,
        key_prefix: str = "contextview:cache:",
    ):
        """Initialize BrainDataClient.

        Args:
            brain_endpoint: Brain gRPC endpoint (e.g., "brain.contextunity.ts.net:50051")
            redis_url: Redis connection URL (shared with Brain/Router, e.g., "redis://localhost:6379/0")
            cache_ttl: Cache TTL in seconds (default: 60)
            key_prefix: Prefix for Redis keys to avoid conflicts with Brain/Router keys
        """
        self.brain = BrainClient(host=brain_endpoint, mode="grpc")
        self.redis_url = redis_url
        self.cache_ttl = cache_ttl
        self.key_prefix = key_prefix
        self._redis: Optional[redis.Redis] = None

    async def _get_redis(self) -> redis.Redis:
        """Lazy Redis connection (shared with Brain/Router)."""
        if self._redis is None:
            self._redis = redis.from_url(self.redis_url, decode_responses=True)
        return self._redis

    async def get_episodic_events(
        self,
        tenant_id: Optional[str] = None,
        user_id: Optional[str] = None,
        session_id: Optional[str] = None,
        trace_id: Optional[str] = None,
        hours: int = 24,
        limit: int = 100,
    ) -> List[Dict[str, Any]]:
        """Get episodic events from Brain.

        Args:
            tenant_id: Tenant ID filter
            user_id: User ID filter (can be agent_id)
            session_id: Session ID filter
            trace_id: Trace ID filter
            hours: Hours to look back
            limit: Maximum number of events

        Returns:
            List of episodic events
        """
        cache_key = f"{self.key_prefix}brain:episodes:{tenant_id}:{user_id}:{session_id}:{trace_id}:{hours}:{limit}"

        # Check cache first
        try:
            r = await self._get_redis()
            cached = await r.get(cache_key)
            if cached:
                logger.debug(f"Cache hit for {cache_key}")
                return json.loads(cached)
        except Exception as e:
            logger.warning(f"Redis cache read failed: {e}")

        # Query Brain via QueryMemory
        try:
            unit = ContextUnit(
                payload={
                    "tenant_id": tenant_id or "default",
                    "user_id": user_id,
                    "session_id": session_id,
                    "trace_id": trace_id,
                    "hours": hours,
                    "limit": limit,
                    "source_types": ["episodic"],  # Filter for episodic memory
                },
                provenance=["contextview:episodic_query"],
            )

            events = []
            async for response in self.brain.query_memory(unit):
                events.append(
                    {
                        "episode_id": str(response.unit_id)
                        if response.unit_id
                        else None,
                        "content": response.payload.get("content", ""),
                        "metadata": response.payload.get("metadata", {}),
                        "created_at": response.payload.get("created_at"),
                        "user_id": response.payload.get("user_id"),
                        "session_id": response.payload.get("session_id"),
                        "trace_id": str(response.trace_id)
                        if response.trace_id
                        else None,
                        "tenant_id": response.payload.get("tenant_id"),
                    }
                )

                if len(events) >= limit:
                    break

            # Cache results
            try:
                r = await self._get_redis()
                await r.setex(cache_key, self.cache_ttl, json.dumps(events))
            except Exception as e:
                logger.warning(f"Redis cache write failed: {e}")

            return events

        except Exception as e:
            logger.error(f"Brain query failed: {e}", exc_info=True)
            return []

    async def get_agent_executions(
        self,
        agent_id: Optional[str] = None,
        tenant_id: Optional[str] = None,
        hours: int = 24,
        limit: int = 100,
    ) -> List[Dict[str, Any]]:
        """Get agent executions from Brain episodic memory.

        Args:
            agent_id: Agent ID filter
            tenant_id: Tenant ID filter
            hours: Hours to look back
            limit: Maximum number of executions

        Returns:
            List of agent executions
        """
        # Filter by metadata.agent_id or user_id
        events = await self.get_episodic_events(
            tenant_id=tenant_id,
            user_id=agent_id,  # agent_id may also be user_id
            hours=hours,
            limit=limit * 2,  # Get more to filter
        )

        # Keep only execution-related events
        executions = []
        for e in events:
            metadata = e.get("metadata", {})
            event_type = metadata.get("event_type")
            if event_type == "agent_execution" or metadata.get("agent_id"):
                executions.append(
                    {
                        "execution_id": metadata.get("execution_id")
                        or e.get("episode_id"),
                        "agent_id": metadata.get("agent_id") or e.get("user_id"),
                        "tenant_id": e.get("tenant_id"),
                        "session_id": e.get("session_id"),
                        "trace_id": e.get("trace_id"),
                        "status": metadata.get("status", "unknown"),
                        "task": metadata.get("task", {}),
                        "result": metadata.get("result"),
                        "error": metadata.get("error"),
                        "duration_ms": metadata.get("duration_ms"),
                        "tokens_used": metadata.get("tokens_used"),
                        "cost_usd": metadata.get("cost_usd"),
                        "started_at": e.get("created_at"),
                        "completed_at": metadata.get("completed_at"),
                    }
                )

                if len(executions) >= limit:
                    break

        return executions

    async def get_traces(
        self,
        trace_id: Optional[str] = None,
        tenant_id: Optional[str] = None,
        service: Optional[str] = None,
        hours: int = 24,
        limit: int = 100,
    ) -> List[Dict[str, Any]]:
        """Get traces from Brain.

        Args:
            trace_id: Specific trace ID
            tenant_id: Tenant ID filter
            service: Service name filter
            hours: Hours to look back
            limit: Maximum number of traces

        Returns:
            List of traces
        """
        # Traces may be stored in episodic memory with metadata.trace_type = "trace"
        events = await self.get_episodic_events(
            tenant_id=tenant_id,
            trace_id=trace_id,
            hours=hours,
            limit=limit * 2,
        )

        traces = []
        for e in events:
            metadata = e.get("metadata", {})
            if metadata.get("trace_type") == "trace" or e.get("trace_id"):
                if service and metadata.get("service") != service:
                    continue

                traces.append(
                    {
                        "trace_id": e.get("trace_id") or e.get("episode_id"),
                        "parent_trace_id": metadata.get("parent_trace_id"),
                        "tenant_id": e.get("tenant_id"),
                        "session_id": e.get("session_id"),
                        "service": metadata.get("service", "unknown"),
                        "operation": metadata.get("operation", ""),
                        "status": metadata.get("status", "unknown"),
                        "provenance": metadata.get("provenance", []),
                        "duration_ms": metadata.get("duration_ms"),
                        "tokens_used": metadata.get("tokens_used"),
                        "cost_usd": metadata.get("cost_usd"),
                        "started_at": e.get("created_at"),
                        "completed_at": metadata.get("completed_at"),
                    }
                )

                if len(traces) >= limit:
                    break

        return traces

    async def close(self):
        """Close connections."""
        if self._redis:
            await self._redis.close()
            self._redis = None
