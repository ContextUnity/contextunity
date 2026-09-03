"""Agent node — LLM reasoning with tool binding."""

from __future__ import annotations

import time

from contextunity.core import ContextToken, get_contextunit_logger
from langchain_core.messages import AIMessage, BaseMessage
from langchain_core.runnables import RunnableConfig

from contextunity.router.core import get_core_config
from contextunity.router.cortex.config_resolution import (
    get_node_manifest_config,
    metadata_project_id,
)
from contextunity.router.cortex.dispatcher_agent.model_invocation import (
    invoke_dispatcher_model,
    resolve_dispatcher_model,
)
from contextunity.router.cortex.dispatcher_agent.runtime_ports import (
    DispatcherModelPort,
    DispatcherModelRequest,
    DispatcherToolPort,
    default_dispatcher_runtime_ports,
)
from contextunity.router.cortex.dispatcher_agent.tool_selection import (
    make_dispatcher_tool_request,
)
from contextunity.router.cortex.types import (
    GraphState,
    NodeFunc,
    StateUpdate,
    extract_message_content,
)
from contextunity.router.modules.models.invocation_gateway import ModelInvocationContext

logger = get_contextunit_logger(__name__)


def _message_text(message: BaseMessage) -> str:
    """Normalize LangChain message content to plain text."""
    return extract_message_content(message)


def _coerce_ai_message(response: object) -> AIMessage:
    """Narrow model output to the ``AIMessage`` contract used by dispatcher state."""
    if isinstance(response, AIMessage):
        return response
    if isinstance(response, BaseMessage):
        return AIMessage(content=_message_text(response))
    return AIMessage(content=str(response))


def _next_iteration(state: GraphState) -> int:
    """Advance optional graph iteration state from a zero-based default."""
    return state.get("iteration", 0) + 1


def make_agent_node(model_port: DispatcherModelPort, tool_port: DispatcherToolPort) -> NodeFunc:
    """Bind trusted runtime ports into an agent node closure."""

    async def agent_node_with_ports(state: GraphState, config: RunnableConfig) -> StateUpdate:
        return await _run_agent_node(state, config, model_port, tool_port)

    return agent_node_with_ports


async def agent_node(state: GraphState, config: RunnableConfig) -> StateUpdate:
    """Run the registry-backed production dispatcher agent node."""
    runtime_ports = default_dispatcher_runtime_ports()
    return await _run_agent_node(state, config, runtime_ports.model, runtime_ports.tools)


async def _run_agent_node(
    state: GraphState,
    config: RunnableConfig,
    model_port: DispatcherModelPort,
    tool_port: DispatcherToolPort,
) -> StateUpdate:
    """LLM reasoning node — decides which tools to use."""
    updates: dict[str, object] = {}
    if not state.get("_start_ts"):
        updates["_start_ts"] = time.monotonic()

    node_config = get_node_manifest_config(state, "agent")
    model_name = node_config.get("model", get_core_config().models.default_llm)
    ctx_token = state.get("__token__")
    from contextunity.router.cortex.tenant_resolution import resolve_token_tenant

    tenant_id = resolve_token_tenant(
        ctx_token if isinstance(ctx_token, ContextToken) else None,
        boundary="Dispatcher agent model",
    )
    selection = model_port.select(
        DispatcherModelRequest(
            model_name=model_name,
            tenant_id=tenant_id,
            session_id=state["session_id"],
            trace_id=state["trace_id"],
            iteration=state.get("iteration", 0),
        )
    )
    execution = resolve_dispatcher_model(
        selection=selection,
        model_name=model_name,
        project_id=metadata_project_id(state),
        tenant_id=tenant_id,
    )
    if not execution.supports_tool_binding:
        logger.warning("Model '%s' does not support tool binding", model_name)
        return {
            **updates,
            "messages": [AIMessage(content="The selected model does not support tool usage.")],
            "iteration": _next_iteration(state),
            "error_detected": True,
        }
    if state.get("error_detected") and not state.get("healing_triggered"):
        logger.warning("Self-healing requested but unavailable. Skipping.")
        return {
            "messages": [
                AIMessage(
                    content="Self-healing is not yet available. Error detected but healing skipped."
                )
            ],
            "iteration": _next_iteration(state),
            "healing_triggered": True,
        }

    tools = tool_port.executable_tools(make_dispatcher_tool_request(state, tenant_id=tenant_id))
    allowed = state.get("allowed_tools", [])
    logger.info(
        "Dispatcher agent loaded %d tools (allowed_filter=%d entries)", len(tools), len(allowed)
    )
    if not tools:
        logger.warning("No tools available for dispatcher agent")
        return {
            **updates,
            "messages": [
                AIMessage(
                    content="No tools are currently available. Please check tool registration."
                )
            ],
            "iteration": _next_iteration(state),
        }
    response = await invoke_dispatcher_model(
        execution=execution,
        state=state,
        tools=tools,
        config=config,
        context=ModelInvocationContext.dispatcher_agent(),
    )
    return {
        **updates,
        "messages": [_coerce_ai_message(response)],
        "iteration": _next_iteration(state),
    }


__all__ = ["agent_node", "make_agent_node"]
