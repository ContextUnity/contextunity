"""Final generation step (pure function).
This keeps the direct-mode graph free of registry registration side effects.
"""

from __future__ import annotations

import logging
import math
import re
from collections.abc import Awaitable, Callable, Sequence
from typing import ClassVar, Literal, Protocol, cast

from contextunity.core import get_contextunit_logger
from contextunity.core.narrowing import as_str
from contextunity.core.types import is_object_dict, is_object_list
from langchain_core.messages import AIMessage, BaseMessage, HumanMessage, SystemMessage
from pydantic import BaseModel, ConfigDict, Field
from typing_extensions import override

from contextunity.router.cortex.compiler.platform_tools.prompts import NO_RESULTS_RESPONSE
from contextunity.router.cortex.config_resolution import get_node_manifest_config
from contextunity.router.cortex.types import GraphState, StateUpdate, extract_message_content
from contextunity.router.cortex.utils.messages import format_conversation_history
from contextunity.router.cortex.utils.pipeline import pipeline_log
from contextunity.router.modules.models import model_registry
from contextunity.router.modules.models.base import BaseLLM
from contextunity.router.modules.models.types import ModelPart, ModelRequest, TextPart

from .no_results import no_results_response

DEFAULT_GENERATE_PROMPT = """You are a helpful assistant. Use the provided sources to answer the user's question.

=== TEXT SOURCES ===
{context}

USER QUESTION:
{query}

Respond with only the answer text."""


class GenerateConfig(BaseModel, frozen=True):
    """Platform tool config for registry validation."""

    model_config: ClassVar[ConfigDict] = ConfigDict(extra="forbid")

    model: str | None = None
    temperature: float = Field(default=0.7, ge=0.0, le=2.0)
    max_tokens: int = Field(default=4000, ge=1, le=128000)
    allow_input_options: bool = False


logger = get_contextunit_logger(__name__)


def _dynamic_str(dyn: dict[str, object], key: str, *, default: str = "") -> str:
    return as_str(dyn.get(key, default), default=default)


def _format_context(docs: Sequence[object]) -> str:
    """Join retrieved document contents into a ``---``-delimited context block.

    Args:
        docs: Sequence of retrieved document representations.

    Returns:
        Concatenated context string, or empty string if no documents.
    """
    if not docs:
        return ""

    parts: list[str] = []
    for doc in docs:
        content = ""
        if is_object_dict(doc):
            content = str(doc.get("content") or "")
        elif hasattr(doc, "content"):
            content = str(getattr(doc, "content") or "")
        elif isinstance(doc, str):
            content = doc
        parts.append(f"---\n{content}")

    return "\n\n".join(parts)


def _build_rag_prompt(
    messages: Sequence[BaseMessage],
    retrieved_docs: Sequence[object],
    user_query: str,
    platform: str = "api",
    *,
    style_prompt: str = "",
    no_results_message: str = "",
    rag_system_prompt_override: str = "",
) -> list[BaseMessage]:
    """Build the prompt for generation with context.

    Args:
        messages: Conversation history
        retrieved_docs: Retrieved documents from storage providers or upstream nodes
        user_query: Current user query
        platform: Platform source (used for tracing only)
        style_prompt: Optional persona/style instructions
        no_results_message: Custom no-results message
        rag_system_prompt_override: Custom system prompt

    Returns:
        List of messages to send to the LLM
    """
    context = _format_context(retrieved_docs)

    if not context:
        override = no_results_message.strip()
        system_content = override if override else NO_RESULTS_RESPONSE
    else:
        tmpl = rag_system_prompt_override.strip() or DEFAULT_GENERATE_PROMPT
        system_content = tmpl.format(
            query=user_query,
            context=context,
        )

    if logger.isEnabledFor(logging.DEBUG):
        logger.info(
            "build_rag_prompt platform=%s has_context=%s style_len=%d system_preview=%r",
            platform,
            bool(context),
            len(style_prompt.strip()),
            (system_content or "")[:300],
        )

    system_content = (system_content or "").rstrip()
    style = style_prompt.strip()
    if style:
        system_content = f"{system_content}\n\n{style}"

    prompt_messages: list[BaseMessage] = [SystemMessage(content=system_content)]
    prompt_messages.extend(messages)

    return prompt_messages


