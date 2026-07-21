"""Privacy-aware generation and state update construction for LLM nodes."""

from __future__ import annotations

from contextunity.core.types import is_object_dict
from langchain_core.runnables.config import RunnableConfig

from contextunity.router.core.exceptions import RouterLLMError
from contextunity.router.modules.models.invocation_gateway import ModelInvocationContext
from contextunity.router.modules.models.types import ModelError

from ...types import GraphState, StateUpdate
from .llm import (
    emit_brain_event,
    logger,
    with_conductor_dynamic,
)
from .llm_support import LLMNodeRuntime, PreparedRequest


async def invoke_model_and_build_result(
    runtime: LLMNodeRuntime,
    prepared: PreparedRequest,
    conductor_dynamic: dict[str, object] | None,
    state: GraphState,
    config: RunnableConfig,
) -> StateUpdate:
    """Invoke one prepared model request and preserve output/fail-path semantics."""
    node_name = runtime.node_name
    model_name = runtime.model_name
    nc = runtime.node_config
    state_output_key = runtime.state_output_key
    input_data_obj = prepared.input_data_obj
    llm = prepared.llm
    model_request = prepared.model_request
    _node_prompt_version = runtime.prompt_version
    node_retry_policy = runtime.retry_policy
    _emit_brain_event = emit_brain_event
    _with_conductor_dynamic = with_conductor_dynamic

    # ── Traced LLM call ──────────────────────────────────────────

    # All callback tracing (model name, prompt_version, tokens, cost)
    # is handled by model_telemetry() — the single entry point for
    # traced LLM invocations. Nodes never manage callbacks directly.
    # prompt_version is auto-resolved from state's project_config
    # when _node_prompt_version is None.
    from contextunity.router.cortex.compiler.node_executors.llm_invocation import (
        generate_with_node_privacy,
    )

    try:
        response = await generate_with_node_privacy(
            llm,
            model_request,
            config,
            invocation_context=ModelInvocationContext.graph_llm_node(),
            prompt_version=_node_prompt_version,
            node_name=node_name,
            state=state,
            fallback_model_name=model_name,
            retry_policy=node_retry_policy,
        )
    except Exception as e:
        # Boundary conversion: ModelError and provider SDK errors → RouterLLMError.
        # Never swallow — always re-raise typed RouterLLMError.
        error_kind = "model_error" if isinstance(e, ModelError) else "unexpected_error"
        _emit_brain_event(
            "llm_error",
            node_name,
            {
                "model": model_name,
                "error": error_kind,
            },
        )
        # Provider messages can echo prompts, responses, or credentials. Log only
        # the stable classification and exception type, and suppress the raw cause
        # when crossing into the Router domain exception.
        logger.error(
            "Node '%s' LLM %s (model=%s, exception_type=%s)",
            node_name,
            error_kind,
            model_name,
            type(e).__name__,
        )
        raise RouterLLMError(
            message=f"Node '{node_name}' LLM {error_kind} ({model_name})",
            node_name=node_name,
            model=model_name,
        ) from None

    # Extract text from ModelResponse
    content = response.text

    # output_format: "json" → parse LLM output as JSON dict.
    # Data passthrough: merge upstream input with parsed LLM output.
    # This way data flows forward through the pipeline — each node
    # enriches it. Condition routing reads verdict keys (e.g. "valid"),
    # downstream nodes read data keys (e.g. "rows").
    output_format = nc.output_format or "text"
    if output_format == "json":
        from contextunity.router.cortex.compiler.platform_tools.helpers.sql import extract_json

        parsed = extract_json(content)
        if parsed:
            # Merge: upstream data + LLM verdict (LLM keys win on collision).
            # Non-dict upstream (e.g. entry-node message lists) is preserved
            # under ``_upstream_input`` so JSON-only nodes do not drop context.
            if is_object_dict(input_data_obj):
                merged: dict[str, object] = {**input_data_obj, **parsed}
            else:
                merged = dict(parsed)
                if input_data_obj is not None:
                    merged["_upstream_input"] = input_data_obj
            logger.info(
                "LLM Node '%s': parsed JSON keys=%s -> state['%s']",
                node_name,
                list(parsed.keys()),
                state_output_key,
            )
            parsed_result: StateUpdate = {
                state_output_key: merged,
                "intermediate_results": {node_name: parsed},
                "_last_node": node_name,
            }
            from contextunity.router.cortex.memory.auto_extract import (
                maybe_schedule_auto_extract_on_user_turn,
            )

            maybe_schedule_auto_extract_on_user_turn(state=state)
            return _with_conductor_dynamic(parsed_result, conductor_dynamic)
        # JSON parse failed — preserve upstream data, pass raw text alongside.
        logger.info(
            "LLM Node '%s': JSON parse failed, passing raw text (%d chars)",
            node_name,
            len(content),
        )
        if is_object_dict(input_data_obj):
            fallback = {**input_data_obj, "_raw_output": content}
            fallback_result: StateUpdate = {
                state_output_key: fallback,
                "intermediate_results": {node_name: content},
                "_last_node": node_name,
            }
            from contextunity.router.cortex.memory.auto_extract import (
                maybe_schedule_auto_extract_on_user_turn,
            )

            maybe_schedule_auto_extract_on_user_turn(state=state)
            return _with_conductor_dynamic(fallback_result, conductor_dynamic)

    text_result: StateUpdate = {
        state_output_key: content,
        "intermediate_results": {node_name: content},
        "_last_node": node_name,
    }
    from contextunity.router.cortex.memory.auto_extract import (
        maybe_schedule_auto_extract_on_user_turn,
    )

    maybe_schedule_auto_extract_on_user_turn(state=state)
    return _with_conductor_dynamic(text_result, conductor_dynamic)


__all__ = ["invoke_model_and_build_result"]
