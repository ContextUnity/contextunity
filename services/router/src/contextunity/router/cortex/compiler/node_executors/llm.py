"""LLM Node Executor for the Graph Compiler.

Creates a LangGraph node function that invokes model_registry.create_llm()
for real LLM calls. Reads/writes from state keys specified in manifest config.
"""

from __future__ import annotations

from typing import Any

from contextunity.core import ContextToken, get_contextunit_logger
from contextunity.core.exceptions import LLMExecutionError, ModelError
from langchain_core.callbacks import dispatch_custom_event

from ...compiler.state_routing import read_state_input
from ...compiler.types import CompilerNodeSpec, ProjectManifest
from ...events import BrainEvent, BrainEventPayload, BrainEventType
from ...types import GraphState, NodeFunc, StateUpdate

logger = get_contextunit_logger(__name__)


def _emit_brain_event(event_type: BrainEventType, node_name: str, data: BrainEventPayload) -> None:
    """Emit a BrainEvent; silently swallow if no callback manager is active."""
    try:
        dispatch_custom_event(
            "brain_event",
            {"event": BrainEvent(type=event_type, node=node_name, data=data)},
        )
    except RuntimeError:
        pass


def _get_model_registry():
    """Lazy import to avoid circular dependencies at module level."""
    from contextunity.router.modules.models.registry.main import model_registry

    return model_registry


