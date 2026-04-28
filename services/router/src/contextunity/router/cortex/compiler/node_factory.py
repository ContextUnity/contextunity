"""Node construction for compiled graphs."""

from __future__ import annotations

from typing import Any

from contextunity.core import get_contextunit_logger
from langchain_core.runnables.config import RunnableConfig

from contextunity.router.cortex.compiler.node_executors.agent import make_agent_node
from contextunity.router.cortex.compiler.node_executors.llm import make_llm_node
from contextunity.router.cortex.compiler.node_executors.platform import make_platform_node
from contextunity.router.cortex.compiler.topology import normalize_tool_ref, parse_binding

logger = get_contextunit_logger(__name__)


def _resolve_binding(
    node_type: str, node_spec: dict[str, Any], config: dict[str, Any]
) -> tuple[str, str]:
    binding_value = node_spec.get("tool_binding")
    if node_type != "tool" or not isinstance(binding_value, str) or not binding_value:
        return "", ""

    parsed_kind, parsed_name = parse_binding(binding_value)
    if parsed_kind == "platform":
        return "platform", parsed_name

    binding_name = parsed_name or binding_value
    resolved_tools = config.get("federated_tool_map", {})
    if isinstance(resolved_tools, dict):
        binding_name = str(resolved_tools.get(binding_name, binding_name))
    return "federated", binding_name


def _platform_required_scopes(tool_name: str) -> list[str]:
    from contextunity.router.cortex.compiler.node_executors.platform import (
        get_platform_required_scopes,
    )

    return get_platform_required_scopes(tool_name)


def _agent_execute_tools(node_spec: dict[str, Any], config: dict[str, Any]) -> list[str]:
    execute_tools = [
        normalize_tool_ref(tool_ref)
        for tool_ref in node_spec.get("tools", [])
        if isinstance(tool_ref, str)
    ]
    if node_spec.get("toolkits"):
        resolved_tools = config.get("federated_tool_map", {})
        if isinstance(resolved_tools, dict):
            for tool_name in resolved_tools.values():
                if isinstance(tool_name, str) and tool_name not in execute_tools:
                    execute_tools.append(tool_name)
    return execute_tools


def _make_visualizer_wrapper(inner_fn):
    async def viz_node(state: dict[str, Any], config: RunnableConfig) -> dict[str, Any]:
        return await inner_fn(state, config)

    return viz_node


def add_compiled_node(
    graph,
    node_spec: dict[str, Any],
    *,
    config: dict[str, Any],
    router_defaults: dict[str, Any],
    entry_nodes: set[str],
    json_required_nodes: set[str],
) -> None:
    """Resolve, secure-wrap, and add one manifest node to the graph."""
    from contextunity.core.exceptions import GraphBuilderError

    from contextunity.router.cortex.compiler.config_resolver import (
        resolve_model,
        resolve_model_secret_ref,
        resolve_node_config,
    )
    from contextunity.router.cortex.secure_node import make_secure_node

    name = node_spec.get("name")
    node_type = node_spec.get("type", "llm")
    logger.debug("Adding custom node: %s (type: %s)", name, node_type)

    resolved_config = resolve_node_config(node_spec, config, router_defaults)
    resolved_model = resolve_model(node_spec, config, router_defaults)
    resolved_secret_ref = resolve_model_secret_ref(node_spec, config, router_defaults)

    resolved_node_spec = dict(node_spec)
    resolved_node_spec["config"] = resolved_config

    if name not in entry_nodes and "state_input_key" not in resolved_config:
        resolved_config["state_input_key"] = "final_output"
    if name in json_required_nodes and "output_format" not in resolved_config:
        resolved_config["output_format"] = "json"
    if resolved_model:
        resolved_node_spec["model"] = resolved_model
    if resolved_secret_ref:
        resolved_node_spec["model_secret_ref"] = resolved_secret_ref

    binding_kind = ""
    binding_name = ""
    if node_type == "tool":
        binding_kind, binding_name = _resolve_binding(node_type, resolved_node_spec, config)
        if binding_kind and binding_name:
            resolved_node_spec["tool_binding"] = f"{binding_kind}:{binding_name}"
            resolved_node_spec["tool_name"] = binding_name
            resolved_node_spec["tool_kind"] = binding_kind

    model_ref = resolved_secret_ref
    pii = node_spec.get("pii_masking", False)
    is_injected_node = isinstance(name, str) and name.startswith("_")
    execute_tools = _agent_execute_tools(node_spec, config)
    if (
        not is_injected_node
        and node_type == "tool"
        and binding_kind == "federated"
        and isinstance(binding_name, str)
        and binding_name
        and binding_name not in execute_tools
    ):
        execute_tools.append(binding_name)

    if node_type == "agent":
        graph.add_node(
            name,
            make_secure_node(
                name,
                make_agent_node(resolved_node_spec, config),
                pii_masking=pii,
                model_secret_ref=model_ref,
                execute_tools=execute_tools or None,
            ),
        )
        return

    if node_type == "llm":
        _add_llm_node(
            graph,
            name,
            resolved_node_spec,
            config,
            pii=pii,
            model_ref=model_ref,
            resolved_model=resolved_model,
            execute_tools=execute_tools,
        )
        return

    if node_type == "tool":
        _add_tool_node(
            graph,
            name,
            resolved_node_spec,
            config,
            binding_kind=binding_kind,
            is_injected_node=is_injected_node,
            pii=pii,
            model_ref=model_ref,
            execute_tools=execute_tools,
        )
        return

    raise GraphBuilderError(
        message=f"Unsupported node type '{node_type}' on node '{name}'. "
        "Supported types: llm, agent, tool. Platform routing uses tool_binding."
    )


