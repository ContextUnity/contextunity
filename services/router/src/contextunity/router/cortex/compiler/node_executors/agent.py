"""Agent Node Executor for compiled graphs.
Runs an LLM with an explicit allowlist of LangChain tools. Tool execution
uses the normal SecureTool path, so ContextToken permissions and tenant
binding remain enforced by the existing tool security layer.
"""

from __future__ import annotations

from contextunity.core import ContextToken, get_contextunit_logger
from contextunity.core.exceptions import ConfigurationError, SecurityError
from contextunity.core.types import is_json_dict
from langchain_core.messages import BaseMessage, SystemMessage, ToolMessage
from langchain_core.runnables.config import RunnableConfig

from contextunity.router.core.exceptions import RouterLLMError
from contextunity.router.modules.models.registry import ModelRegistry, model_registry

from ...compiler.node_config import NodeConfig
from ...compiler.types import CompilerNodeSpec, ProjectManifest
from ...types import GraphState, NodeFunc, StateUpdate
from .agent_support import (
    messages_from_state,
    resolve_allowed_tool_names,
    resolve_goal_prompt,
    tool_calls_from_message,
)

logger = get_contextunit_logger(__name__)


def make_agent_node(
    node_spec: CompilerNodeSpec,
    manifest_config: ProjectManifest,
    *,
    registry: ModelRegistry | None = None,
) -> NodeFunc:
    """Create a LangGraph node that runs an LLM with explicit tool-calling.

    The returned closure executes a multi-turn tool-calling loop:
    1. Resolve the tool allowlist and bind tools to the LLM.
    2. Inject goal + system prompt + optional ``prompt_ref`` extension.
    3. Invoke the LLM and dispatch each ``tool_call`` via SecureTool.
    4. Feed ``ToolMessage`` results back until no more calls or
       ``max_tool_calls`` is reached.

    Args:
        node_spec: Compiled node specification (model, tools, goal, config).
        manifest_config: Full project manifest for prompt / tool resolution.
        registry: Optional model registry used by the returned executor;
            omitted values use the module registry.

    Returns:
        Async ``NodeFunc`` closure suitable for LangGraph node registration.

    Raises:
        ConfigurationError: If the node has no resolved tools.
        RouterLLMError: If the LLM cannot be instantiated or invoked.
    """
    node_name = node_spec.get("name", "unnamed_agent")
    model_name = node_spec.get("model", "")
    prompt_ref = node_spec.get("prompt_ref")
    _raw_cfg = node_spec.get("config")
    _cfg_dict = dict(_raw_cfg) if is_json_dict(_raw_cfg) else {}
    nc = NodeConfig.model_validate(_cfg_dict)
    node_cfg_map: dict[str, object] = nc.model_dump(mode="python", exclude_none=False)
    input_key = nc.state_input_key or "messages"
    output_key = nc.state_output_key or "final_output"
    tool_choice = nc.tool_choice
    max_tool_calls = int(nc.max_tool_calls if nc.max_tool_calls is not None else 5)
    max_tool_calls = min(max(max_tool_calls, 0), 20)

    allowed_tool_names = resolve_allowed_tool_names(node_spec, manifest_config)
    if not allowed_tool_names:
        raise ConfigurationError(
            message=f"Agent node '{node_name}' requires non-empty tools or toolkits.",
            node_name=node_name,
        )

    async def agent_executor(state: GraphState, config: RunnableConfig) -> StateUpdate:
        """Run the multi-turn tool-calling loop for this agent node.

        Args:
            state: Graph execution state with ``__token__`` and messages.
            config: LangGraph runnable config carrying callback handlers.

        Returns:
            State update with ``output_key`` content and accumulated messages.

        Raises:
            ConfigurationError: If referenced tools are unavailable.
            SecurityError: If an admin-scoped tool is bound without the
                manifest declaring ``admin_graph: true``.
            RouterLLMError: If the LLM cannot be created or is not a
                ``BaseChatModel``.
        """
        from contextunity.router.cortex.config_resolution import metadata_project_id
        from contextunity.router.cortex.tenant_resolution import resolve_token_tenant
        from contextunity.router.modules.tools import discover_tools_for_project

        ctx_token = state.get("__token__")
        tenant_id = resolve_token_tenant(
            ctx_token if isinstance(ctx_token, ContextToken) else None,
            boundary=f"Agent node {node_name!r}",
        )

        available = {
            tool.name: tool for tool in discover_tools_for_project(metadata_project_id(state))
        }
        selected_tools = [available[name] for name in allowed_tool_names if name in available]
        missing = sorted(set(allowed_tool_names) - {tool.name for tool in selected_tools})
        if missing:
            raise ConfigurationError(
                message=f"Agent node '{node_name}' references unavailable tools: {missing}",
                node_name=node_name,
            )

        if not manifest_config.get("admin_graph", False):
            from contextunity.router.modules.tools.secure import SecureTool

            admin_bound = sorted(
                tool.name
                for tool in selected_tools
                if isinstance(tool, SecureTool) and tool.required_permission.startswith("admin:")
            )
            if admin_bound:
                raise SecurityError(
                    message=(
                        f"Agent node '{node_name}' binds admin-scoped tool(s) {admin_bound}, "
                        "but this graph's manifest is not marked admin_graph. Cross-tenant "
                        "admin observability tools may only be bound by graphs explicitly "
                        "designated as admin."
                    ),
                    node_name=node_name,
                )

        try:
            llm = (registry or model_registry).create_chat_model(
                model_name,
                project_id=metadata_project_id(state),
                tenant_id=tenant_id,
            )
        except Exception as exc:  # wraps-to-domain: re-raises as typed exception
            raise RouterLLMError(
                message=f"Agent node '{node_name}' failed to create LLM '{model_name}': {exc}",
                node_name=node_name,
                model=model_name,
            ) from exc

        messages = messages_from_state(state, input_key)

        # Track delta messages to return (for add_messages reducer compatibility).
        # LangGraph's add_messages reducer appends returned messages to existing state.
        # Returning the full list causes exponential duplication.
        new_messages: list[BaseMessage] = []

        # ── Goal injection: agent mode uses task goal, not persona identity ──
        goal_prompt = resolve_goal_prompt(node_spec, node_cfg_map, manifest_config)
        system_sections = [f"Goal:\n{goal_prompt}"]

        explicit_system_prompt = nc.system_prompt
        if explicit_system_prompt:
            system_sections.append(str(explicit_system_prompt))

        system_prompt = "\n\n".join(system_sections)

        # prompt_ref extends the base (goal or explicit)
        if prompt_ref:
            from contextunity.router.cortex.prompt_source import resolve_node_prompt

            inner_config = manifest_config.get("config", manifest_config)
            ref_prompt = inner_config.get(f"{node_name}_prompt")
            ref_prompt_str = resolve_node_prompt(state, node_name, ref_prompt)
            if ref_prompt_str:
                system_prompt = (
                    f"{system_prompt}\n\n{ref_prompt_str}" if system_prompt else ref_prompt_str
                )

        if system_prompt:
            system_msg = SystemMessage(content=system_prompt)
            messages = [system_msg, *messages]
            new_messages.append(system_msg)

        from contextunity.router.modules.models.langchain_boundary import langchain_tool_binder
        from contextunity.router.modules.models.langchain_gateway import (
            LangchainToolBoundRunnable,
            invoke_langchain_tool_bound_model,
        )

        tool_binder = langchain_tool_binder(llm)
        if tool_binder is None:
            raise RouterLLMError(
                message=f"Agent node '{node_name}' requires a chat model with bind_tools().",
                node_name=node_name,
                model=model_name,
            )

        bind_kwargs: dict[str, str] = {}
        if isinstance(tool_choice, str) and tool_choice:
            bind_kwargs["tool_choice"] = tool_choice
        bound_model = tool_binder.bind_tools(selected_tools, **bind_kwargs)
        if not isinstance(bound_model, LangchainToolBoundRunnable):
            raise RouterLLMError(
                message=f"Agent node '{node_name}' received an invalid tool-bound chat model.",
                node_name=node_name,
                model=model_name,
            )
        tool_map = {tool.name: tool for tool in selected_tools}
        from contextunity.router.modules.models.invocation_gateway import ModelInvocationContext

        response = await invoke_langchain_tool_bound_model(
            bound_model,
            messages,
            config=config,
            model_key=model_name,
            context=ModelInvocationContext.compiled_agent(
                prompt_ref=prompt_ref if isinstance(prompt_ref, str) else None,
            ),
        )
        messages.append(response)
        new_messages.append(response)

        tool_call_count = 0
        tool_calls = tool_calls_from_message(response)
        while tool_calls and tool_call_count < max_tool_calls:
            executed_this_pass = 0
            for tool_call_obj in tool_calls:
                if not is_json_dict(tool_call_obj):
                    call_id = "unknown"
                    tool_call_count += 1
                    executed_this_pass += 1
                    err_msg = ToolMessage(
                        tool_call_id=call_id,
                        content="Error: malformed tool call payload (expected JSON object).",
                    )
                    messages.append(err_msg)
                    new_messages.append(err_msg)
                    continue
                tool_name_obj = tool_call_obj.get("name") or tool_call_obj.get("tool")
                tool_name = tool_name_obj if isinstance(tool_name_obj, str) else None
                call_id_obj = tool_call_obj.get("id", tool_name or "unknown")
                call_id = call_id_obj if isinstance(call_id_obj, str) else str(call_id_obj)
                if not isinstance(tool_name, str) or tool_name not in tool_map:
                    logger.warning(
                        "Agent '%s': unknown tool call '%s' (allowed: %s)",
                        node_name,
                        tool_name,
                        sorted(tool_map.keys()),
                    )
                    # Return error ToolMessage so LLM can self-correct
                    err_msg = ToolMessage(
                        tool_call_id=call_id,
                        content=(
                            f"Error: tool '{tool_name}' is not available. "
                            f"Available tools: {sorted(tool_map.keys())}"
                        ),
                    )
                    messages.append(err_msg)
                    new_messages.append(err_msg)
                    tool_call_count += 1
                    executed_this_pass += 1
                    continue
                # LangChain may omit ``args`` for a nullary tool.  Only that
                # canonical omission becomes an empty object; malformed data
                # never gets repaired into executable arguments.
                tool_args_raw = tool_call_obj.get("args", {})
                if not is_json_dict(tool_args_raw):
                    err_msg = ToolMessage(
                        tool_call_id=call_id,
                        content="Error: malformed tool call arguments (expected JSON object).",
                    )
                    messages.append(err_msg)
                    new_messages.append(err_msg)
                    tool_call_count += 1
                    executed_this_pass += 1
                    continue
                tool_args = tool_args_raw
                from contextunity.router.cortex.tool_gateway import (
                    ToolEffectPolicy,
                    ToolInvocationGateway,
                )
                from contextunity.router.langchain_boundaries import invoke_tool_arun
                from contextunity.router.modules.tools.secure import SecureTool

                selected_tool = tool_map[tool_name]
                capability_id = (
                    selected_tool.required_permission
                    if isinstance(selected_tool, SecureTool) and selected_tool.required_permission
                    else f"tool:{tool_name}"
                )
                policy = (
                    ToolEffectPolicy.read_only(
                        adapter_id=f"secure-tool:{tool_name}",
                        capability_id=capability_id,
                    )
                    if isinstance(selected_tool, SecureTool)
                    and selected_tool.effect_policy == "read_only"
                    else ToolEffectPolicy.unknown(
                        adapter_id=f"secure-tool:{tool_name}",
                        capability_id=capability_id,
                    )
                )
                outcome = await ToolInvocationGateway().invoke(
                    tool_name=tool_name,
                    policy=policy,
                    operation=lambda: invoke_tool_arun(selected_tool, tool_args, config=config),
                    callback_managed=True,
                )
                result = outcome.result
                tool_msg = ToolMessage(
                    tool_call_id=call_id,
                    content=str(result),
                )
                messages.append(tool_msg)
                new_messages.append(tool_msg)
                tool_call_count += 1
                executed_this_pass += 1
                if tool_call_count >= max_tool_calls:
                    break
            if executed_this_pass == 0:
                break
            if tool_call_count >= max_tool_calls:
                break
            response = await invoke_langchain_tool_bound_model(
                bound_model,
                messages,
                config=config,
                model_key=model_name,
                context=ModelInvocationContext.compiled_agent(
                    prompt_ref=prompt_ref if isinstance(prompt_ref, str) else None,
                ),
            )
            messages.append(response)
            new_messages.append(response)
            tool_calls = tool_calls_from_message(response)

        return {
            str(output_key): getattr(response, "content", response),
            "messages": new_messages,
        }

    return agent_executor


__all__ = ["make_agent_node"]
