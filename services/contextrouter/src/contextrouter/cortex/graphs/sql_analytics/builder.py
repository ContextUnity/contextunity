"""Builder for the SQL component analytics graph.

This graph implements the full analytics pipeline:
    Planner → Exec → Verify → Visualize → Reflect(trace) → END

Runs remotely in Router, using project-specific prompts and tools.
Trace logging uses the shared log_execution_trace tool from the tool registry.
"""

from __future__ import annotations

import json
import logging
import re
import time
from typing import Annotated, Any, Sequence, TypedDict

from langchain_core.messages import AIMessage, BaseMessage, HumanMessage, SystemMessage
from langgraph.graph import END, StateGraph
from langgraph.graph.message import add_messages

from contextrouter.core import get_core_config
from contextrouter.modules.models import model_registry
from contextrouter.modules.models.types import ModelRequest, TextPart
from contextrouter.modules.tools import discover_all_tools, get_tool

logger = logging.getLogger(__name__)

# Verbose graph-level logging — lazy to avoid import-time config access
_dbg_cache: bool | None = None


def _dbg() -> bool:
    global _dbg_cache
    if _dbg_cache is None:
        try:
            _dbg_cache = get_core_config().debug_graph_messages
        except Exception:
            _dbg_cache = False
    return _dbg_cache


# ============================================================================
# State
# ============================================================================


class SqlAnalyticsState(TypedDict):
    """State for SQL analytics graph."""

    messages: Annotated[Sequence[BaseMessage], add_messages]
    metadata: dict[str, Any]

    # Pipeline data
    sql: str
    purpose: str
    format: str
    sql_result: dict[str, Any]
    validation: dict[str, Any]
    components: list[dict[str, Any]]

    # Control
    error: str
    retry_count: int
    _start_ts: float
    _token_usage: dict[str, Any]  # accumulated {input_tokens, output_tokens, total_cost}


# ============================================================================
# Helpers
# ============================================================================


def _extract_json(text: str) -> dict:
    """Robust JSON extraction."""
    text = text.strip()
    try:
        return json.loads(text)
    except json.JSONDecodeError:
        pass

    match = re.search(r"```(?:json)?\s*\n?(.*?)```", text, re.DOTALL)
    if match:
        try:
            return json.loads(match.group(1).strip())
        except json.JSONDecodeError:
            pass

    start = text.find("{")
    end = text.rfind("}")
    if start != -1 and end > start:
        try:
            return json.loads(text[start : end + 1])
        except json.JSONDecodeError:
            pass

    return {}


# ============================================================================
# Model Bridge (Router API → LangChain-style)
# ============================================================================


async def _invoke_model(model: Any, messages: list[BaseMessage]) -> AIMessage:
    """Bridge LangChain messages to Router model.generate() API.

    Extracts system prompt from SystemMessage, concatenates remaining
    messages into a single TextPart, and returns result as AIMessage.
    """
    system = None
    parts_text: list[str] = []

    for msg in messages:
        if isinstance(msg, SystemMessage):
            system = msg.content
        elif isinstance(msg, (HumanMessage, AIMessage)):
            role = "user" if isinstance(msg, HumanMessage) else "assistant"
            parts_text.append(f"{role}: {msg.content}")
        else:
            parts_text.append(str(msg.content))

    request = ModelRequest(
        parts=[TextPart(text="\n\n".join(parts_text))],
        system=system,
        response_format="json_object",
    )
    response = await model.generate(request)
    # Return AIMessage + token usage stats
    usage = response.usage
    usage_dict = {
        "input_tokens": usage.input_tokens or 0 if usage else 0,
        "output_tokens": usage.output_tokens or 0 if usage else 0,
        "total_cost": usage.total_cost or 0.0 if usage else 0.0,
    }
    return AIMessage(content=response.text), usage_dict


# ============================================================================
# Builder
# ============================================================================


