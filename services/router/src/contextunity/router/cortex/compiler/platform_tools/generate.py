"""Final generation step (pure function).

This keeps the direct-mode graph free of registry registration side effects.
"""

from __future__ import annotations

import logging
from typing import Protocol, Sequence

from contextunity.core import get_contextunit_logger
from langchain_core.messages import AIMessage, BaseMessage, HumanMessage, SystemMessage
from pydantic import BaseModel, Field

from contextunity.router.cortex import AgentState
from contextunity.router.cortex.compiler.platform_tools.prompts import (
    NO_RESULTS_RESPONSE,
    RAG_SYSTEM_PROMPT,
)
from contextunity.router.cortex.config_resolution import get_node_manifest_config
from contextunity.router.cortex.utils.messages import format_conversation_history
from contextunity.router.cortex.utils.pipeline import pipeline_log
from contextunity.router.modules.models import model_registry
from contextunity.router.modules.models.types import ModelRequest, TextPart
from contextunity.router.modules.retrieval.rag.models import RetrievedDoc

from .no_results import no_results_response


class GenerateConfig(BaseModel, frozen=True):
    """Platform tool config for registry validation."""

    model_config = {"extra": "forbid"}

    model: str | None = None
    temperature: float = Field(default=0.7, ge=0.0, le=2.0)
    max_tokens: int = Field(default=4000, ge=1, le=128000)


logger = get_contextunit_logger(__name__)


def _format_context(docs: list[RetrievedDoc]) -> str:
    """Format retrieved documents into clean context string."""
    if not docs:
        return ""

    parts = []
    for doc in docs:
        content = doc.content if hasattr(doc, "content") else ""
        if not content:
            content = doc.text if hasattr(doc, "text") else ""
        if not isinstance(content, str):
            content = str(content)
        parts.append(f"---\n{content}")

    return "\n\n".join(parts)


