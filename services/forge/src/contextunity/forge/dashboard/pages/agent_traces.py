"""Trace filtering and execution stats for agent detail pages."""

from __future__ import annotations

from contextunity.core.narrowing import as_int, as_json_dict, as_json_dict_list, as_str
from contextunity.core.types import JsonDict

from contextunity.forge.dashboard.context_types import AgentStats, ExecutionRow
from contextunity.forge.store.agents import AgentRecord

__all__ = [
    "build_agent_executions",
    "build_agent_stats",
    "filter_traces_for_agent",
    "filter_traces_for_hierarchy",
    "trace_agent_parts",
]

_GENERIC_AGENT_PARTS = frozenset(
    {"router", "dispatcher", "handler", "agent", "service", "contextunity.router"}
)


def trace_agent_parts(agent_id: object) -> set[str]:
    """Return non-generic colon segments from an agent id."""
    return {p for p in as_str(agent_id).split(":") if p not in _GENERIC_AGENT_PARTS}


def filter_traces_for_agent(agent_id: str, traces: list[JsonDict]) -> list[JsonDict]:
    """Return traces belonging to the registered agent (exact or fuzzy match)."""
    reg_parts = trace_agent_parts(agent_id)
    matched: list[JsonDict] = []
    for trace in traces:
        trace_agent = as_str(trace.get("agent_id"))
        if trace_agent == agent_id or reg_parts & trace_agent_parts(trace_agent):
            matched.append(trace)
    return matched


def filter_traces_for_hierarchy(trace_id: str, traces: list[JsonDict]) -> list[JsonDict]:
    """Return traces in the same session or matching trace id."""
    resolved = as_str(trace_id)
    if not resolved:
        return []
    return [
        trace
        for trace in traces
        if as_str(trace.get("session_id")) == resolved or as_str(trace.get("id")) == resolved
    ]


def build_agent_executions(agent_traces: list[JsonDict], *, limit: int = 20) -> list[ExecutionRow]:
    """Map trace rows to execution table rows for agent detail."""
    executions: list[ExecutionRow] = []
    for trace in agent_traces[:limit]:
        trace_id = as_str(trace.get("id"))
        tool_calls = as_json_dict_list(trace.get("tool_calls"))
        has_error = any(as_str(tc.get("status")) == "error" for tc in tool_calls)
        status = "failed" if has_error else "completed"
        short_id = trace_id[:12] + "…" if len(trace_id) > 12 else trace_id
        executions.append(
            {
                "id": short_id,
                "status": status,
                "created_at": trace.get("created_at"),
                "trace_id": trace_id,
            }
        )
    return executions


def build_agent_stats(agent: AgentRecord, agent_traces: list[JsonDict]) -> AgentStats:
    """Aggregate execution stats from trace rows."""
    total = len(agent_traces)
    total_tokens = 0
    timing_values: list[int] = []
    failed = agent.error_count or 0

    for trace in agent_traces:
        usage = as_json_dict(trace.get("token_usage"))
        total_tokens += as_int(usage.get("total_tokens"))
        timing_ms = trace.get("timing_ms")
        if isinstance(timing_ms, (int, float)) and not isinstance(timing_ms, bool):
            timing_values.append(int(timing_ms))

    avg_duration_ms = int(sum(timing_values) / len(timing_values)) if timing_values else 0
    completed = max(total - failed, 0)

    return {
        "total": total,
        "completed": completed,
        "failed": failed,
        "total_tokens": total_tokens,
        "avg_duration_ms": avg_duration_ms,
    }
