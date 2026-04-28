"""Visualizer node — formats SQL results into UI components.

Supports two execution modes:

1. **Parallel mode** (fast, ~10-15s) — when project provides ``visualizer_sub_prompts``
   dict with focused prompts for report / table / chart.  Each sub-call runs
   concurrently via ``asyncio.gather``, results are merged.

2. **Single mode** (slower, ~30-50s) — falls back to one LLM call with
   ``visualizer_prompt`` when sub-prompts are not provided.

The prompts themselves are business logic — they come from the project
registration config, never hardcoded here.
"""

from __future__ import annotations

import asyncio
import json
from typing import Any, Literal

from contextunity.core import get_contextunit_logger
from langchain_core.messages import AIMessage, HumanMessage, SystemMessage
from langchain_core.runnables.config import RunnableConfig
from langchain_core.tools import BaseTool
from pydantic import BaseModel, Field

from contextunity.router.cortex.compiler.platform_tools.sql.helpers import (
    acc_tokens,
    extract_json,
    invoke_model,
)
from contextunity.router.cortex.compiler.platform_tools.sql.sql_schemas import (
    SqlAnalyticsStateUpdate,
)
from contextunity.router.cortex.compiler.platform_tools.sql.sql_state import (
    SqlAnalyticsState,
)
from contextunity.router.cortex.config_resolution import get_node_attr, get_node_config
from contextunity.router.cortex.utils.pii import (
    PiiSession,
    pii_deanonymize,
)
from contextunity.router.modules.models import model_registry


class SqlVisualizerConfig(BaseModel, frozen=True):
    """Platform tool config for registry validation."""

    model_config = {"extra": "forbid"}

    default_format: Literal["table", "chart", "markdown"] = "table"
    max_chart_points: int = Field(default=100, ge=1, le=10000)


logger = get_contextunit_logger(__name__)


# ── Heuristics ──────────────────────────────────────────────────────


def _needs_chart(rows: list, columns: list) -> bool:
    """Charts are useful when there are numeric columns and >1 row."""
    if len(rows) < 2:
        return False
    numeric_count = 0
    for col in columns:
        for r in rows[:5]:
            v = r.get(col) if isinstance(r, dict) else None
            if v is not None:
                try:
                    float(v)
                    numeric_count += 1
                    break
                except (ValueError, TypeError):
                    pass
    return numeric_count >= 1


def _needs_table(rows: list) -> bool:
    """Tables are useful if there's data."""
    return len(rows) > 0


# ── Node factory ────────────────────────────────────────────────────


