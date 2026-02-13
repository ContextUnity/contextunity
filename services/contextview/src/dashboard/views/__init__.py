"""Dashboard views."""

from .index import index
from .agents import agent_detail, agents_list, agent_hierarchy
from .events import events_search, event_detail
from .charts import chart_data
from .memory import memory_stats, memory_events
from .traces import trace_detail, traces_search

__all__ = [
    "index",
    "agent_detail",
    "agents_list",
    "agent_hierarchy",
    "events_search",
    "event_detail",
    "chart_data",
    "memory_stats",
    "memory_events",
    "trace_detail",
    "traces_search",
]