def _build_rag_prompt(
    messages: Sequence[BaseMessage],
    retrieved_docs: list[RetrievedDoc],
    user_query: str,
    platform: str = "api",
    *,
    style_prompt: str = "",
    no_results_message: str = "",
    rag_system_prompt_override: str = "",
    graph_facts: Sequence[str] | str = "",
) -> list[BaseMessage]:
    """Build the prompt for RAG generation.

    Args:
        messages: Conversation history
        retrieved_docs: Retrieved documents from storage providers
        user_query: Current user query
        platform: Platform source (used for tracing only)
        style_prompt: Optional persona/style instructions
        no_results_message: Custom no-results message
        rag_system_prompt_override: Custom RAG system prompt
        graph_facts: Knowledge graph facts

    Returns:
        List of messages to send to the LLM
    """
    context = _format_context(retrieved_docs)

    # Add graph facts into the context payload under a dedicated section.
    graph_facts_text = ""
    if isinstance(graph_facts, str):
        graph_facts_text = graph_facts.strip()
    else:
        parts = [str(x).strip() for x in graph_facts if isinstance(x, str) and str(x).strip()]
        graph_facts_text = "\n".join(parts).strip()

    if context and graph_facts_text:
        context = (
            context.rstrip()
            + "\n\n=== GRAPH FACTS (Use for Logic/Reasoning) ===\n"
            + graph_facts_text
        )
    elif not context and graph_facts_text:
        context = "=== GRAPH FACTS (Use for Logic/Reasoning) ===\n" + graph_facts_text

    if not context:
        override = no_results_message.strip()
        system_content = override if override else NO_RESULTS_RESPONSE
    else:
        tmpl = rag_system_prompt_override.strip() or RAG_SYSTEM_PROMPT
        system_content = tmpl.format(
            query=user_query,
            context=context,
            graph_facts=graph_facts_text,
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
    for msg in reversed(messages or []):
        if not isinstance(msg, AIMessage):
            continue
        content = msg.content if isinstance(msg.content, str) else str(msg.content)
        content = (content or "").strip()
        if content:
            return content
    return ""


async def _run_generation(model_instance: object, request: ModelRequest) -> str:
    """Helper to run LLM streaming and accumulate the result."""
    if not hasattr(model_instance, "stream"):
        raise ValueError(f"Model instance {type(model_instance)} does not support streaming")

    full_content = ""
    # model_instance is expected to have a .stream(request) method returning AsyncIterator[ModelStreamEvent]
    async for event in model_instance.stream(request):  # type: ignore[attr-defined]
        event_type = getattr(event, "event_type", None)
        if event_type == "text_delta":
            full_content += event.delta
        elif event_type == "final_text":
            final_text = event.text or ""
            if len(final_text) >= len(full_content):
                full_content = final_text
        elif event_type == "error":
            logger.error("Generation error: %s", getattr(event, "error", "unknown"))

    return full_content


def _build_model_request(messages: list[BaseMessage], merge_system: bool = False) -> ModelRequest:
    """Convert LangChain messages to ModelRequest, handling system prompts."""
    system_parts: list[str] = []
    other_parts: list[str] = []

    for msg in messages:
        content = msg.content if isinstance(msg.content, str) else str(msg.content)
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
    async def generate(self, state: AgentState) -> dict[str, object]: ...


class RAGStrategy(IntentStrategy):
    async def generate(self, state: AgentState) -> dict[str, object]:
        messages = state.get("messages", [])
        retrieved_docs = state.get("retrieved_docs", [])
        user_query = state.get("user_query", "")
        platform = state.get("platform", "api")
        intent_text = state.get("intent_text", user_query)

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
                "citations": [],
                "generation_complete": True,
                "should_retrieve": False,
            }

        prompt_messages = _build_rag_prompt(
            messages=messages,
            retrieved_docs=retrieved_docs,
            user_query=intent_text,
            platform=platform,
            style_prompt=str(state.get("style_prompt") or "").strip(),
            rag_system_prompt_override=str(state.get("rag_system_prompt_override") or "").strip(),
            graph_facts=state.get("graph_facts", []) or [],
        )

        node_config = get_node_manifest_config(state, "generate")
        model_key = node_config.get("model") or "vertex/gemini-2.5-pro"

        llm = model_registry.create_llm(model_key)

        request = _build_model_request(prompt_messages, merge_system=True)
        full_content = await _run_generation(llm, request)

        if not full_content.strip():
            full_content = "We apologize, but we encountered an issue generating a response. Please try again later."

        return {
            "messages": [AIMessage(content=full_content)],
            "citations": state.get("citations", []),
            "generation_complete": True,
        }


class IdentityStrategy(IntentStrategy):
    async def generate(self, state: AgentState) -> dict[str, object]:
        from contextunity.router.cortex.compiler.platform_tools.prompts import IDENTITY_PROMPT

        intent_text = state.get("intent_text") or state.get("user_query") or ""
        style_prompt = str(state.get("style_prompt") or "").strip()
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
            "citations": [],
            "generation_complete": True,
            "should_retrieve": False,
        }


class TransformStrategy(IntentStrategy):
    async def generate(self, state: AgentState) -> dict[str, object]:
        intent = state.get("intent", "rewrite")
        intent_text = state.get("intent_text") or state.get("user_query") or ""
        messages = state.get("messages", [])

        last_assistant = _last_nonempty_assistant_text(list(messages or []))
        if not last_assistant:
            return {
                "messages": [
                    AIMessage(content="I don't have a previous assistant message to transform.")
                ],
                "citations": [],
                "generation_complete": True,
                "should_retrieve": False,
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
            "citations": [],
            "generation_complete": True,
            "should_retrieve": False,
        }


async def generate_response(state: AgentState) -> dict[str, object]:
    """Generate response using explicit RAG pipeline."""
    intent = state.get("intent", "rag")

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

    try:
        return await strategy.generate(state)
    except Exception:
        logger.exception("Generation failed for intent: %s", intent)
        return {
            "messages": [
                AIMessage(content="I apologize, but I encountered an error. Please try again.")
            ],
            "citations": state.get("citations", []),
            "generation_complete": True,
        }


__all__ = ["generate_response"]
