"""Agent node — LLM reasoning with tool binding."""

from __future__ import annotations

import time
from typing import TYPE_CHECKING, Any

from contextunity.core import get_contextunit_logger
from langchain_core.runnables import RunnableConfig

from contextunity.router.core import get_core_config
from contextunity.router.cortex.config_resolution import get_node_manifest_config
from contextunity.router.cortex.dispatcher_agent.prompts import SYSTEM_PROMPT
from contextunity.router.cortex.types import GraphState, StateUpdate
from contextunity.router.modules.models import model_registry
from contextunity.router.modules.tools import discover_all_tools

if TYPE_CHECKING:
    pass

logger = get_contextunit_logger(__name__)


async def agent_node(state: GraphState, config: RunnableConfig) -> StateUpdate:
    """LLM reasoning node — decides which tools to use."""
    # Record pipeline start time on first iteration
    updates: dict[str, object] = {}
    if not state.get("_start_ts"):
        updates["_start_ts"] = time.monotonic()

    node_config = get_node_manifest_config(state, "agent")
    core_config = get_core_config()
    model_name = node_config.get("model", core_config.models.default_llm)

    from contextunity.router.cortex.dispatcher_agent.llm_tool_binding import LLMWithToolBind

    llm_raw: Any = model_registry.create_llm(model_name)
    llm: LLMWithToolBind = llm_raw

    # Self-healing trigger (stub — self_healing graph removed, will be reimplemented as compiled graph)
    if state.get("error_detected") and not state.get("healing_triggered"):
        logger.warning(
            "Self-healing requested but self_healing graph is not yet reimplemented. Skipping."
        )
        from langchain_core.messages import AIMessage

        return {
            "messages": [
                AIMessage(
                    content="Self-healing is not yet available. Error detected but healing skipped."
                )
            ],
            "iteration": state["iteration"] + 1,
            "healing_triggered": True,
        }

    # Discover and optionally filter tools
    tools = discover_all_tools()
    allowed = state.get("allowed_tools", [])
    if allowed and "*" not in allowed:
        allowed_set = set(allowed)
        tools = [t for t in tools if t.name in allowed_set]

    logger.info(
        "Dispatcher agent loaded %d tools (allowed_filter=%d entries)",
        len(tools),
        len(allowed),
    )

    if not tools:
        logger.warning("No tools available for dispatcher agent")
        from langchain_core.messages import AIMessage

        return {
            **updates,
            "messages": [
                AIMessage(
                    content="No tools are currently available. Please check tool registration."
                )
            ],
            "iteration": state["iteration"] + 1,
        }

    llm_with_tools = llm.bind_tools(tools)

    from langchain_core.messages import SystemMessage

    system_prompt = (state.get("meta") or {}).get("system_prompt") or SYSTEM_PROMPT
    full_messages = [SystemMessage(content=system_prompt)] + list(state["messages"])

    response = await llm_with_tools.ainvoke(full_messages)

    return {**updates, "messages": [response], "iteration": state["iteration"] + 1}


__all__ = ["agent_node"]
