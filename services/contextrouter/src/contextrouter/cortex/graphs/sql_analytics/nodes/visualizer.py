"""Visualizer node — formats SQL results into UI components.

Splits generation into up to 3 parallel, specialised LLM calls:
  1. report  — title, KPI cards, conclusion text
  2. table   — table with columns, formats, links
  3. chart   — ECharts bar/line/pie chart

Each sub-call receives the same data context but a focused system prompt.
Results are merged into a single ordered component list.
Token usage is accumulated across all sub-calls.
"""

from __future__ import annotations

import asyncio
import json
import logging
from typing import Any

from langchain_core.messages import AIMessage, HumanMessage, SystemMessage
from langchain_core.tools import BaseTool

from contextrouter.cortex.graphs.sql_analytics.helpers import (
    StepTimer,
    acc_tokens,
    extract_json,
    invoke_model,
    step,
)
from contextrouter.cortex.graphs.sql_analytics.pii import pii_anonymize, pii_deanonymize
from contextrouter.cortex.graphs.sql_analytics.state import SqlAnalyticsState
from contextrouter.modules.models import model_registry

logger = logging.getLogger(__name__)

# ── Sub-prompts ────────────────────────────────────────────────────

_REPORT_PROMPT = """Ти генеруєш ТІЛЬКИ текстовий звіт та KPI-картки. НЕ генеруй таблиці чи графіки.

## Компоненти які ти повертаєш:
1. **text** — заголовок (1 рядок): {{"type": "text", "content": "## Назва"}}
2. **kpi_cards** — KPI картки з РЕАЛЬНИХ даних: {{"type": "kpi_cards", "cards": [{{"label": "...", "value": 123}}]}}
3. **text** — висновок: 2-3 речення аналізу (тренди, аномалії, порівняння). Починай з "**Висновок:**".

## Правила:
- ВСІ значення з РЕАЛЬНИХ даних, нічого не вигадуй.
- Лейбли KPI ЗАВЖДИ українською.
- Формат чисел: використовуй "{{"format": "number"}}" / "currency" / "percent" для кожної картки.
- Кольори: #6366f1 (primary), #ef4444 (red), #22c55e (green), #eab308 (yellow).

Відповідай JSON: {{"components": [...]}}"""

_TABLE_PROMPT = """Ти генеруєш ТІЛЬКИ таблицю. НЕ генеруй текст, KPI чи графіки.

## Формат:
{{"type": "table", "columns": [
  {{"key": "col_name", "label": "Назва Українською", "format": "number|currency|percent"}},
  ...
], "rows": [...КОПІЮЙ РЯДКИ З Data...]}}

## Правила:
- table.rows = рядки з Data (до 100). Не повертай порожні rows!
- Колонки label ЗАВЖДИ українською.
- КОЖНА числова колонка: format "number", "currency" або "percent".
- НЕ показуй службові колонки (rn, doctor_id, department_id) — але включай їх в rows для посилань.
- Колонки підтримують `link_template`: {{"key": "doctor_name", "label": "Лікар", "link_template": "/doctor/{{{{doctor_id}}}}/"}}

Відповідай JSON: {{"components": [...]}}"""

_CHART_PROMPT = """Ти генеруєш ТІЛЬКИ графіки (ECharts). НЕ генеруй текст, таблиці чи KPI.

## Типи:
1. **bar_chart** — {{"type": "bar_chart", "title": "...", "echarts_option": {{...}}}}
2. **line_chart** — {{"type": "line_chart", "title": "...", "echarts_option": {{...}}}}
3. **pie_chart** — {{"type": "pie_chart", "title": "...", "echarts_option": {{...}}}}

## КРИТИЧНО для кольорів (ТЕМНА ТЕМА!):
- ОБОВ'ЯЗКОВО додай "color" масив на верхньому рівні echarts_option:
  "color": ["#6366f1", "#22c55e", "#eab308", "#ef4444", "#06b6d4", "#f97316", "#8b5cf6", "#ec4899"]
- Для pie_chart: кожен елемент data ПОВИНЕН мати itemStyle: {{"color": "#..."}} з ЯСКРАВИМ кольором.
- НІКОЛИ не використовуй темні кольори (#000, #111, #1e293b тощо) — вони невидимі на темному фоні!

## Правила:
- ОБОВ'ЯЗКОВО включай ключ "echarts_option" з повним ECharts option об'єктом.
- БЕРИ РЕАЛЬНІ ЧИСЛА з Data. Нічого не вигадуй.
- Обирай ОДИН найкращий тип графіка для цих даних.
- Title українською.
- Додай tooltip та legend.

Відповідай JSON: {{"components": [...]}}"""


def _needs_chart(rows: list, columns: list) -> bool:
    """Heuristic: charts are useful when there are numeric columns and >1 row."""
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