def make_llm_node(node_spec: CompilerNodeSpec, manifest_config: ProjectManifest) -> NodeFunc:
    """Create a real LangGraph node for LLM invocation.

    Uses model_registry.create_llm() to call a language model.

    Executor-level keys (``state_input_key``, ``state_output_key``,
    ``output_format``, ``output_mode``, ``tool_config``) are consumed
    by the executor. Everything else from ``node_config`` is forwarded
    to the LLM provider as ``provider_config`` on :class:`ModelRequest`.
    Each provider validates accepted keys via its own Pydantic model
    (see ``modules/models/llm/types.py``).
    """
    node_name = node_spec.get("name", "unnamed_llm")
    model_name = node_spec.get("model", "")
    model_secret_ref = node_spec.get("model_secret_ref")
    node_config = node_spec.get("config", {})

    # Mode dispatch: explicit execution mode set at node level.
    #   "sql_visualizer" — SQL-specific visualization (report + table + chart components)
    #   "parallel"       — generic parallel sub-prompt execution (stub, not yet implemented)
    #   None / absent    — standard single-call LLM
    mode = node_spec.get("mode")

    if mode == "sql_visualizer":
        from contextunity.router.cortex.compiler.platform_tools.sql_visualizer import (
            make_visualizer_node,
        )

        inner_config = manifest_config.get("config", manifest_config)
        prompt = inner_config.get(f"{node_name}_prompt")
        sub_prompts = inner_config.get(f"{node_name}_sub_prompts")
        return make_visualizer_node(
            visualizer_prompt=str(prompt) if prompt else None,
            visualizer_sub_prompts=sub_prompts if isinstance(sub_prompts, dict) else None,
            default_model_key=model_name or None,
            shield_key_name=f"{node_name}/model_secret_ref" if model_secret_ref else None,
        )

    if mode == "parallel":
        raise NotImplementedError(
            f"Node '{node_name}': mode='parallel' is reserved for future "
            "generic parallel sub-prompt execution. Use 'sql_visualizer' for "
            "SQL analytics visualization."
        )

    state_input_key = node_config.get("state_input_key", "messages")
    state_output_key = node_config.get("state_output_key", "final_output")

    # Keys consumed by the executor — everything else goes to the provider.
    _EXECUTOR_KEYS = {
        "state_input_key",
        "state_output_key",
        "state_input_fields",
        "output_mode",
        "output_format",
        "tool_config",
        "default_model",
        "default_model_secret_ref",
        "data_sources",
        "model",
        "prompt_ref",
        "retry",
        "prompt_version",
    }
    provider_config = {k: v for k, v in node_config.items() if k not in _EXECUTOR_KEYS}

    # Resolve per-node retry policy (3rd tier: node_config overrides global/per-type).
    node_retry_policy = None
    retry_raw = node_config.get("retry")
    if isinstance(retry_raw, dict):
        from contextunity.core.manifest.router import RetryPolicy

        try:
            node_retry_policy = RetryPolicy(**retry_raw)
        except Exception as exc:
            logger.warning(
                "Node '%s': invalid retry config %r, ignoring: %s", node_name, retry_raw, exc
            )

    # Pre-compute Shield key path if model_secret_ref is declared.
    # Matches SecureNode scope pattern: {node_name}/model_secret_ref
    _shield_key_name = f"{node_name}/model_secret_ref" if model_secret_ref else None

    # Resolve static prompt_version from manifest for this node.
    _node_prompt_version: str | None = node_config.get("prompt_version")

    from langchain_core.runnables.config import RunnableConfig

    async def llm_executor(state: GraphState, config: RunnableConfig) -> StateUpdate:
        logger.debug("Executing LLM Node: %s (model: %s)", node_name, model_name)

        # Resolve tenant_id from ContextToken (SPOT: Token is Single Point of Truth).
        # SecureNode has already attenuated the token with exact Shield scopes,
        # so create_llm can auto-infer shield_key_name from token.permissions.
        # Token is injected into state by secure_node (capability stripping boundary)
        ctx_token: ContextToken = state["__token__"]
        tenant_id = ""
        if ctx_token.allowed_tenants:
            tenant_id = ctx_token.allowed_tenants[0]

        logger.debug(
            "LLM Node '%s': tenant_id=%s",
            node_name,
            tenant_id,
        )

        try:
            registry = _get_model_registry()
            create_kwargs: dict[str, Any] = {}
            if tenant_id:
                create_kwargs["tenant_id"] = tenant_id

            # shield_key_name is auto-inferred from attenuated token permissions
            # in create_llm (lines 80-98 of registry/main.py)
            llm = registry.create_llm(model_name, config=None, **create_kwargs)
        except Exception as exc:
            logger.error_exc("Node '%s' failed to create LLM '%s'", node_name, model_name)
            raise LLMExecutionError(
                message=f"Node '{node_name}' failed to create LLM '{model_name}': {exc}",
                node_name=node_name,
                model=model_name,
            ) from exc

        # Resolve prompt from config.
        # _resolve_prompt_refs writes prompt text to entry["config"]["{node_name}_prompt"],
        # which arrives here wrapped as manifest_config = {"config": {"{node_name}_prompt": text, ...}}
        system_prompt = None
        if node_spec.get("prompt_ref"):
            inner_config = manifest_config.get("config", manifest_config)
            system_prompt = inner_config.get(f"{node_name}_prompt")

        # Read input from state (resolves dynamic → top-level → default)
        input_data = read_state_input(state, state_input_key, default=[])

        # Build ModelRequest from state messages
        from contextunity.router.modules.models.types import ModelPart, ModelRequest, TextPart

        parts: list[ModelPart] = []

        if isinstance(input_data, list):
            # Entry node: input_data is messages list
            for msg in input_data:
                role = msg.get("role", "user") if isinstance(msg, dict) else "user"
                content = msg.get("content", "") if isinstance(msg, dict) else str(msg)
                if role == "system":
                    system_prompt = f"{system_prompt}\n\n{content}" if system_prompt else content
                else:
                    if content:
                        parts.append(TextPart(text=content))
        elif isinstance(input_data, dict):
            # Downstream node: input_data is the direct predecessor's output
            # (final_output by default) or intermediate_results if explicitly
            # configured. User question is always prepended for LLM context.
            import json

            # Prepend user's original question for context
            user_messages = state.get("messages", [])
            for msg in user_messages:
                if isinstance(msg, dict) and msg.get("role") == "user":
                    user_content = msg.get("content", "")
                    if user_content:
                        parts.append(TextPart(text=f"User question: {user_content}"))
                        break

            if state_input_key == "intermediate_results":
                # Format accumulated pipeline results with labels
                sections: list[str] = []
                for key, value in input_data.items():
                    try:
                        val_str = json.dumps(value, ensure_ascii=False, default=str)
                    except (TypeError, ValueError):
                        val_str = str(value)
                    sections.append(f"--- {key} ---\n{val_str}")
                if sections:
                    parts.append(TextPart(text="\n\n".join(sections)))
            else:
                try:
                    parts.append(
                        TextPart(
                            text=json.dumps(input_data, ensure_ascii=False, default=str),
                        )
                    )
                except (TypeError, ValueError):
                    parts.append(TextPart(text=str(input_data)))
        elif isinstance(input_data, str):
            parts.append(TextPart(text=input_data))
        else:
            parts.append(TextPart(text=str(input_data)))

        if not parts:
            parts.append(TextPart(text=""))

        # PII anonymization is handled by secure_node wrapper — state
        # arrives with messages already anonymized.

        model_request = ModelRequest(
            parts=parts,
            system=system_prompt,
            provider_config=provider_config,
        )

        # ── Traced LLM call ──────────────────────────────────────────
        # All callback tracing (model name, prompt_version, tokens, cost)
        # is handled by model_telemetry() — the single entry point for
        # traced LLM invocations. Nodes never manage callbacks directly.
        # prompt_version is auto-resolved from state's project_config
        # when _node_prompt_version is None.
        from contextunity.router.cortex.compiler.node_executors.telemetry import (
            model_telemetry,
        )

        try:
            response = await model_telemetry(
                llm,
                model_request,
                config,
                prompt_version=_node_prompt_version,
                node_name=node_name,
                state=state,
                fallback_model_name=model_name,
                retry_policy=node_retry_policy,
            )
        except (ModelError, Exception) as e:
            error_kind = "model_error" if isinstance(e, ModelError) else "unexpected_error"
            _emit_brain_event(
                "llm_error",
                node_name,
                {
                    "model": model_name,
                    "error": error_kind,
                },
            )
            # Build cause chain — ContextUnitFormatter strips exc_info in plain text mode,
            # so we must inline the real underlying error into the message.
            cause_parts = [f"{type(e).__name__}: {e}"]
            cause = e.__cause__
            while cause:
                cause_parts.append(f"  caused by {type(cause).__name__}: {cause}")
                cause = cause.__cause__
            cause_chain = "\n".join(cause_parts)
            logger.error(
                "Node '%s' LLM %s (model=%s):\n%s",
                node_name,
                error_kind,
                model_name,
                cause_chain,
            )
            raise LLMExecutionError(
                message=f"Node '{node_name}' LLM {error_kind} ({model_name}): {e}",
                node_name=node_name,
                model=model_name,
            ) from e

        # Extract text from ModelResponse
        content = response.text

        # output_format: "json" → parse LLM output as JSON dict.
        # Data passthrough: merge upstream input with parsed LLM output.
        # This way data flows forward through the pipeline — each node
        # enriches it. Condition routing reads verdict keys (e.g. "valid"),
        # downstream nodes read data keys (e.g. "rows").
        output_format = node_config.get("output_format", "text")
        if output_format == "json":
            from contextunity.router.cortex.compiler.platform_tools.helpers.sql import extract_json

            parsed = extract_json(content)
            if parsed and isinstance(parsed, dict):
                # Merge: upstream data + LLM verdict (LLM keys win on collision)
                merged = {**input_data, **parsed} if isinstance(input_data, dict) else parsed
                logger.info(
                    "LLM Node '%s': parsed JSON keys=%s -> state['%s']",
                    node_name,
                    list(parsed.keys()),
                    state_output_key,
                )
                return {
                    state_output_key: merged,
                    "intermediate_results": {node_name: parsed},
                    "_last_node": node_name,
                }
            # JSON parse failed — preserve upstream data, pass raw text alongside.
            logger.info(
                "LLM Node '%s': JSON parse failed, passing raw text (%d chars)",
                node_name,
                len(content),
            )
            if isinstance(input_data, dict):
                fallback = {**input_data, "_raw_output": content}
                return {
                    state_output_key: fallback,
                    "intermediate_results": {node_name: content},
                    "_last_node": node_name,
                }

        return {
            state_output_key: content,
            "intermediate_results": {node_name: content},
            "_last_node": node_name,
        }

    return llm_executor


__all__ = ["make_llm_node"]
