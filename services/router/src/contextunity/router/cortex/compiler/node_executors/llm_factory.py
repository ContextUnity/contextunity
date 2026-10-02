"""Compile manifest LLM nodes into typed runtime executors."""

from __future__ import annotations

from typing import TYPE_CHECKING

from contextunity.core.types import is_object_dict
from pydantic import ValidationError

from ...compiler.node_config import NodeConfig
from ...compiler.types import CompilerNodeSpec, ProjectManifest
from ...types import GraphState, NodeFunc, StateUpdate
from .llm_support import LLMNodeRuntime

if TYPE_CHECKING:
    from .llm import LLMNodeRuntimePorts


def make_llm_node(
    node_spec: CompilerNodeSpec,
    manifest_config: ProjectManifest,
    *,
    ports: LLMNodeRuntimePorts | None = None,
) -> NodeFunc:
    """Create a LangGraph node for LLM invocation with persona and privacy.

    Mode dispatch:
    - ``"sql_visualizer"`` — delegates to the SQL visualization sub-graph.
    - ``"parallel"`` — reserved (raises ``NotImplementedError``).
    - ``None`` / absent — standard single-call LLM with persona resolution.

    Persona resolution cascade:
    ``node_spec["persona"]`` → ``node_config.persona`` →
    ``manifest_config["persona"]`` → ``DEFAULT_PERSONA``.

    The returned closure builds a ``ModelRequest``, invokes the LLM
    through ``generate_with_node_privacy`` (which handles PII masking
    and callback tracing), and routes output to the configured state key.

    Args:
        node_spec: Compiled node specification (model, mode, persona, config).
        manifest_config: Full project manifest for prompt and config lookup.
        ports: Optional runtime dependencies for model invocation; omitted
            values use the module's default ports.

    Returns:
        Async ``NodeFunc`` closure for LangGraph registration.

    Raises:
        RouterLLMError: If the LLM cannot be created or generation fails.
        NotImplementedError: If ``mode='parallel'`` is requested.
    """
    from . import llm as llm_facade

    _string_object_dict = llm_facade.string_object_dict
    logger = llm_facade.logger
    runtime_ports = ports or llm_facade.default_llm_node_runtime_ports()

    node_name = node_spec.get("name", "unnamed_llm")
    model_name = node_spec.get("model", "")
    model_secret_ref = node_spec.get("model_secret_ref")
    _raw_cfg = node_spec.get("config")
    _cfg_dict = _string_object_dict(_raw_cfg)
    nc = NodeConfig.model_validate(_cfg_dict)

    # Mode dispatch: explicit execution mode set at node level.
    #   "sql_visualizer" — SQL-specific visualization (report + table + chart components)
    #   "parallel"       — generic parallel sub-prompt execution (stub, not yet implemented)
    #   None / absent    — standard single-call LLM
    mode = node_spec.get("mode")

    if mode == "sql_visualizer":
        from contextunity.router.cortex.compiler.node_executors.llm_invocation import (
            invoke_messages_with_node_privacy,
        )
        from contextunity.router.cortex.compiler.platform_tools.sql_visualizer import (
            make_visualizer_node,
        )

        inner_config = manifest_config.get("config", manifest_config)
        prompt = inner_config.get(f"{node_name}_prompt")
        sub_raw = inner_config.get(f"{node_name}_sub_prompts")
        visualizer_sub: dict[str, str] | None = None
        if is_object_dict(sub_raw):
            visualizer_sub = {
                str(key): str(value) for key, value in sub_raw.items() if isinstance(value, str)
            }
        return make_visualizer_node(
            node_name=node_name,
            visualizer_prompt=str(prompt) if prompt else None,
            visualizer_sub_prompts=visualizer_sub,
            default_model_key=model_name or None,
            shield_key_name=f"{node_name}/model_secret_ref" if model_secret_ref else None,
            invoke_model_fn=invoke_messages_with_node_privacy,
        )

    if mode == "parallel":
        raise NotImplementedError(
            (
                f"Node '{node_name}': mode='parallel' is reserved for future "
                "generic parallel sub-prompt execution. Use 'sql_visualizer' for "
                "SQL analytics visualization."
            )
        )

    state_input_key = nc.state_input_key or "messages"
    state_output_key = nc.state_output_key or "final_output"

    # Resolve per-node retry policy (3rd tier: node_config overrides global/per-type).
    node_retry_policy = None
    retry_raw = nc.retry
    if is_object_dict(retry_raw):
        from contextunity.core.manifest.router import RetryPolicy

        try:
            node_retry_policy = RetryPolicy.model_validate(retry_raw)
        except ValidationError as exc:
            logger.warning(
                "Node '%s': invalid retry config %r, ignoring: %s",
                node_name,
                retry_raw,
                str(exc),
            )

    # Pre-compute Shield key path if model_secret_ref is declared.
    # Matches SecureNode scope pattern: {node_name}/model_secret_ref
    _shield_key_name = f"{node_name}/model_secret_ref" if model_secret_ref else None

    # Resolve static prompt_version from manifest for this node.
    _node_prompt_version: str | None = nc.prompt_version

    runtime = LLMNodeRuntime(
        node_spec=node_spec,
        manifest_config=manifest_config,
        node_name=node_name,
        model_name=model_name,
        node_config=nc,
        state_input_key=state_input_key,
        state_output_key=state_output_key,
        retry_policy=node_retry_policy,
        prompt_version=_node_prompt_version,
        ports=runtime_ports,
    )

    from langchain_core.runnables.config import RunnableConfig

    from .llm_execution import execute_llm

    async def llm_executor(state: GraphState, config: RunnableConfig) -> StateUpdate:
        """Execute a single LLM call with persona, privacy, and tracing.

        Reads input from ``state_input_key``, resolves persona and system
        prompt, builds a ``ModelRequest``, invokes the model through the
        privacy-aware generation path, and writes output to
        ``state_output_key`` and ``intermediate_results``.

        Args:
            state: Graph execution state (must include ``__token__``).
            config: LangGraph runnable config with callback handlers.

        Returns:
            State update with generated content and ``_last_node`` marker.

        Raises:
            RouterLLMError: On model creation failure or generation error.
        """
        return await execute_llm(runtime, state, config)

    return llm_executor


__all__ = ["make_llm_node"]
