"""Dispatcher tool execution through the sole Router effect gateway."""

from __future__ import annotations

from contextunity.core import ContextToken, get_contextunit_logger
from contextunity.core.types import is_json_dict, is_object_dict, is_object_list
from langchain_core.messages import ToolMessage
from langchain_core.runnables import RunnableConfig

from contextunity.router.cortex.dispatcher_agent.runtime_ports import (
    DispatcherToolCall,
    DispatcherToolPort,
    default_dispatcher_runtime_ports,
)
from contextunity.router.cortex.dispatcher_agent.tool_selection import (
    make_dispatcher_tool_request,
)
from contextunity.router.cortex.tenant_resolution import resolve_token_tenant
from contextunity.router.cortex.types import GraphState, NodeFunc, StateUpdate

logger = get_contextunit_logger(__name__)


def make_tools_executor_node(tool_port: DispatcherToolPort) -> NodeFunc:
    """Bind trusted tool selection and execution into a node closure."""

    async def tools_executor_node_with_ports(
        state: GraphState, config: RunnableConfig
    ) -> StateUpdate:
        return await _run_tools_executor_node(state, config, tool_port)

    return tools_executor_node_with_ports


async def tools_executor_node(state: GraphState, config: RunnableConfig) -> StateUpdate:
    """Run the production dispatcher tool node with default runtime dependencies."""
    return await _run_tools_executor_node(state, config, default_dispatcher_runtime_ports().tools)


async def _run_tools_executor_node(
    state: GraphState, config: RunnableConfig, tool_port: DispatcherToolPort
) -> StateUpdate:
    """Execute validated assistant tool calls through the bound tool runtime."""
    ctx_token = state.get("__token__")
    tenant_id = resolve_token_tenant(
        ctx_token if isinstance(ctx_token, ContextToken) else None,
        boundary="Dispatcher tool execution",
    )
    tools = tool_port.executable_tools(make_dispatcher_tool_request(state, tenant_id=tenant_id))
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
        result = await tool_port.invoke(
            tool=tool,
            call=DispatcherToolCall(name=tool_name, call_id=call_id, args=args),
            tenant_id=tenant_id,
            config=config,
        )
        results.append(ToolMessage(tool_call_id=call_id, content=result))
    return {"messages": results}


__all__ = ["make_tools_executor_node", "tools_executor_node"]