def make_visualizer_node(
    *,
    visualizer_prompt: str | None,
    default_model_key: str | None,
    pii_masking: bool = False,
    anonymize_tool: BaseTool | None = None,
    deanonymize_tool: BaseTool | None = None,
):
    """Create the visualizer node closure.

    Splits work into parallel sub-calls (report, table, chart),
    merges results, and accumulates token usage.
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

        user_q = "Results available."
        for m in reversed(state["messages"]):
            if isinstance(m, HumanMessage):
                user_q = m.content
                break

        # ── Build shared data context ──
        summary = _compute_summary(rows, columns)

        if len(rows) <= 50:
            data_rows = rows
            data_note = f"All {len(rows)} rows"
        else:
            data_rows = rows[:20]
            data_note = f"Sample: {len(data_rows)} of {len(rows)} rows"

        data_context = _build_data_context(user_q, columns, rows, data_rows, data_note, summary)

        # ── PII anonymize shared context ──
        session_id = metadata.get("session_id", "")
        if pii_masking:
            data_context = await pii_anonymize(
                data_context,
                tool=anonymize_tool,
                session_id=session_id,
            )

        model_key = metadata.get("model_key") or default_model_key
        llm = model_registry.get_llm_with_fallback(key=model_key)

        # ── Determine which sub-calls to run ──
        tasks: dict[str, str] = {"report": _REPORT_PROMPT}
        if _needs_table(rows):
            tasks["table"] = _TABLE_PROMPT
        if _needs_chart(rows, columns):
            tasks["chart"] = _CHART_PROMPT

        timer = StepTimer()
        try:
            with timer:
                results = await _run_parallel_calls(llm, tasks, data_context)

            # ── Merge components in order: report → chart → table → conclusion ──
            all_components: list[dict] = []
            total_usage: dict[str, Any] = {"input_tokens": 0, "output_tokens": 0, "total_cost": 0.0}
            sub_details: dict[str, Any] = {}

            for call_name in ("report", "chart", "table"):
                if call_name not in results:
                    continue
                comps, usage = results[call_name]
                _acc_usage(total_usage, usage)
                sub_details[call_name] = len(comps)

                for comp in comps:
                    if not isinstance(comp, dict):
                        continue
                    # Report: title goes first, conclusion goes last
                    if call_name == "report":
                        all_components.append(comp)
                    elif call_name == "chart":
                        all_components.append(comp)
                    elif call_name == "table":
                        # Only inject raw rows as fallback if LLM returned empty
                        if comp.get("type") == "table" and not comp.get("rows") and rows:
                            comp["rows"] = rows[:200]
                        all_components.append(comp)

            # ── Single-pass PII deanonymize after merge ──
            if pii_masking and all_components:
                all_components = await _deanonymize_components(
                    all_components,
                    deanonymize_tool,
                    session_id,
                )

            # Reorder: text header first, conclusion text last
            header = [
                c
                for c in all_components
                if c.get("type") == "text" and "Висновок" not in str(c.get("content", ""))
            ]
            kpis = [c for c in all_components if c.get("type") == "kpi_cards"]
            charts = [
                c
                for c in all_components
                if c.get("type") in ("bar_chart", "line_chart", "pie_chart")
            ]
            tables = [c for c in all_components if c.get("type") == "table"]
            conclusions = [
                c
                for c in all_components
                if c.get("type") == "text" and "Висновок" in str(c.get("content", ""))
            ]
            other = [
                c for c in all_components if c not in header + kpis + charts + tables + conclusions
            ]

            ordered = header + kpis + tables + charts + conclusions + other
            comp_types = [c.get("type") for c in ordered][:8]

            return {
                "components": ordered,
                "messages": [
                    AIMessage(
                        content=json.dumps(
                            {"components": ordered}, ensure_ascii=False, default=str
                        )[:2000]
                    )
                ],
                "_token_usage": acc_tokens(state, total_usage),
                "_steps": [
                    step(
                        "visualizer",
                        timer=timer,
                        request={
                            "question": user_q[:500],
                            "row_count": len(rows),
                            "parallel_calls": list(tasks.keys()),
                        },
                        result={
                            "components": comp_types,
                            "count": len(ordered),
                            "sub_calls": sub_details,
                        },
                        components=len(ordered),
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


# ── Internal helpers ────────────────────────────────────────────────


def _compute_summary(rows: list, columns: list) -> dict:
    """Compute summary stats for numeric columns."""
    summary = {}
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
    """Build the shared data context string for sub-prompts."""
    parts = [
        f"Запит користувача: {user_q}",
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
    tasks: dict[str, str],
    data_context: str,
) -> dict[str, tuple[list[dict], dict]]:
    """Run sub-calls in parallel and return {name: (components, usage)}.

    No deanonymization here — that happens once after merge to avoid
    concurrent calls to Zero with the same session_id.
    """

    async def _one_call(name: str, system_prompt: str) -> tuple[str, list[dict], dict]:
        messages = [SystemMessage(content=system_prompt), HumanMessage(content=data_context)]
        response, usage = await invoke_model(llm, messages)
        data = extract_json(response.content)
        comps = data.get("components", []) if data else []
        return name, comps, usage

    coros = [_one_call(name, prompt) for name, prompt in tasks.items()]
    results_list = await asyncio.gather(*coros, return_exceptions=True)

    results: dict[str, tuple[list[dict], dict]] = {}
    for item in results_list:
        if isinstance(item, Exception):
            logger.warning("Visualizer sub-call failed: %s", item)
            continue
        name, comps, usage = item
        results[name] = (comps, usage)

    return results


async def _deanonymize_components(
    components: list[dict],
    deanonymize_tool: BaseTool | None,
    session_id: str,
) -> list[dict]:
    """Single-pass PII deanonymize on merged components.

    Serialises all components to a JSON string, calls Zero once,
    then parses back. This avoids race conditions from concurrent
    deanonymize calls with the same session_id.
    """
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
