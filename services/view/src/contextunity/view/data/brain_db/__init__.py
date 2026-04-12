"""Direct Brain DB reader — reads from Brain's ``brain`` schema.

contextunity.view and Brain share the same PostgreSQL database.
Django uses ``public`` schema, Brain uses ``brain`` schema.
This module reads Brain data via Django's DB connection with raw SQL.

This is the most reliable way to show Brain data in the dashboard
because it bypasses gRPC and works even when Brain gRPC is not
serving the expected tenant.
"""

from .agents import discover_agents_from_traces, sync_agents_from_traces
from .analytics import get_analytics_summary
from .episodes import get_episode_by_id, get_episode_stats, get_episodic_events
from .knowledge import get_knowledge_node_by_id, get_knowledge_nodes, get_knowledge_stats
from .traces import (
    estimate_trace_cost,
    get_filter_options,
    get_langfuse_url,
    get_related_episodes,
    get_session_traces,
    get_trace_by_id,
    get_trace_stats,
    get_traces,
)

__all__ = [
    "discover_agents_from_traces",
    "sync_agents_from_traces",
    "get_analytics_summary",
    "get_episode_by_id",
    "get_episode_stats",
    "get_episodic_events",
    "get_knowledge_node_by_id",
    "get_knowledge_nodes",
    "get_knowledge_stats",
    "estimate_trace_cost",
    "get_filter_options",
    "get_langfuse_url",
    "get_related_episodes",
    "get_session_traces",
    "get_trace_by_id",
    "get_trace_stats",
    "get_traces",
]