def _add_llm_node(
    graph,
    name: str,
    node_spec: dict[str, Any],
    config: dict[str, Any],
    *,
    pii: bool,
    model_ref: str | None,
    resolved_model: str | None,
    execute_tools: list[str],
) -> None:
    from contextunity.router.cortex.secure_node import make_secure_node

    inner_config = config.get("config", config)
    sub_prompts = inner_config.get(f"{name}_sub_prompts")
    single_prompt = inner_config.get(f"{name}_prompt")

    if not (sub_prompts and isinstance(sub_prompts, dict)):
        graph.add_node(
            name,
            make_secure_node(
                name,
                make_llm_node(node_spec, config),
                pii_masking=pii,
                model_secret_ref=model_ref,
                execute_tools=execute_tools or None,
            ),
        )
        return

    from contextunity.router.cortex.compiler.platform_tools.visualize import make_visualizer_node

    anonymize_tool = None
    deanonymize_tool = None
    if pii:
        from contextunity.router.modules.tools import ensure_privacy_tools, get_tool

        ensure_privacy_tools()
        anonymize_tool = get_tool("anonymize_text")
        deanonymize_tool = get_tool("deanonymize_text")

    shield_key = f"{name}/model_secret_ref" if model_ref else None
    raw_viz = make_visualizer_node(
        visualizer_prompt=single_prompt,
        visualizer_sub_prompts=sub_prompts,
        default_model_key=resolved_model,
        shield_key_name=shield_key,
        pii_masking=pii,
        anonymize_tool=anonymize_tool,
        deanonymize_tool=deanonymize_tool,
    )
    graph.add_node(
        name,
        make_secure_node(
            name,
            _make_visualizer_wrapper(raw_viz),
            pii_masking=pii,
            model_secret_ref=model_ref,
            execute_tools=execute_tools or None,
        ),
    )


def _add_tool_node(
    graph,
    name: str,
    node_spec: dict[str, Any],
    config: dict[str, Any],
    *,
    binding_kind: str,
    is_injected_node: bool,
    pii: bool,
    model_ref: str | None,
    execute_tools: list[str],
) -> None:
    from contextunity.router.cortex.secure_node import make_secure_node

    if binding_kind == "platform":
        platform_executor = make_platform_node(node_spec, config)
        if is_injected_node:
            graph.add_node(
                name,
                make_secure_node(
                    name,
                    platform_executor,
                    requires_llm=False,
                    pass_through_token=True,
                    inject_token_into_state=True,
                ),
            )
            return
        graph.add_node(
            name,
            make_secure_node(
                name,
                platform_executor,
                pii_masking=pii,
                model_secret_ref=model_ref,
                requires_llm=False,
                service_scopes=_platform_required_scopes(node_spec.get("tool_name", "")),
                inject_token_into_state=True,
            ),
        )
        return

    from contextunity.router.cortex.compiler.node_executors.federated import make_federated_node

    graph.add_node(
        name,
        make_secure_node(
            name,
            make_federated_node(node_spec, config),
            pii_masking=pii,
            model_secret_ref=model_ref,
            requires_llm=False,
            execute_tools=execute_tools or None,
        ),
    )


__all__ = ["add_compiled_node"]
