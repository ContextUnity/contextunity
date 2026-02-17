"""Visualizer node — formats SQL results into UI components."""

from __future__ import annotations

import json
import logging

from langchain_core.messages import HumanMessage, SystemMessage

from contextrouter.cortex.graphs.sql_analytics.helpers import (
    acc_tokens,
    extract_json,
    invoke_model,
)
from contextrouter.cortex.graphs.sql_analytics.state import SqlAnalyticsState
from contextrouter.modules.models import model_registry

logger = logging.getLogger(__name__)


def make_visualizer_node(
    *,
    visualizer_prompt: str | None,
    default_model_key: str | None,
):
    """Create the visualizer node closure.

    Args:
        visualizer_prompt: System prompt for visualization (None = raw table).
        default_model_key: Fallback model key.
    """

    async def visualizer_node(state: SqlAnalyticsState):
        sql_result = state.get("sql_result") or {}
        rows = sql_result.get("rows", []) if isinstance(sql_result, dict) else []
        columns = sql_result.get("columns", []) if isinstance(sql_result, dict) else []

        if not visualizer_prompt:
            # No prompt — return raw table
            col_objs = [{"key": c, "label": c} for c in columns] if columns else []
            return {"components": [{"type": "table", "columns": col_objs, "rows": rows[:200]}]}

        metadata = state.get("metadata") or {}

        # User question context
        user_q = "Results available."
        for m in reversed(state["messages"]):
            if isinstance(m, HumanMessage):
                user_q = m.content
                break

        # Send LLM a SAMPLE (up to 20 rows) for structure decisions
        sample_rows = rows[:20]
        prompt = (
            f"User Question: {user_q}\n"
            f"Columns: {json.dumps(columns, default=str)}\n"
            f"Total rows: {len(rows)}\n"
            f"Data (sample, {len(sample_rows)} of {len(rows)} rows): "
            f"{json.dumps(sample_rows, ensure_ascii=False, default=str)[:4000]}"
        )

        messages = [SystemMessage(content=visualizer_prompt), HumanMessage(content=prompt)]

        model_key = metadata.get("model_key") or default_model_key
        llm = model_registry.get_llm_with_fallback(key=model_key)

        try:
            response, usage = await invoke_model(llm, messages)
            data = extract_json(response.content)
            comps = data.get("components", []) if data else []

            # Inject real rows into table components (LLM only saw sample)
            for comp in comps:
                if isinstance(comp, dict) and comp.get("type") == "table" and rows:
                    comp["rows"] = rows[:200]

            return {
                "components": comps,
                "messages": [response],
                "_token_usage": acc_tokens(state, usage),
            }
        except Exception as e:
            logger.error("Visualizer failed: %s", e)
            # Fallback: build table programmatically
            col_objs = [{"key": c, "label": c} for c in columns] if columns else []
            return {"components": [{"type": "table", "columns": col_objs, "rows": rows[:200]}]}

    return visualizer_node


__all__ = ["make_visualizer_node"]
