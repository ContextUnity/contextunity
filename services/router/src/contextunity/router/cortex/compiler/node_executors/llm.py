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


def make_llm_node(node_spec: dict, config: dict):
    """Create a real LangGraph node for LLM invocation.

    Uses model_registry.create_llm() to call a language model.

    Config keys (from node_spec.config):
        state_input_key: Which state key to read input from (default: 'messages')
        state_output_key: Where to write LLM output (default: 'final_output')
        temperature: LLM temperature (optional)
        max_tokens: Max output tokens (optional)
        response_format: 'json' for structured output (optional)
    """
    node_name = node_spec.get("name", "unnamed_llm")
    model_name = node_spec.get("model", "")
    prompt_ref = node_spec.get("prompt_ref")
    node_config = node_spec.get("config", {})

    state_input_key = node_config.get("state_input_key", "messages")
    state_output_key = node_config.get("state_output_key", "final_output")

    async def llm_executor(state: dict[str, Any]) -> dict[str, Any]:
        logger.info("Executing LLM Node: %s (model: %s)", node_name, model_name)

        try:
            registry = _get_model_registry()
            llm = registry.create_llm(model_name, config=None)
        except Exception as e:
            raise LLMExecutionError(
                message=f"Node '{node_name}' failed to create LLM '{model_name}'",
                node_name=node_name,
                model=model_name,
            ) from e

        # Resolve prompt from config via prompt_ref
        system_prompt = None
        if prompt_ref:
            system_prompt = config.get(f"{prompt_ref}_prompt")

        # Read input from state
        input_data = state.get(state_input_key, [])

        # Build messages for LLM
        messages = []
        if system_prompt:
            messages.append({"role": "system", "content": system_prompt})

        if isinstance(input_data, list):
            messages.extend(input_data)
        elif isinstance(input_data, str):
            messages.append({"role": "user", "content": input_data})
        else:
            messages.append({"role": "user", "content": str(input_data)})

        # Phase 1.4: Emit llm_start event
        try:
            dispatch_custom_event(
                "brain_event",
                {
                    "event": BrainEvent(
                        type="llm_start",
                        node=node_name,
                        data={"model": model_name},
                    )
                },
            )
        except RuntimeError:
            pass

        try:
            response = await llm.ainvoke(messages)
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
            raise LLMExecutionError(
                message=f"Node '{node_name}' LLM invocation failed",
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
            raise LLMExecutionError(
                message=f"Node '{node_name}' unexpected LLM error",
                node_name=node_name,
                model=model_name,
            ) from e

        # Phase 1.4: Emit llm_end event
        try:
            dispatch_custom_event(
                "brain_event",
                {
                    "event": BrainEvent(
                        type="llm_end",
                        node=node_name,
                        data={"model": model_name},
                    )
                },
            )
        except RuntimeError:
            pass

        # Extract content from response
        content = getattr(response, "content", str(response))

        return {state_output_key: content}

    return llm_executor


__all__ = ["make_llm_node"]