def _last_nonempty_assistant_text(messages: list[BaseMessage]) -> str:
    """Scan messages in reverse for the last non-empty ``AIMessage`` content.

    Args:
        messages: Conversation history to scan.

    Returns:
        Stripped text of the last assistant message, or empty string.
    """
    for msg in reversed(messages or []):
        if not isinstance(msg, AIMessage):
            continue
        content = extract_message_content(msg)
        content = (content or "").strip()
        if content:
            return content
    return ""


async def _run_generation(
    model_instance: BaseLLM,
    request: ModelRequest,
    *,
    on_delta: Callable[[str], Awaitable[None]] | None = None,
) -> str:
    """Stream LLM output and accumulate into a complete response string.

    Handles ``text_delta``, ``final_text``, and ``error`` event types. A final
    value may append a missing suffix; a value that contradicts emitted deltas
    fails the run.

    Args:
        model_instance: Model with streaming capability.
        request: Prepared model request.

    Returns:
        Full generated text content.
    """
    from contextunity.router.modules.models.invocation_gateway import ModelInvocationContext
    from contextunity.router.modules.models.runtime_gateway import (
        create_runtime_model_invocation_gateway,
    )

    full_content = ""
    async for event in create_runtime_model_invocation_gateway().stream(
        model_instance,
        request,
        context=ModelInvocationContext.platform_generation(),
    ):
        event_type = getattr(event, "event_type", None)
        if event_type == "text_delta":
            delta_raw: object = getattr(event, "delta", "")
            delta = delta_raw if isinstance(delta_raw, str) else str(delta_raw)
            full_content += delta
            if on_delta is not None and delta:
                await on_delta(delta)
        elif event_type == "final_text":
            text_value_raw: object = getattr(event, "text", "")
            final_text = text_value_raw if isinstance(text_value_raw, str) else str(text_value_raw)
            if not full_content:
                full_content = final_text
                if on_delta is not None and final_text:
                    await on_delta(final_text)
            elif final_text.startswith(full_content):
                suffix = final_text[len(full_content) :]
                full_content = final_text
                if on_delta is not None and suffix:
                    await on_delta(suffix)
            elif final_text != full_content:
                raise RuntimeError("Final generation text contradicts emitted text deltas")
        elif event_type == "error":
            raise RuntimeError("Model invocation failed")

    return full_content


_MODEL_KEY = re.compile(r"[A-Za-z0-9][A-Za-z0-9._-]{0,99}/[A-Za-z0-9][A-Za-z0-9._:-]{0,199}\Z")
_MAX_SAFE_STRUCT_INTEGER = 2**53 - 1


def _normalize_max_tokens(value: object) -> int:
    """Accept exact integer values carried by native Python and protobuf Struct data."""
    if type(value) is int:
        normalized = value
    elif (
        type(value) is float
        and math.isfinite(value)
        and value.is_integer()
        and abs(value) <= _MAX_SAFE_STRUCT_INTEGER
    ):
        normalized = int(value)
    else:
        raise ValueError("dynamic.generation.max_tokens must be an integer from 1 to 128000")
    if not 1 <= normalized <= 128000:
        raise ValueError("dynamic.generation.max_tokens must be an integer from 1 to 128000")
    return normalized


def _trusted_input_options_enabled(state: GraphState) -> bool:
    node_spec = get_node_manifest_config(state, "generate")
    node_config = node_spec.get("config")
    if not is_object_dict(node_config):
        return False
    tool_config = node_config.get("tool_config")
    return is_object_dict(tool_config) and tool_config.get("allow_input_options") is True


def _generic_message_parts(messages_raw: object) -> list[ModelPart]:
    """Validate serialized chat inputs and convert them to provider-neutral text parts."""
    if not isinstance(messages_raw, Sequence) or isinstance(messages_raw, (str, bytes)):
        raise ValueError("messages must be a list")
    messages = cast(Sequence[object], messages_raw)
    parts: list[ModelPart] = []
    for message in messages:
        role: Literal["user", "assistant"] | None
        if isinstance(message, BaseMessage):
            if isinstance(message, HumanMessage):
                role = "user"
            elif isinstance(message, AIMessage):
                role = "assistant"
            else:
                role = None
            text = extract_message_content(message)
        elif is_object_dict(message):
            role_raw = message.get("role")
            if role_raw == "user":
                role = "user"
            elif role_raw == "assistant":
                role = "assistant"
            else:
                role = None
            content_raw = message.get("content")
            text = content_raw if isinstance(content_raw, str) else ""
        else:
            raise ValueError("message must be a chat message object")
        if role is None or not text:
            raise ValueError("messages may contain only non-empty user and assistant text")
        parts.append(TextPart(role=role, text=text))
    if not parts:
        raise ValueError("at least one chat message is required")
    return parts


