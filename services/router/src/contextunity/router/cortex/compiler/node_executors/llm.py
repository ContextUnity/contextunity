"""LLM Node Executor for the Graph Compiler.

Creates a LangGraph node function that invokes model_registry.create_llm()
for real LLM calls. Reads/writes from state keys specified in manifest config.
"""

from __future__ import annotations

from typing import Any

from contextunity.core import get_contextunit_logger
from contextunity.core.exceptions import LLMExecutionError, ModelError
from langchain_core.callbacks import dispatch_custom_event

from contextunity.router.cortex.events import BrainEvent

logger = get_contextunit_logger(__name__)


def _get_model_registry():
    """Lazy import to avoid circular dependencies at module level."""
    from contextunity.router.modules.models.registry.main import model_registry

    return model_registry


def make_llm_node(node_spec: dict, manifest_config: dict):
    """Create a real LangGraph node for LLM invocation.

    Uses model_registry.create_llm() to call a language model.

    Config keys (from node_spec.config):
        state_input_key: Which state key to read input from (default: 'messages')
        state_output_key: Where to write LLM output (default: 'final_output')
        temperature: LLM temperature (optional)
        max_tokens: Max output tokens (optional)
        output_format: Output parsing — 'text' (default) or 'json'
    """
    node_name = node_spec.get("name", "unnamed_llm")
    model_name = node_spec.get("model", "")
    prompt_ref = node_spec.get("prompt_ref")
    prompt_version = node_spec.get("prompt_version")
    model_secret_ref = node_spec.get("model_secret_ref")
    node_config = node_spec.get("config", {})

    state_input_key = node_config.get("state_input_key", "messages")
    state_output_key = node_config.get("state_output_key", "final_output")

    # Pre-compute Shield key path if model_secret_ref is declared.
    # Matches SecureNode scope pattern: {node_name}/model_secret_ref
    _shield_key_name = f"{node_name}/model_secret_ref" if model_secret_ref else None

    from langchain_core.runnables.config import RunnableConfig

    async def llm_executor(state: dict[str, Any], config: RunnableConfig) -> dict[str, Any]:
        logger.debug("Executing LLM Node: %s (model: %s)", node_name, model_name)

        # Resolve tenant_id from ContextToken (SPOT: Token is Single Point of Truth).
        # SecureNode has already attenuated the token with exact Shield scopes,
        # so create_llm can auto-infer shield_key_name from token.permissions.
        from contextunity.router.core.context import get_current_access_token

        tenant_id = ""
        ctx_token = get_current_access_token()
        if ctx_token and ctx_token.allowed_tenants:
            tenant_id = ctx_token.allowed_tenants[0]

        logger.debug(
            "LLM Node '%s': tenant_id=%s (from_token=%s)",
            node_name,
            tenant_id,
            bool(ctx_token),
        )

        try:
            registry = _get_model_registry()
            create_kwargs: dict[str, Any] = {}
            if tenant_id:
                create_kwargs["tenant_id"] = tenant_id
            # shield_key_name is auto-inferred from attenuated token permissions
            # in create_llm (lines 80-98 of registry/main.py)
            llm = registry.create_llm(model_name, config=None, **create_kwargs)
        except Exception as e:
            logger.exception("Node '%s' failed to create LLM '%s'", node_name, model_name)
            raise LLMExecutionError(
                message=f"Node '{node_name}' failed to create LLM '{model_name}': {e}",
                node_name=node_name,
                model=model_name,
            ) from e

        # Resolve prompt from config.
        # _resolve_prompt_refs writes prompt text to entry["config"]["{node_name}_prompt"],
        # which arrives here wrapped as manifest_config = {"config": {"{node_name}_prompt": text, ...}}
        system_prompt = None
        if prompt_ref:
            inner_config = manifest_config.get("config", manifest_config)
            system_prompt = inner_config.get(f"{node_name}_prompt")

        # Read input from state
        input_data = state.get(state_input_key, [])

        # Build ModelRequest from state messages
        from contextunity.router.modules.models.types import ModelRequest, TextPart

        parts: list[TextPart] = []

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

        pii_masking = node_spec.get("pii_masking", False)

        metadata = state.get("metadata") or {}
        session_id = metadata.get("session_id", "")
        if pii_masking and not session_id:
            import uuid

            session_id = f"pii-{uuid.uuid4().hex[:12]}"

        anonymize_tool = None
        deanonymize_tool = None
        if pii_masking:
            from contextunity.router.modules.tools import ensure_privacy_tools, get_tool

            ensure_privacy_tools()
            anonymize_tool = get_tool("anonymize_text")
            deanonymize_tool = get_tool("deanonymize_text")
            if not anonymize_tool or not deanonymize_tool:
                logger.warning(
                    "LLM_NODE %s: pii_masking=True but tools unavailable "
                    "(anonymize=%s, deanonymize=%s)",
                    node_name,
                    anonymize_tool,
                    deanonymize_tool,
                )
            else:
                logger.info(
                    "LLM_NODE %s: PII tools resolved (session=%s)",
                    node_name,
                    session_id[:16],
                )

        from contextunity.router.cortex.utils.pii import PiiSession

        async with PiiSession(
            sub_steps=[],
            session_id=session_id,
            anonymize_tool=anonymize_tool,
            deanonymize_tool=deanonymize_tool,
            config=config,
        ) as pii:
            if system_prompt:
                system_prompt = await pii.hide(system_prompt)

            anonymized_parts = []
            for part in parts:
                if hasattr(part, "text"):
                    anonymized_text = await pii.hide(part.text)
                    anonymized_parts.append(TextPart(text=anonymized_text))
                else:
                    anonymized_parts.append(part)
            parts = anonymized_parts

            # Rebuild prompt_text for tracing AFTER anonymization so we see what LLM sees
            prompt_text = ""
            if system_prompt:
                prompt_text += f"System: {system_prompt}\n\n"
            for p in parts:
                if hasattr(p, "text"):
                    prompt_text += p.text + "\n"

            model_request = ModelRequest(
                parts=parts,
                system=system_prompt,
                temperature=node_config.get("temperature"),
                max_output_tokens=node_config.get("max_tokens"),
            )

            # Phase 1.4: Emit llm_start event
            try:
                dispatch_custom_event(
                    "brain_event",
                    {
                        "event": BrainEvent(
                            type="llm_start",
                            node=node_name,
                            data={
                                "model": model_name,
                                "args": prompt_text.strip(),
                                "prompt_version": prompt_version,
                            },
                        )
                    },
                )
            except RuntimeError:
                pass

            try:
                response = await llm.generate(model_request)
            except ModelError as e:
                # Phase 1.4: Emit llm_error event
                try:
                    dispatch_custom_event(
                        "brain_event",
                        {
                            "event": BrainEvent(
                                type="llm_error",
                                node=node_name,
                                data={"model": model_name, "error": "model_error"},
                            )
                        },
                    )
                except RuntimeError:
                    pass
                logger.exception(
                    "Node '%s' LLM invocation failed (model=%s)", node_name, model_name
                )
                raise LLMExecutionError(
                    message=f"Node '{node_name}' LLM invocation failed: {e}",
                    node_name=node_name,
                    model=model_name,
                ) from e
            except Exception as e:
                # Phase 1.4: Emit llm_error event
                try:
                    dispatch_custom_event(
                        "brain_event",
                        {
                            "event": BrainEvent(
                                type="llm_error",
                                node=node_name,
                                data={"model": model_name, "error": "unexpected_error"},
                            )
                        },
                    )
                except RuntimeError:
                    pass
                logger.exception("Node '%s' unexpected LLM error (model=%s)", node_name, model_name)
                raise LLMExecutionError(
                    message=f"Node '{node_name}' unexpected LLM error: {e}",
                    node_name=node_name,
                    model=model_name,
                ) from e

            # Extract text from ModelResponse
            content = response.text

            # Deanonymize before parsing
            content = await pii.reveal(content)

            # Phase 1.4: Emit llm_end event with usage data
            usage_data: dict[str, str | int | float] = {"model": model_name, "result": content}
            if response.usage:
                usage_data["input_tokens"] = response.usage.input_tokens or 0
                usage_data["output_tokens"] = response.usage.output_tokens or 0
                usage_data["total_cost"] = response.usage.total_cost or 0.0
            else:
                usage_data["input_tokens"] = max(1, len(prompt_text) // 4)
                usage_data["output_tokens"] = max(1, len(content) // 4)
                usage_data["total_cost"] = 0.0
                usage_data["estimated"] = True
            try:
                dispatch_custom_event(
                    "brain_event",
                    {
                        "event": BrainEvent(
                            type="llm_end",
                            node=node_name,
                            data=usage_data,
                        )
                    },
                )
            except RuntimeError:
                pass

        # output_format: "json" → parse LLM output as JSON dict.
        # Data passthrough: merge upstream input with parsed LLM output.
        # This way data flows forward through the pipeline — each node
        # enriches it. Condition routing reads verdict keys (e.g. "valid"),
        # downstream nodes read data keys (e.g. "rows").
        output_format = node_config.get("output_format", "text")
        if output_format == "json":
            from contextunity.router.cortex.compiler.platform_tools.sql.helpers import extract_json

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