def make_visualizer_node(
    *,
    visualizer_prompt: str | None,
    visualizer_sub_prompts: dict[str, str] | None = None,
    default_model_key: str | None,
    fallback_keys: list[str] | None = None,
    shield_key_name: str | None = None,
    pii_masking: bool = False,
    anonymize_tool: BaseTool | None = None,
    deanonymize_tool: BaseTool | None = None,
):
    """Create the visualizer node closure.

    Args:
        visualizer_prompt: Single system prompt (fallback / single mode).
        visualizer_sub_prompts: Optional dict ``{"report": ..., "table": ...,
            "chart": ...}`` for parallel execution.
        default_model_key: Fallback model key.
        pii_masking: Whether to anonymize data before sending to LLM.
        anonymize_tool: Tool for PII anonymization.
        deanonymize_tool: Tool for PII deanonymization.
    """
    # Decide mode at build time
    use_parallel = bool(
        visualizer_sub_prompts
        and isinstance(visualizer_sub_prompts, dict)
        and "report" in visualizer_sub_prompts
    )

    async def visualizer_node(
        state: SqlAnalyticsState, config: RunnableConfig
    ) -> SqlAnalyticsStateUpdate:
        sql_result = state.get("sql_result") or {}

        # Compiled graphs (CustomGraphState) store tool results in
        # intermediate_results or final_output, not a dedicated sql_result key.
        # Fall back to these when sql_result is empty.
        if not sql_result:
            intermediate = state.get("intermediate_results") or {}
            # Try tool_execution node first (standard NSZU topology)
            for key in ("tool_execution", "execute_sql"):
                candidate = intermediate.get(key)
                if isinstance(candidate, dict) and candidate.get("rows"):
                    sql_result = candidate
                    break
        if not sql_result:
            # Last resort: final_output may contain the latest tool result
            fo = state.get("final_output") or {}
            if isinstance(fo, dict) and fo.get("rows"):
                sql_result = fo

        rows = sql_result.get("rows", []) if isinstance(sql_result, dict) else []
        columns = sql_result.get("columns", []) if isinstance(sql_result, dict) else []

        if not visualizer_prompt and not use_parallel:
            col_objs = [{"key": c, "label": c} for c in columns] if columns else []
            fallback = [{"type": "table", "columns": col_objs, "rows": rows[:200]}]
            return {
                "components": fallback,
                "final_output": {"components": fallback},
            }

        metadata = state.get("metadata") or {}

        # User question context
        user_q = "Results available."
        for m in reversed(state["messages"]):
            if isinstance(m, HumanMessage):
                user_q = m.content
                break

        # Build shared data context
        summary = _compute_summary(rows, columns)
        if len(rows) <= 50:
            data_rows = rows
            data_note = f"All {len(rows)} rows"
        else:
            data_rows = rows[:20]
            data_note = f"Sample: {len(data_rows)} of {len(rows)} rows"

        data_context = _build_data_context(user_q, columns, rows, data_rows, data_note, summary)

        session_id = metadata.get("session_id", "")

        async with PiiSession(
            sub_steps=[],  # unused — callbacks handle tracing
            session_id=session_id,
            anonymize_tool=anonymize_tool if pii_masking else None,
            deanonymize_tool=deanonymize_tool if pii_masking else None,
            config=config,
        ) as pii:
            data_context = await pii.hide(data_context)

            llm = model_registry.get_llm_with_fallback(
                default_model_key, fallback_keys=fallback_keys, shield_key_name=shield_key_name
            )

            try:
                project_config = metadata.get("project_config", {})

                # Extract planner intent from pipeline state.
                # SqlAnalyticsState stores it directly in state["format"].
                # Compiled graphs (CustomGraphState) store it in intermediate_results.
                planner_intent = state.get("format", "") or ""
                if not planner_intent:
                    intermediate = state.get("intermediate_results") or {}
                    planner_out = intermediate.get("planner")
                    if isinstance(planner_out, dict):
                        planner_intent = planner_out.get("format", "")
                if not planner_intent:
                    fo = state.get("final_output") or {}
                    if isinstance(fo, dict):
                        planner_intent = fo.get("format", "")

                if use_parallel:
                    comps, usage = await _parallel_path(
                        llm,
                        visualizer_sub_prompts,
                        data_context,
                        rows,
                        columns,
                        config=config,
                        project_config=project_config,
                        planner_intent=planner_intent,
                    )
                else:
                    comps, usage = await _single_path(
                        llm,
                        visualizer_prompt,
                        data_context,
                        rows,
                        config=config,
                        prompt_version=get_node_attr(
                            project_config, "visualizer", "prompt_version"
                        ),
                    )

                comps = await pii.reveal(comps)

                result_payload = {"components": comps}
                return {
                    "components": comps,
                    # Also write to final_output for CustomGraphState compatibility
                    "final_output": result_payload,
                    "messages": [
                        AIMessage(
                            content=json.dumps(result_payload, ensure_ascii=False, default=str)[
                                :2000
                            ]
                        )
                    ],
                    "_token_usage": acc_tokens(state, usage),
                }
            except Exception as e:
                logger.error("Visualizer failed: %s", e)
                col_objs = [{"key": c, "label": c} for c in columns] if columns else []
                fallback = [{"type": "table", "columns": col_objs, "rows": rows[:200]}]
                return {
                    "components": fallback,
                    "final_output": {"components": fallback},
                }

    return visualizer_node


