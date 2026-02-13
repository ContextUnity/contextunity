"""MultiBrainClient — Client for reading data from multiple Brain instances."""

import logging
from typing import Any, Dict, List, Optional

from .brain_client import BrainDataClient

logger = logging.getLogger(__name__)


class MultiBrainClient:
    """Client for working with multiple Brain instances.

    Supports:
    - Aggregating data from multiple Brain instances
    - Querying a specific Brain instance
    - Monitoring all Brain instances in parallel
    """

    def __init__(
        self,
        brain_configs: Dict[str, str],
        redis_url: str,
        cache_ttl: int = 60,
        key_prefix: str = "contextview:cache:",
    ):
        """Initialize MultiBrainClient.
        
        Args:
            brain_configs: Dict mapping brain name to endpoint
                Example: {"shared": "localhost:50051", "tenant_b": "localhost:50053"}
            redis_url: Redis connection URL (shared with Brain/Router)
            cache_ttl: Cache TTL in seconds
            key_prefix: Prefix for Redis keys
        """
        self.brain_clients = {
            name: BrainDataClient(
                brain_endpoint=endpoint,
                redis_url=redis_url,
                cache_ttl=cache_ttl,
                key_prefix=f"{key_prefix}{name}:",
            )
            for name, endpoint in brain_configs.items()
        }
        self.brain_configs = brain_configs

    async def get_episodic_events(
        self,
        brain_instance: Optional[str] = None,
        tenant_id: Optional[str] = None,
        user_id: Optional[str] = None,
        session_id: Optional[str] = None,
        trace_id: Optional[str] = None,
        hours: int = 24,
        limit: int = 100,
    ) -> List[Dict[str, Any]]:
        """Get episodic events from Brain(s).
        
        Args:
            brain_instance: Specific brain name (None = aggregate from all)
            tenant_id: Filter by tenant
            user_id: Filter by user
            session_id: Filter by session
            trace_id: Filter by trace
            hours: Time range in hours
            limit: Max results per brain (if aggregating)
        
        Returns:
            List of events with added "brain_instance" field
        """
        if brain_instance:
            # Query specific brain
            if brain_instance not in self.brain_clients:
                logger.warning(f"Brain instance '{brain_instance}' not found")
                return []
            
            client = self.brain_clients[brain_instance]
            events = await client.get_episodic_events(
                tenant_id=tenant_id,
                user_id=user_id,
                session_id=session_id,
                trace_id=trace_id,
                hours=hours,
                limit=limit,
            )
            # Add brain instance metadata
            for event in events:
                event["brain_instance"] = brain_instance
            return events
        else:
            # Aggregate from all brains
            all_events = []
            for name, client in self.brain_clients.items():
                try:
                    events = await client.get_episodic_events(
                        tenant_id=tenant_id,
                        user_id=user_id,
                        session_id=session_id,
                        trace_id=trace_id,
                        hours=hours,
                        limit=limit,
                    )
                    # Add brain instance metadata
                    for event in events:
                        event["brain_instance"] = name
                    all_events.extend(events)
                except Exception as e:
                    logger.error(f"Failed to get events from brain '{name}': {e}")
            
            # Sort by timestamp (newest first)
            all_events.sort(
                key=lambda x: x.get("timestamp", x.get("created_at", 0)),
                reverse=True,
            )
            return all_events[:limit]  # Limit total results

    async def get_agent_executions(
        self,
        brain_instance: Optional[str] = None,
        agent_id: Optional[str] = None,
        hours: int = 24,
        limit: int = 100,
    ) -> List[Dict[str, Any]]:
        """Get agent executions from Brain(s)."""
        if brain_instance:
            if brain_instance not in self.brain_clients:
                return []
            client = self.brain_clients[brain_instance]
            executions = await client.get_agent_executions(
                agent_id=agent_id,
                hours=hours,
                limit=limit,
            )
            for exec in executions:
                exec["brain_instance"] = brain_instance
            return executions
        else:
            all_executions = []
            for name, client in self.brain_clients.items():
                try:
                    executions = await client.get_agent_executions(
                        agent_id=agent_id,
                        hours=hours,
                        limit=limit,
                    )
                    for exec in executions:
                        exec["brain_instance"] = name
                    all_executions.extend(executions)
                except Exception as e:
                    logger.error(f"Failed to get executions from brain '{name}': {e}")
            
            all_executions.sort(
                key=lambda x: x.get("timestamp", x.get("created_at", 0)),
                reverse=True,
            )
            return all_executions[:limit]

    async def get_traces(
        self,
        brain_instance: Optional[str] = None,
        trace_id: Optional[str] = None,
        hours: int = 24,
        limit: int = 100,
    ) -> List[Dict[str, Any]]:
        """Get traces from Brain(s)."""
        if brain_instance:
            if brain_instance not in self.brain_clients:
                return []
            client = self.brain_clients[brain_instance]
            traces = await client.get_traces(
                trace_id=trace_id,
                hours=hours,
                limit=limit,
            )
            for trace in traces:
                trace["brain_instance"] = brain_instance
            return traces
        else:
            all_traces = []
            for name, client in self.brain_clients.items():
                try:
                    traces = await client.get_traces(
                        trace_id=trace_id,
                        hours=hours,
                        limit=limit,
                    )
                    for trace in traces:
                        trace["brain_instance"] = name
                    all_traces.extend(traces)
                except Exception as e:
                    logger.error(f"Failed to get traces from brain '{name}': {e}")
            
            all_traces.sort(
                key=lambda x: x.get("timestamp", x.get("created_at", 0)),
                reverse=True,
            )
            return all_traces[:limit]

    def list_brain_instances(self) -> List[str]:
        """List available brain instance names."""
        return list(self.brain_clients.keys())

    def get_brain_endpoint(self, brain_instance: str) -> Optional[str]:
        """Get endpoint for specific brain instance."""
        return self.brain_configs.get(brain_instance)
