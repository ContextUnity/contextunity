"""Dispatcher tool execution through the sole Router effect gateway."""

from __future__ import annotations

from contextunity.core import get_contextunit_logger
from contextunity.core.types import is_json_dict, is_object_dict, is_object_list
from langchain_core.messages import ToolMessage
from langchain_core.runnables import RunnableConfig
from langchain_core.tools import BaseTool

from contextunity.router.cortex.tool_gateway import ToolEffectPolicy, ToolInvocationGateway
from contextunity.router.cortex.types import GraphState, StateUpdate
from contextunity.router.langchain_boundaries import invoke_tool_arun
from contextunity.router.modules.tools.secure import SecureTool

logger = get_contextunit_logger(__name__)


def _effect_policy(tool: BaseTool) -> ToolEffectPolicy:
    """Resolve the explicit effect policy; authorization scope is not evidence."""
    capability_id = (
        tool.required_permission or f"tool:{tool.name}"
        if isinstance(tool, SecureTool)
        else f"tool:{tool.name}"
    )
    if isinstance(tool, SecureTool) and tool.effect_policy == "read_only":
        return ToolEffectPolicy.read_only(
            adapter_id=f"secure-tool:{tool.name}",
            capability_id=capability_id,
        )
    return ToolEffectPolicy.unknown(
        adapter_id=f"secure-tool:{tool.name}",
        capability_id=capability_id,
    )


async def tools_executor_node(state: GraphState, config: RunnableConfig) -> StateUpdate:
    """Execute validated assistant tool calls through ``ToolInvocationGateway``."""
    from contextunity.router.cortex.dispatcher_agent.tool_resolution import (
        dispatcher_tools_for_state,
    )

    tools = dispatcher_tools_for_state(state)
    if not tools:
        logger.warning("Dispatcher tools node invoked with no executable tools")
        return {}
    messages = state.get("messages")
    if not is_object_list(messages) or not messages:
        raise ValueError("Dispatcher tools node requires an assistant message")
    raw_calls = getattr(messages[-1], "tool_calls", None)
    if not is_object_list(raw_calls):
        return {}
    by_name = {tool.name: tool for tool in tools}
    results: list[ToolMessage] = []
    for raw_call in raw_calls:
        if not is_object_dict(raw_call):
            raise ValueError("Dispatcher tool call must be an object")
        tool_name = raw_call.get("name")
        call_id = raw_call.get("id")
        args = raw_call.get("args")
        if not isinstance(tool_name, str) or not isinstance(call_id, str) or not is_json_dict(args):
            raise ValueError("Dispatcher tool call has an invalid name, id, or arguments")
        tool = by_name.get(tool_name)
        if tool is None:
            raise ValueError("Dispatcher tool call is not allowlisted")
        selected_tool = tool
        outcome = await ToolInvocationGateway().invoke(
            tool_name=tool_name,
            policy=_effect_policy(selected_tool),
            operation=lambda: invoke_tool_arun(selected_tool, args, config=config),
        )
        results.append(ToolMessage(tool_call_id=call_id, content=str(outcome.result)))
    return {"messages": results}


__all__ = ["tools_executor_node"]