# ── Execution paths ─────────────────────────────────────────────────


async def _single_path(
    llm: Any,
    prompt: str,
    data_context: str,
    rows: list,
    config: RunnableConfig,
    prompt_version: str | None = None,
) -> tuple[list[dict], dict]:
    """Single LLM call path."""
    messages = [SystemMessage(content=prompt), HumanMessage(content=data_context)]
    response, usage = await invoke_model(
        llm, messages, config=config, prompt_version=prompt_version
    )

    data = extract_json(response.content)
    comps = data.get("components", []) if data else []

    # Inject full rows into table components (LLM only saw a sample)
    for comp in comps:
        if isinstance(comp, dict) and comp.get("type") == "table" and rows:
            comp["rows"] = rows[:200]

    return comps, usage


async def _parallel_path(
    llm: Any,
    sub_prompts: dict[str, str],
    data_context: str,
    rows: list,
    columns: list,
    config: RunnableConfig,
    project_config: dict[str, Any],
    planner_intent: str = "",
) -> tuple[list[dict], dict]:
    """Parallel LLM calls path — runs report/table/chart concurrently.

    Uses planner intent (format field) to select which sub-calls to run:
      - "table"  → report + table
      - "chart"  → report + chart
      - "report" → report + table + chart (full analysis)
      - "answer" → report only
      - ""       → fallback to data heuristics
    """
    visualizer_node = get_node_config(project_config, "visualizer")
    variants_versions = visualizer_node.get("prompt_variants_versions", {})

    # Always include report
    tasks: dict[str, tuple[str, str | None]] = {
        "report": (sub_prompts["report"], variants_versions.get("report"))
    }

    # Determine table/chart inclusion based on planner intent
    intent = planner_intent.strip().lower()
    if intent == "table":
        want_table, want_chart = True, False
    elif intent == "chart":
        want_table, want_chart = False, True
    elif intent == "answer":
        want_table, want_chart = False, False
    elif intent == "report":
        want_table, want_chart = True, True
    else:
        # No intent — fall back to data heuristics
        want_table, want_chart = True, True

    if want_table and _needs_table(rows) and "table" in sub_prompts:
        tasks["table"] = (
            sub_prompts["table"],
            variants_versions.get("table"),
        )
    if want_chart and _needs_chart(rows, columns) and "chart" in sub_prompts:
        tasks["chart"] = (
            sub_prompts["chart"],
            variants_versions.get("chart"),
        )

    logger.info(
        "Visualizer parallel dispatch: intent=%s → tasks=%s",
        intent or "(heuristic)",
        list(tasks.keys()),
    )

    results = await _run_parallel_calls(llm, tasks, data_context, config)

    # Merge components in order and accumulate usage
    all_components, total_usage = _merge_results(results, rows)
    return all_components, total_usage


# ── Internal helpers ────────────────────────────────────────────────


def _compute_summary(rows: list, columns: list) -> dict:
    """Compute summary stats for numeric columns."""
    summary: dict[str, Any] = {}
    if not rows or not columns:
        return summary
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
    return summary


def _build_data_context(
    user_q: str,
    columns: list,
    rows: list,
    data_rows: list,
    data_note: str,
    summary: dict,
) -> str:
    """Build the shared data context string for LLM prompts."""
    parts = [
        f"User Question: {user_q}",
        f"Columns: {json.dumps(columns, default=str)}",
        f"Total rows: {len(rows)}",
    ]
    if summary:
        parts.append(f"Column stats (for KPI cards): {json.dumps(summary, ensure_ascii=False)}")
    parts.append(
        f"Data ({data_note}): {json.dumps(data_rows, ensure_ascii=False, default=str)[:4000]}"
    )
    return "\n".join(parts)


