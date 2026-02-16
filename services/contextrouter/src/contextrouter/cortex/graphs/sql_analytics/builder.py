"""Builder for the SQL component analytics graph.

This graph implements the full ContextMed analytics pipeline (Planner -> Exec -> Verify -> Visualize)
running remotely in the Router, using project-specific prompts and tools.
"""
from __future__ import annotations

import json
import logging
import re
from typing import Annotated, Any, Sequence, TypedDict

from langchain_core.messages import BaseMessage, SystemMessage, HumanMessage
from langgraph.graph import END, StateGraph
from langgraph.graph.message import add_messages

from contextrouter.modules.models import model_registry
from contextrouter.modules.tools import discover_all_tools

logger = logging.getLogger(__name__)


# ============================================================================
# State
# ============================================================================


class SqlAnalyticsState(TypedDict):
    """State for SQL analytics graph."""
    messages: Annotated[Sequence[BaseMessage], add_messages]
    metadata: dict[str, Any]

    # Pipeline data (shared with NSZU logic)
    sql: str
    purpose: str
    format: str
    sql_result: dict[str, Any]
    validation: dict[str, Any]
    components: list[dict[str, Any]]
    
    # Control
    error: str
    retry_count: int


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

    # 2. Resolve Tools
    all_tools = {t.name: t for t in discover_all_tools()}
    sql_tool = None
    for name in tool_names:
        if name in all_tools:
            sql_tool = all_tools[name]
            break
            
    if not sql_tool and tool_names:
        logger.warning(f"SQL Tool '{tool_names[0]}' not found in registry")

    # 3. Nodes

    async def planner_node(state: SqlAnalyticsState):
        messages = state["messages"]
        metadata = state.get("metadata") or {}
        model_key = metadata.get("model_key") or default_model_key
        llm = model_registry.get_llm_with_fallback(key=model_key)
        
        # Increment retry count if returning from error
        current_retry = state.get("retry_count", 0)
        if state.get("error"):
             current_retry += 1
        
        # Prepare context
        sys_msg = SystemMessage(content=planner_prompt)
        history = list(messages)
        
        if state.get("error") and state.get("sql"):
            history.append(HumanMessage(
                content=f"Previous SQL failed:\nSQL: {state['sql']}\nError: {state['error']}\nFix it."
            ))
            
        try:
            input_msgs = [sys_msg] + history
            response = await llm.ainvoke(input_msgs) # Implicit json_mode request via prompt
            
            data = _extract_json(response.content)
            
            if not data:
                return {
                    "error": "Failed to parse JSON response from planner",
                    "sql": "",
                    "retry_count": current_retry
                }
                
            return {
                "sql": data.get("sql", ""),
                "purpose": data.get("purpose", ""),
                "format": data.get("format", "table"),
                "error": "", 
                "messages": [response],
                "retry_count": current_retry
            }
        except Exception as e:
            return {"error": str(e), "retry_count": current_retry}

    async def execute_node(state: SqlAnalyticsState):
        if not sql_tool:
            return {"error": "No SQL tool configured", "sql_result": {}}
            
        sql = state.get("sql")
        if not sql:
            return {"error": "No SQL to execute", "sql_result": {}}

        try:
            res = await sql_tool.ainvoke(sql)
            
            if isinstance(res, str):
                try:
                    res = json.loads(res)
                except:
                    pass
            
            if not isinstance(res, dict):
                res = {"raw_output": res}
            
            # Check for tool error convention
            if res.get("error"):
                 return {"error": res["error"], "sql_result": {}}
                
            return {"sql_result": res, "error": ""}
            
        except Exception as e:
             return {"error": str(e), "sql_result": {}}

    async def verifier_node(state: SqlAnalyticsState):
        if not verifier_prompt:
             return {"validation": {"valid": True}}
             
        sql = state.get("sql")
        res = state.get("sql_result")
        prompt = f"SQL: {sql}\nResult: {str(res)[:1000]}..." 
        
        messages = [
            SystemMessage(content=verifier_prompt),
            HumanMessage(content=prompt)
        ]
        
        metadata = state.get("metadata") or {}
        model_key = metadata.get("model_key") or default_model_key
        llm = model_registry.get_llm_with_fallback(key=model_key)
        
        try:
            response = await llm.ainvoke(messages)
            data = _extract_json(response.content)
            return {"validation": data}
        except Exception as e:
            logger.warning("Verifier failed: %s", e)
            return {"validation": {"valid": True, "warning": str(e)}}

    async def visualizer_node(state: SqlAnalyticsState):
        if not visualizer_prompt:
             return {"components": [{"type": "table", "data": state.get("sql_result")}]}

        sql_result = state.get("sql_result")
        metadata = state.get("metadata") or {}
        
        # User question context
        user_q = "Results available."
        for m in reversed(state["messages"]):
            if isinstance(m, HumanMessage):
                user_q = m.content
                break
        
        prompt = f"User Question: {user_q}\nData: {json.dumps(sql_result, default=str)[:3000]}"
        
        messages = [
            SystemMessage(content=visualizer_prompt),
            HumanMessage(content=prompt)
        ]
        
        model_key = metadata.get("model_key") or default_model_key
        llm = model_registry.get_llm_with_fallback(key=model_key)
        
        try:
            response = await llm.ainvoke(messages)
            data = _extract_json(response.content)
            comps = data.get("components", []) if data else []
            return {"components": comps, "messages": [response]}
        except Exception as e:
            logger.error("Visualizer failed: %s", e)
            return {"components": [{"type": "error", "content": str(e)}]}

    # 4. Graph Structure
    workflow = StateGraph(SqlAnalyticsState)
    
    workflow.add_node("planner", planner_node)
    workflow.add_node("execute_sql", execute_node)
    workflow.add_node("verifier", verifier_node)
    workflow.add_node("visualizer", visualizer_node)
    
    workflow.set_entry_point("planner")
    
    # Conditional logic
    def after_planner(state):
        if state.get("error") and not state.get("sql"):
             # If completely failed to generate SQL (e.g. LLM error)
             return END 
        return "execute_sql"
        
    def after_execute(state):
        if state.get("error"):
             count = state.get("retry_count", 0)
             if count >= max_retries:
                 return END
             return "planner"
        return "verifier"
        
    def after_verifier(state):
        val = state.get("validation", {})
        if not val.get("valid", True):
             count = state.get("retry_count", 0)
             if count >= max_retries:
                 return END
             return "planner"
        return "visualizer"

    workflow.add_conditional_edges("planner", after_planner)
    workflow.add_conditional_edges("execute_sql", after_execute)
    workflow.add_conditional_edges("verifier", after_verifier)
    
    workflow.add_edge("visualizer", END)
    
    return workflow.compile()