def parse_generic_generation_input(
    state: GraphState,
) -> tuple[str, str, float, int, list[ModelPart]]:
    """Validate and normalize generic model settings and chat messages.

    Args:
        state: Graph state carrying the exact dynamic generation envelope and messages.

    Returns:
        The system prompt, model key, temperature, output token bound, and message parts.

    Raises:
        ValueError: If the envelope, configured values, or chat messages are invalid.
    """
    dynamic = state.get("dynamic", {})
    generation_raw = dynamic.get("generation") if is_object_dict(dynamic) else None
    if not is_object_dict(generation_raw):
        raise ValueError("dynamic.generation must be an object")
    if set(generation_raw) != {"system", "model", "temperature", "max_tokens"}:
        raise ValueError("dynamic.generation has an invalid shape")

    system = generation_raw.get("system")
    model = generation_raw.get("model")
    temperature_raw = generation_raw.get("temperature")
    max_tokens_raw = generation_raw.get("max_tokens")
    if not isinstance(system, str) or not system.strip() or len(system) > 20000:
        raise ValueError("dynamic.generation.system must be non-empty text up to 20000 characters")
    if not isinstance(model, str) or not _MODEL_KEY.fullmatch(model):
        raise ValueError("dynamic.generation.model must be a provider/model key")
    if type(temperature_raw) is int:
        temperature = float(temperature_raw)
    elif type(temperature_raw) is float:
        temperature = temperature_raw
    else:
        raise ValueError("dynamic.generation.temperature must be a number from 0 to 2")
    if not math.isfinite(temperature) or not 0.0 <= temperature <= 2.0:
        raise ValueError("dynamic.generation.temperature must be a number from 0 to 2")
    max_tokens = _normalize_max_tokens(max_tokens_raw)

    parts = _generic_message_parts(state.get("messages", []))
    return system, model, temperature, max_tokens, parts


async def _generic_generation(state: GraphState) -> StateUpdate:
    """Stream Base-prepared messages and settings through the shared model gateway."""
    if not _trusted_input_options_enabled(state):
        raise ValueError("Trusted generate node does not allow input generation options")
    system, model_key, temperature, max_tokens, parts = parse_generic_generation_input(state)
    model_instance = model_registry.create_llm(model_key)
    request = ModelRequest(
        system=system,
        parts=parts,
        temperature=temperature,
        max_output_tokens=max_tokens,
    )

    async def publish_delta(delta: str) -> None:
        from langchain_core.callbacks.manager import adispatch_custom_event

        await adispatch_custom_event("text_delta", {"delta": delta, "node": "generate"})

    full_content = await _run_generation(model_instance, request, on_delta=publish_delta)
    if not full_content:
        raise RuntimeError("Model invocation returned no text")
    return {
        "messages": [AIMessage(content=full_content)],
        "dynamic": {"generation_complete": True},
    }


def _build_model_request(
    messages: Sequence[BaseMessage], merge_system: bool = False
) -> ModelRequest:
    """Convert LangChain messages into a provider-agnostic ``ModelRequest``.

    Separates ``SystemMessage`` content into ``request.system`` (unless
    ``merge_system`` is ``True``) and concatenates remaining messages
    into ``TextPart`` list.

    Args:
        messages: Ordered LangChain messages.
        merge_system: If ``True``, treat system messages as regular content.

    Returns:
        A ``ModelRequest`` ready for LLM invocation.
    """
    system_parts: list[str] = []
    other_parts: list[str] = []

    for msg in messages:
        content = extract_message_content(msg)
        if not content.strip():
            continue

        if isinstance(msg, SystemMessage) and not merge_system:
            system_parts.append(content)
        else:
            other_parts.append(content)

    system_prompt = "\n\n".join(system_parts) if system_parts else None
    user_prompt = "\n\n".join(other_parts)

    # Some providers require at least one user message/part even when a system prompt is present.
    # Ensure we always send at least one TextPart to avoid provider-side validation errors.
    if not user_prompt:
        user_prompt = ""

    return ModelRequest(
        system=system_prompt,
        parts=[TextPart(text=user_prompt)],
    )