async def _run_parallel_calls(
    llm: Any,
    tasks: dict[str, tuple[str, str | None]],
    data_context: str,
    config: RunnableConfig,
) -> dict[str, tuple[list[dict], dict]]:
    """Run sub-calls in parallel and return {name: (components, usage)}."""

    async def _one_call(
        name: str, system_prompt: str, prompt_version: str | None
    ) -> tuple[str, list[dict], dict]:
        messages = [SystemMessage(content=system_prompt), HumanMessage(content=data_context)]
        response, usage = await invoke_model(
            llm, messages, config=config, prompt_version=prompt_version
        )
        data = extract_json(response.content)
        comps = data.get("components", []) if data else []
        return name, comps, usage

    coros = [_one_call(name, prompt, pv) for name, (prompt, pv) in tasks.items()]
    results_list = await asyncio.gather(*coros, return_exceptions=True)

    results: dict[str, tuple[list[dict], dict]] = {}
    for item in results_list:
        if isinstance(item, Exception):
            logger.warning("Visualizer sub-call failed: %s", item)
            continue
        name, comps, usage = item
        results[name] = (comps, usage)

    return results


def _merge_results(
    results: dict[str, tuple[list[dict], dict]],
    rows: list,
) -> tuple[list[dict], dict]:
    """Merge parallel results into ordered component list + total usage."""
    all_components: list[dict] = []
    total_usage: dict[str, Any] = {"input_tokens": 0, "output_tokens": 0, "total_cost": 0.0}

    # Collect from each sub-call in order: report → chart → table
    for call_name in ("report", "chart", "table"):
        if call_name not in results:
            continue
        comps, usage = results[call_name]
        _acc_usage(total_usage, usage)

        for comp in comps:
            if not isinstance(comp, dict):
                continue
            # Inject full rows into table (LLM only generated sample rows)
            if call_name == "table" and comp.get("type") == "table" and rows:
                comp["rows"] = rows[:200]
            all_components.append(comp)

    # Reorder by component type — no locale-specific content matching.
    # Components should use 'type' field for semantic ordering.
    # Standard type ordering: text → kpi_cards → table → charts → conclusion → other
    _CHART_TYPES = {"bar_chart", "line_chart", "pie_chart"}

    header = [c for c in all_components if c.get("type") == "text"]
    kpis = [c for c in all_components if c.get("type") == "kpi_cards"]
    charts = [c for c in all_components if c.get("type") in _CHART_TYPES]
    tables = [c for c in all_components if c.get("type") == "table"]
    conclusions = [c for c in all_components if c.get("type") == "conclusion"]
    categorised = set(id(c) for lst in (header, kpis, charts, tables, conclusions) for c in lst)
    other = [c for c in all_components if id(c) not in categorised]

    ordered = header + kpis + tables + charts + conclusions + other
    return ordered, total_usage


async def _deanonymize_components(
    components: list[dict],
    deanonymize_tool: BaseTool | None,
    session_id: str,
) -> list[dict]:
    """Single-pass PII deanonymize on merged components."""
    if not deanonymize_tool or not session_id:
        return components
    try:
        raw = json.dumps(components, ensure_ascii=False, default=str)
        restored = await pii_deanonymize(raw, tool=deanonymize_tool, session_id=session_id)
        parsed = json.loads(restored)
        if isinstance(parsed, list):
            return parsed
        logger.warning("deanonymize_components: expected list, got %s", type(parsed))
    except Exception as e:
        logger.warning("deanonymize_components failed, using originals: %s", e)
    return components


def _acc_usage(total: dict, usage: dict) -> None:
    """Accumulate usage dict in-place."""
    total["input_tokens"] += usage.get("input_tokens", 0)
    total["output_tokens"] += usage.get("output_tokens", 0)
    total["total_cost"] += usage.get("total_cost", 0.0)


__all__ = ["make_visualizer_node"]
