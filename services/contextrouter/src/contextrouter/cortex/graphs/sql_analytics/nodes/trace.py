"""Trace node — logs execution trace to Brain."""

from __future__ import annotations

import logging
import time

from contextrouter.cortex.graphs.sql_analytics.state import SqlAnalyticsState
from contextrouter.modules.tools import get_tool

logger = logging.getLogger(__name__)


def make_reflect_node():
    """Create the reflect (trace logging) node closure."""

    async def reflect_node(state: SqlAnalyticsState):
        """Log execution trace via log_execution_trace tool."""
        trace_tool = get_tool("log_execution_trace")
        if not trace_tool:
            logger.warning("log_execution_trace tool not found, skipping trace")
            return {}

        pipeline_start = state.get("_start_ts") or time.monotonic()
        timing_ms = int((time.monotonic() - pipeline_start) * 1000)
        metadata = state.get("metadata") or {}

        # _steps is accumulated by every node via operator.add reducer
        tool_calls = state.get("_steps") or []
        has_pii = bool(state.get("_original_rows"))

        try:
            await trace_tool.ainvoke(
                {
                    "tenant_id": metadata.get("tenant_id", "default"),
                    "agent_id": metadata.get("agent_id", "sql_analytics"),
                    "session_id": metadata.get("session_id", ""),
                    "user_id": metadata.get("user_id", "anonymous"),
                    "graph_name": metadata.get("graph_name", "sql_analytics"),
                    "tool_calls": tool_calls,
                    "token_usage": {
                        "input_tokens": (state.get("_token_usage") or {}).get("input_tokens", 0),
                        "output_tokens": (state.get("_token_usage") or {}).get("output_tokens", 0),
                    },
                    "timing_ms": timing_ms,
                    "metadata": {
                        "model_key": metadata.get("model_key", ""),
                        "sql": state.get("sql", "")[:500],
                        "format": state.get("format", ""),
                        "purpose": state.get("purpose", ""),
                        "error": state.get("error", ""),
                        "retry_count": state.get("retry_count", 0),
                        "pii_masking": has_pii,
                    },
                    "provenance": [
                        f"agent:{metadata.get('agent_id', 'sql_analytics')}",
                        "router:sql_analytics:execute",
                        *(["zero:pii_masking"] if has_pii else []),
                    ],
                }
            )
        except Exception as e:
            detail = e.details() if hasattr(e, "details") else str(e)
            code = e.code() if hasattr(e, "code") else ""
            logger.warning("Brain trace failed [%s]: %s", code or type(e).__name__, detail)

        return {}

    return reflect_node


__all__ = ["make_reflect_node"]