class IntentStrategy(Protocol):
    """Protocol for intent-specific generation strategies."""

    async def generate(self, state: GraphState) -> StateUpdate:
        """Generate a response for the given graph state.

        Args:
            state: Graph execution state with intent and context.

        Returns:
            State update containing generated messages and metadata.
        """
        ...


class RAGStrategy(IntentStrategy):
    """Generation strategy backed by retrieved context (RAG or web search)."""

    @override
    async def generate(self, state: GraphState) -> StateUpdate:
        """Generate a response using retrieved documents and graph facts.

        Falls back to ``no_results_response`` when no documents are
        available. Uses manifest ``generate`` node config for model selection.

        Args:
            state: Graph state with ``retrieved_docs`` in ``dynamic``.

        Returns:
            State update with generated ``AIMessage`` and citations.
        """
        dyn = state.get("dynamic", {})
        messages = state.get("messages", [])
        retrieved_docs_raw = dyn.get("retrieved_docs", [])
        retrieved_docs: list[object] = []
        if is_object_list(retrieved_docs_raw):
            retrieved_docs = list(retrieved_docs_raw)
        user_query_raw = dyn.get("user_query", "")
        user_query = user_query_raw if isinstance(user_query_raw, str) else ""
        platform_raw = dyn.get("platform", "api")
        platform = platform_raw if isinstance(platform_raw, str) else "api"
        intent_text_raw = dyn.get("intent_text", user_query)
        intent_text = intent_text_raw if isinstance(intent_text_raw, str) else user_query

        logger.debug(
            "RAGStrategy: docs=%d messages=%d query=%s",
            len(retrieved_docs),
            len(messages),
            str(user_query)[:80],
        )

        if not retrieved_docs:
            conversation_history = format_conversation_history(messages)
            no_results_msg = await no_results_response(
                user_query=str(intent_text or user_query or ""),
                conversation_history=conversation_history,
                state=state,
                prompt_override=str(state.get("no_results_prompt") or ""),
            )
            return {
                "messages": [no_results_msg],
                "dynamic": {
                    "citations": [],
                    "generation_complete": True,
                    "should_retrieve": False,
                },
            }

        prompt_messages = _build_rag_prompt(
            messages=messages,
            retrieved_docs=retrieved_docs,
            user_query=intent_text,
            platform=platform,
            style_prompt=str(dyn.get("style_prompt") or "").strip(),
            rag_system_prompt_override=str(dyn.get("rag_system_prompt_override") or "").strip(),
        )

        node_config = get_node_manifest_config(state, "generate")
        model_key = node_config.get("model") or "vertex/gemini-2.5-pro"

        llm = model_registry.create_llm(model_key)

        request = _build_model_request(prompt_messages, merge_system=True)
        full_content = await _run_generation(llm, request)

        if not full_content.strip():
            raise RuntimeError("Model invocation returned no text")

        return {
            "messages": [AIMessage(content=full_content)],
            "dynamic": {
                "citations": dyn.get("citations", []),
                "generation_complete": True,
            },
        }


class IdentityStrategy(IntentStrategy):
    """Generation strategy for identity / greeting intents (no retrieval)."""

    @override
    async def generate(self, state: GraphState) -> StateUpdate:
        """Generate an identity response using the persona prompt.

        Args:
            state: Graph state with ``intent_text`` in ``dynamic``.

        Returns:
            State update with generated ``AIMessage``.
        """
        from contextunity.router.cortex.compiler.platform_tools.prompts import IDENTITY_PROMPT

        dyn = state.get("dynamic", {})
        intent_text = _dynamic_str(dyn, "intent_text", default=_dynamic_str(dyn, "user_query"))
        style_prompt = str(dyn.get("style_prompt") or "").strip()
        style_context = f"## PERSONA/STYLE CONTEXT\n{style_prompt}" if style_prompt else ""

        system_content = IDENTITY_PROMPT.format(style_context=style_context, query=intent_text)
        prompt_messages = [SystemMessage(content=system_content), HumanMessage(content=intent_text)]

        node_config = get_node_manifest_config(state, "generate")
        model_key = node_config.get("model") or "vertex/gemini-2.5-flash-lite"

        llm = model_registry.create_llm(model_key)

        request = _build_model_request(prompt_messages, merge_system=True)
        full_content = await _run_generation(llm, request)

        # Suggestions for identity are handled by suggest node; keep empty here.
        return {
            "messages": [AIMessage(content=full_content)],
            "dynamic": {
                "citations": [],
                "generation_complete": True,
                "should_retrieve": False,
            },
        }