def build_sql_analytics_graph(config: dict) -> Any:
    """Build the SQL analytics graph based on registration config."""

    # 1. Config & Prompts
    planner_prompt = config.get("planner_prompt", "You are a helpful analyst.")
    verifier_prompt = config.get("verifier_prompt", "")
    visualizer_prompt = config.get("visualizer_prompt", "")

    tool_names = config.get("tool_bindings", [])
    default_model_key = config.get("model_key")
    max_retries = config.get("max_retries", 2)

    logger.info(
        "Building sql_analytics graph: tools=%s, retries=%d, verifier=%s, visualizer=%s",
        tool_names,
        max_retries,
        bool(verifier_prompt),
        bool(visualizer_prompt),
    )

    # 2. Resolve Tools
    all_tools = {t.name: t for t in discover_all_tools()}
    sql_tool = None
    for name in tool_names:
        if name in all_tools:
            sql_tool = all_tools[name]
            break

    logger.info("SQL tool resolved: %s", sql_tool.name if sql_tool else "NONE")
    if _dbg():
        logger.debug("Available tools: %s", list(all_tools.keys()))

    if not sql_tool and tool_names:
        logger.warning(f"SQL Tool '{tool_names[0]}' not found in registry")

    # Helper: accumulate token usage across nodes
    def _acc_tokens(state: dict, usage: dict) -> dict:
        """Merge new usage into accumulated _token_usage."""
        prev = state.get("_token_usage") or {}
        return {
            "input_tokens": prev.get("input_tokens", 0) + usage.get("input_tokens", 0),
            "output_tokens": prev.get("output_tokens", 0) + usage.get("output_tokens", 0),
            "total_cost": prev.get("total_cost", 0.0) + usage.get("total_cost", 0.0),
        }

    # 3. Nodes

    async def planner_node(state: SqlAnalyticsState):
        # Record pipeline start time on first entry
        updates: dict[str, Any] = {}
        if not state.get("_start_ts"):
            updates["_start_ts"] = time.monotonic()

        messages = state["messages"]
        metadata = state.get("metadata") or {}
        model_key = metadata.get("model_key") or default_model_key
        llm = model_registry.get_llm_with_fallback(key=model_key)

        # Increment retry count if returning from error or failed validation
        current_retry = state.get("retry_count", 0)
        validation = state.get("validation") or {}
        if state.get("error") or (validation and not validation.get("valid", True)):
            current_retry += 1

        # Prepare context
        sys_msg = SystemMessage(content=planner_prompt)
        history = list(messages)

        if state.get("error") and state.get("sql"):
            history.append(
                HumanMessage(
                    content=f"Previous SQL failed:\nSQL: {state['sql']}\nError: {state['error']}\nFix it."
                )
            )

        try:
            input_msgs = [sys_msg] + history
            response, usage = await _invoke_model(llm, input_msgs)

            data = _extract_json(response.content)
            logger.info(
                "planner_node: keys=%s, sql_len=%d",
                list(data.keys()) if data else "EMPTY",
                len(data.get("sql", "")) if data else 0,
            )
            if _dbg():
                logger.debug("planner_node: LLM content[:500]=%s", response.content[:500])

            token_acc = _acc_tokens(state, usage)

            if not data:
                return {
                    **updates,
                    "error": "Failed to parse JSON response from planner",
                    "sql": "",
                    "retry_count": current_retry,
                    "iteration": current_retry + 1,
                    "_token_usage": token_acc,
                }

            return {
                **updates,
                "sql": data.get("sql", ""),
                "purpose": data.get("purpose", ""),
                "format": data.get("format", "table"),
                "error": "",
                "messages": [response],
                "retry_count": current_retry,
                "iteration": current_retry + 1,
                "_token_usage": token_acc,
            }
        except Exception as e:
            return {**updates, "error": str(e), "retry_count": current_retry}

    async def execute_node(state: SqlAnalyticsState):
        if not sql_tool:
            logger.error("No SQL tool configured! tool_bindings=%s", tool_names)
            return {"error": "No SQL tool configured", "sql_result": {}}

        sql = state.get("sql")
        if not sql:
            logger.warning("execute_node: no SQL in state")
            return {"error": "No SQL to execute", "sql_result": {}}

        logger.info("execute_node: running SQL tool '%s'", sql_tool.name)
        if _dbg():
            logger.debug("execute_node: sql=%s", sql[:500])

        try:
            res = await sql_tool.ainvoke(sql)
            logger.debug("execute_node: tool returned type=%s", type(res).__name__)

            if isinstance(res, str):
                try:
                    res = json.loads(res)
                except Exception:
                    pass

            if not isinstance(res, dict):
                res = {"raw_output": res}

            # Check for tool error convention
            if res.get("error"):
                logger.warning("execute_node: tool error: %s", res["error"])
                return {"error": res["error"], "sql_result": {}}

            row_count = len(res.get("rows", []))
            logger.info("execute_node: success, %d rows returned", row_count)
            return {"sql_result": res, "error": ""}

        except Exception as e:
            logger.error("execute_node: exception: %s", e)
            return {"error": str(e), "sql_result": {}}

    async def verifier_node(state: SqlAnalyticsState):
        if not verifier_prompt:
            return {"validation": {"valid": True}}

        sql = state.get("sql")
        sql_result = state.get("sql_result") or {}
        if not sql or not sql_result:
            return {"validation": {"valid": True}}

        # Extract user question from messages (like local graph does)
        user_q = ""
        for m in reversed(state["messages"]):
            if isinstance(m, HumanMessage):
                user_q = m.content
                break
            elif isinstance(m, dict) and m.get("role") == "user":
                user_q = m.get("content", "")
                break

        columns = sql_result.get("columns", []) if isinstance(sql_result, dict) else []
        rows = sql_result.get("rows", [])[:5] if isinstance(sql_result, dict) else []
        row_count = sql_result.get("row_count", len(rows)) if isinstance(sql_result, dict) else 0

        prompt = (
            f"Запит користувача: {user_q}\n"
            f"SQL: {sql}\n"
            f"Колонки: {columns}\n"
            f"Перші рядки ({len(rows)}):\n{json.dumps(rows, ensure_ascii=False, default=str)}\n"
            f"Всього рядків: {row_count}"
        )

        messages = [SystemMessage(content=verifier_prompt), HumanMessage(content=prompt)]

        metadata = state.get("metadata") or {}
        model_key = metadata.get("model_key") or default_model_key
        llm = model_registry.get_llm_with_fallback(key=model_key)

        try:
            response, usage = await _invoke_model(llm, messages)
            data = _extract_json(response.content)
            issues = data.get("issues", [])
            logger.info(
                "verifier_node: valid=%s, issues=%d",
                data.get("valid"),
                len(issues),
            )
            if _dbg and issues:
                logger.debug("verifier_node: issues=%s", issues)
            return {"validation": data, "_token_usage": _acc_tokens(state, usage)}
        except Exception as e:
            logger.warning("Verifier failed (treating as valid): %s", e)
            return {"validation": {"valid": True, "warning": str(e)}}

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
            response, usage = await _invoke_model(llm, messages)
            data = _extract_json(response.content)
            comps = data.get("components", []) if data else []

            # Inject real rows into table components (LLM only saw sample)
            for comp in comps:
                if isinstance(comp, dict) and comp.get("type") == "table" and rows:
                    comp["rows"] = rows[:200]

            return {
                "components": comps,
                "messages": [response],
                "_token_usage": _acc_tokens(state, usage),
            }
        except Exception as e:
            logger.error("Visualizer failed: %s", e)
            # Fallback: build table programmatically
            col_objs = [{"key": c, "label": c} for c in columns] if columns else []
            return {"components": [{"type": "table", "columns": col_objs, "rows": rows[:200]}]}

    # ── Reflect node (trace logging via tool) ────────────────────────

    async def reflect_node(state: SqlAnalyticsState):
        """Log execution trace via log_execution_trace tool."""
        trace_tool = get_tool("log_execution_trace")
        if not trace_tool:
            logger.warning("log_execution_trace tool not found, skipping trace")
            return {}

        pipeline_start = state.get("_start_ts") or time.monotonic()
        timing_ms = int((time.monotonic() - pipeline_start) * 1000)
        metadata = state.get("metadata") or {}

        # Build tool_calls summary from pipeline steps
        tool_calls = []
        if state.get("sql"):
            tool_calls.append({"tool": "planner", "status": "ok"})
        if state.get("sql_result"):
            tool_calls.append(
                {
                    "tool": "execute_sql",
                    "status": "error" if state.get("error") else "ok",
                    "row_count": state.get("sql_result", {}).get("row_count", 0),
                }
            )
        if state.get("validation"):
            tool_calls.append({"tool": "verifier", "status": "ok"})
        if state.get("components"):
            tool_calls.append({"tool": "visualizer", "status": "ok"})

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
                    },
                    "provenance": [
                        f"agent:{metadata.get('agent_id', 'sql_analytics')}",
                        "router:sql_analytics:execute",
                    ],
                }
            )
        except Exception as e:
            logger.warning("Failed to log trace: %s", e)

        return {}

    # 4. Graph Structure
    workflow = StateGraph(SqlAnalyticsState)

    workflow.add_node("planner", planner_node)
    workflow.add_node("execute_sql", execute_node)
    workflow.add_node("verifier", verifier_node)
    workflow.add_node("visualizer", visualizer_node)
    workflow.add_node("reflect", reflect_node)

    workflow.set_entry_point("planner")

    # Conditional logic
    def after_planner(state):
        if state.get("error") and not state.get("sql"):
            return "reflect"  # Log trace even on failure
        return "execute_sql"

    def after_execute(state):
        if state.get("error"):
            count = state.get("retry_count", 0)
            if count >= max_retries:
                # If we have data from a previous successful execution, visualize it
                sql_result = state.get("sql_result") or {}
                if isinstance(sql_result, dict) and sql_result.get("rows"):
                    return "visualizer"
                return "reflect"
            return "planner"
        return "verifier"

    def after_verifier(state):
        val = state.get("validation", {})
        if not val.get("valid", True):
            count = state.get("retry_count", 0)
            if count >= max_retries:
                # Still visualize — we have data, verifier just isn't happy
                return "visualizer"
            return "planner"
        return "visualizer"

    workflow.add_conditional_edges("planner", after_planner)
    workflow.add_conditional_edges("execute_sql", after_execute)
    workflow.add_conditional_edges("verifier", after_verifier)

    workflow.add_edge("visualizer", "reflect")
    workflow.add_edge("reflect", END)

    return workflow.compile()
