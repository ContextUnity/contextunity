"""Visualizer node — formats SQL results into UI components."""

from __future__ import annotations

import json
import logging

from langchain_core.messages import HumanMessage, SystemMessage

from contextrouter.cortex.graphs.sql_analytics.helpers import (
    StepTimer,
    acc_tokens,
    extract_json,
    invoke_model,
    step,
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
            col_objs = [{"key": c, "label": c} for c in columns] if columns else []
            return {
                "components": [{"type": "table", "columns": col_objs, "rows": rows[:200]}],
                "_steps": [step("visualizer", status="skipped", reason="no_prompt")],
            }

        metadata = state.get("metadata") or {}

        # User question context
        user_q = "Results available."
        for m in reversed(state["messages"]):
            if isinstance(m, HumanMessage):
                user_q = m.content
                break

        # Compute summary stats for numeric columns so LLM can build KPIs
        summary = {}
        if rows and columns:
            for col in columns:
                nums = []
                for r in rows:
                    v = r.get(col) if isinstance(r, dict) else None
                    if v is not None:
                        try:
                            nums.append(float(v))
                        except (ValueError, TypeError):
                            pass
                if nums:
                    summary[col] = {
                        "count": len(nums),
                        "sum": round(sum(nums), 2),
                        "min": round(min(nums), 2),
                        "max": round(max(nums), 2),
                        "avg": round(sum(nums) / len(nums), 2),
                    }

        # For small results, send ALL rows; for large — sample + stats
        if len(rows) <= 50:
            data_rows = rows
            data_note = f"All {len(rows)} rows"
        else:
            data_rows = rows[:20]
            data_note = f"Sample: {len(data_rows)} of {len(rows)} rows"

        prompt_parts = [
            f"User Question: {user_q}",
            f"Columns: {json.dumps(columns, default=str)}",
            f"Total rows: {len(rows)}",
        ]
        if summary:
            prompt_parts.append(
                f"Column stats (for KPI cards): {json.dumps(summary, ensure_ascii=False)}"
            )
        prompt_parts.append(
            f"Data ({data_note}): {json.dumps(data_rows, ensure_ascii=False, default=str)[:4000]}"
        )
        prompt = "\n".join(prompt_parts)

        messages = [SystemMessage(content=visualizer_prompt), HumanMessage(content=prompt)]

        model_key = metadata.get("model_key") or default_model_key
        llm = model_registry.get_llm_with_fallback(key=model_key)

        timer = StepTimer()
        try:
            with timer:
                response, usage = await invoke_model(llm, messages)
            data = extract_json(response.content)
            comps = data.get("components", []) if data else []

            # Inject sql_result rows (LLM only saw a sample).
            # Note: if PII masking is active, these are masked rows;
            # deanonymize_results will replace them with originals.
            for comp in comps:
                if isinstance(comp, dict) and comp.get("type") == "table" and rows:
                    comp["rows"] = rows[:200]

            comp_types = [c.get("type") for c in comps if isinstance(c, dict)][:5]
            return {
                "components": comps,
                "messages": [response],
                "_token_usage": acc_tokens(state, usage),
                "_steps": [
                    step(
                        "visualizer",
                        timer=timer,
                        request={"question": user_q[:500], "row_count": len(rows)},
                        result={"components": comp_types, "count": len(comps)},
                        components=len(comps),
                    )
                ],
            }
        except Exception as e:
            logger.error("Visualizer failed: %s", e)
            col_objs = [{"key": c, "label": c} for c in columns] if columns else []
            return {
                "components": [{"type": "table", "columns": col_objs, "rows": rows[:200]}],
                "_steps": [
                    step(
                        "visualizer",
                        status="error",
                        timer=timer,
                        request={"question": user_q[:500]},
                    )
                ],
            }

    return visualizer_node


__all__ = ["make_visualizer_node"]