class TransformStrategy(IntentStrategy):
    """Generation strategy for text transformation (translate / summarize / rewrite)."""

    @override
    async def generate(self, state: GraphState) -> StateUpdate:
        """Transform the last assistant message according to user intent.

        Applies translate, summarize, or rewrite instructions to the
        most recent non-empty ``AIMessage`` in the conversation history.

        Args:
            state: Graph state with ``intent`` type in ``dynamic``.

        Returns:
            State update with transformed ``AIMessage``.
        """
        dyn = state.get("dynamic", {})
        intent_raw = dyn.get("intent", "rewrite")
        intent = intent_raw if isinstance(intent_raw, str) else "rewrite"
        intent_text = _dynamic_str(dyn, "intent_text", default=_dynamic_str(dyn, "user_query"))
        messages = state.get("messages", [])

        last_assistant = _last_nonempty_assistant_text(list(messages or []))
        if not last_assistant:
            return {
                "messages": [
                    AIMessage(content="I don't have a previous assistant message to transform.")
                ],
                "dynamic": {
                    "citations": [],
                    "generation_complete": True,
                    "should_retrieve": False,
                },
            }

        instructions = {
            "translate": "Translate the text below. Preserve meaning. Keep formatting (markdown).",
            "summarize": "Summarize the text below in a concise way.",
            "rewrite": "Rewrite the text below according to the user's instruction. Improve clarity.",
        }
        instruction = instructions.get(intent, instructions["rewrite"])
        prompt_messages = [
            SystemMessage(content="You are a helpful assistant."),
            HumanMessage(
                content=f"User instruction: {intent_text}\n\nTask: {instruction}\n\nTEXT:\n{last_assistant}"
            ),
        ]

        node_config = get_node_manifest_config(state, "generate")
        model_key = node_config.get("model") or "vertex/gemini-2.5-flash-lite"

        llm = model_registry.create_llm(model_key)

        request = _build_model_request(prompt_messages, merge_system=True)
        full_content = await _run_generation(llm, request)

        return {
            "messages": [AIMessage(content=full_content)],
            "dynamic": {
                "citations": [],
                "generation_complete": True,
                "should_retrieve": False,
            },
        }


async def generate_response(state: GraphState) -> StateUpdate:
    """Dispatch generation to the appropriate intent strategy.

    Routes to ``RAGStrategy``, ``IdentityStrategy``, or
    ``TransformStrategy`` based on ``state.dynamic.intent``.
    Falls back to ``RAGStrategy`` for unknown intents.

    Args:
        state: Graph execution state with ``dynamic.intent``.

    Returns:
        State update from the selected strategy.
    """
    dyn = state.get("dynamic", {})
    if is_object_dict(dyn) and "generation" in dyn:
        return await _generic_generation(state)
    intent_raw = dyn.get("intent", "rag")
    intent = intent_raw if isinstance(intent_raw, str) else "rag"

    strategies: dict[str, IntentStrategy] = {
        "rag": RAGStrategy(),
        "web_search": RAGStrategy(),  # Both retrieve external context
        "identity": IdentityStrategy(),
        "translate": TransformStrategy(),
        "summarize": TransformStrategy(),
        "rewrite": TransformStrategy(),
    }

    strategy = strategies.get(intent, strategies["rag"])
    logger.debug("Generate: intent=%s strategy=%s", intent, type(strategy).__name__)
    pipeline_log("generate.dispatch", intent=intent)

    return await strategy.generate(state)


__all__ = ["generate_response"]
