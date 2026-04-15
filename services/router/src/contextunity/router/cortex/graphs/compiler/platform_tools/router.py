"""Router Platform Tools — domain capabilities as compiled graph nodes.

Registers router_* tools wrapping existing RAG node business logic.
Each adapter preserves the original node implementation — the adapter is a thin
async shim that delegates to the real function with config-driven overrides.

Architecture:
    Adapter(state, config) → injects config into state → calls real node_fn(state) → returns dict

Security:
    - All tools require `router:execute` scope
    - `router_retrieve` additionally requires `brain:read`
    - Config schemas: frozen=True, extra=forbid, bounded fields
    - No bare `except Exception` — typed PlatformServiceError
"""

from __future__ import annotations

from typing import TYPE_CHECKING, Any  # Any tolerated: LangGraph state dicts are dict[str, Any]

from contextunity.core import get_contextunit_logger
from contextunity.core.exceptions import PlatformServiceError
from pydantic import BaseModel, Field

if TYPE_CHECKING:
    from contextunity.router.cortex.graphs.compiler.platform_registry import (
        PlatformToolRegistry,
    )

logger = get_contextunit_logger(__name__)


# ── Config Schemas ──────────────────────────────────────────────────


class ExtractQueryConfig(BaseModel, frozen=True):
    """Config for router_extract_query — no configurable params."""

    model_config = {"extra": "forbid"}


class DetectIntentConfig(BaseModel, frozen=True):
    """Config for router_detect_intent."""

    model_config = {"extra": "forbid"}

    model: str | None = None
    temperature: float = Field(default=0.0, ge=0.0, le=2.0)


class RetrieveConfig(BaseModel, frozen=True):
    """Config for router_retrieve."""

    model_config = {"extra": "forbid"}

    top_k: int = Field(default=10, ge=1, le=100)
    rerank: bool = True


class GroundConfig(BaseModel, frozen=True):
    """Config for router_ground — native grounding."""

    model_config = {"extra": "forbid"}

    model: str | None = None


class GenerateConfig(BaseModel, frozen=True):
    """Config for router_generate."""

    model_config = {"extra": "forbid"}

    model: str | None = None
    temperature: float = Field(default=0.7, ge=0.0, le=2.0)
    max_tokens: int = Field(default=4000, ge=1, le=128000)


class ReflectConfig(BaseModel, frozen=True):
    """Config for router_reflect."""

    model_config = {"extra": "forbid"}

    model: str | None = None


class SuggestConfig(BaseModel, frozen=True):
    """Config for router_suggest."""

    model_config = {"extra": "forbid"}

    model: str | None = None


class NoResultsConfig(BaseModel, frozen=True):
    """Config for router_no_results."""

    model_config = {"extra": "forbid"}

    model: str | None = None


# ── Adapter Helpers ─────────────────────────────────────────────────


def _inject_config_into_state(state: dict[str, Any], config: BaseModel) -> dict[str, Any]:
    """Create a shallow copy of state with config values injected.

    Config fields are placed inside state["__manifest_node_config__"]
    so that existing node functions can resolve them via
    `get_node_manifest_config()`.

    Defense-in-depth: ``__``-prefixed keys are skipped to prevent
    collision with platform-internal state keys (``__token__``, etc.).
    """
    merged = dict(state)
    config_dict = {
        k: v for k, v in config.model_dump().items() if v is not None and not k.startswith("__")
    }
    if config_dict:
        existing = dict(merged.get("__manifest_node_config__") or {})
        existing.update(config_dict)
        merged["__manifest_node_config__"] = existing
    return merged


# ── Executor Adapters ───────────────────────────────────────────────


async def _router_extract_query_executor(
    state: dict[str, Any], config: ExtractQueryConfig
) -> dict[str, Any]:
    """Wrap extract_user_query (sync function → async adapter)."""
    try:
        from contextunity.router.cortex.graphs.rag_retrieval.extract import (
            extract_user_query,
        )

        return extract_user_query(state)
    except PlatformServiceError:
        raise
    except Exception as exc:
        raise PlatformServiceError(
            message="router_extract_query execution failed",
            tool_binding="router_extract_query",
        ) from exc


async def _router_detect_intent_executor(
    state: dict[str, Any], config: DetectIntentConfig
) -> dict[str, Any]:
    """Wrap detect_intent (async function)."""
    try:
        from contextunity.router.cortex.graphs.rag_retrieval.intent import (
            detect_intent,
        )

        merged = _inject_config_into_state(state, config)
        return await detect_intent(merged)
    except PlatformServiceError:
        raise
    except Exception as exc:
        raise PlatformServiceError(
            message="router_detect_intent execution failed",
            tool_binding="router_detect_intent",
        ) from exc


async def _router_retrieve_executor(
    state: dict[str, Any], config: RetrieveConfig
) -> dict[str, Any]:
    """Wrap retrieve_documents (async function)."""
    try:
        from contextunity.router.cortex.graphs.rag_retrieval.retrieve import (
            retrieve_documents,
        )

        merged = _inject_config_into_state(state, config)
        return await retrieve_documents(merged)
    except PlatformServiceError:
        raise
    except Exception as exc:
        raise PlatformServiceError(
            message="router_retrieve execution failed",
            tool_binding="router_retrieve",
        ) from exc


async def _router_ground_executor(state: dict[str, Any], config: GroundConfig) -> dict[str, Any]:
    """Wrap generate_with_native_grounding (async function)."""
    try:
        from contextunity.router.cortex.graphs.rag_retrieval.grounding import (
            generate_with_native_grounding,
        )

        merged = _inject_config_into_state(state, config)
        return await generate_with_native_grounding(merged)
    except PlatformServiceError:
        raise
    except Exception as exc:
        raise PlatformServiceError(
            message="router_ground execution failed",
            tool_binding="router_ground",
        ) from exc


async def _router_generate_executor(
    state: dict[str, Any], config: GenerateConfig
) -> dict[str, Any]:
    """Wrap generate_response (async function)."""
    try:
        from contextunity.router.cortex.graphs.rag_retrieval.generate import (
            generate_response,
        )

        merged = _inject_config_into_state(state, config)
        return await generate_response(merged)
    except PlatformServiceError:
        raise
    except Exception as exc:
        raise PlatformServiceError(
            message="router_generate execution failed",
            tool_binding="router_generate",
        ) from exc


async def _router_reflect_executor(state: dict[str, Any], config: ReflectConfig) -> dict[str, Any]:
    """Wrap reflect_interaction (async function)."""
    try:
        from contextunity.router.cortex.graphs.rag_retrieval.reflect import (
            reflect_interaction,
        )

        merged = _inject_config_into_state(state, config)
        return await reflect_interaction(merged)
    except PlatformServiceError:
        raise
    except Exception as exc:
        raise PlatformServiceError(
            message="router_reflect execution failed",
            tool_binding="router_reflect",
        ) from exc


async def _router_suggest_executor(state: dict[str, Any], config: SuggestConfig) -> dict[str, Any]:
    """Wrap generate_search_suggestions (async function)."""
    try:
        from contextunity.router.cortex.graphs.rag_retrieval.suggest import (
            generate_search_suggestions,
        )

        merged = _inject_config_into_state(state, config)
        return await generate_search_suggestions(merged)
    except PlatformServiceError:
        raise
    except Exception as exc:
        raise PlatformServiceError(
            message="router_suggest execution failed",
            tool_binding="router_suggest",
        ) from exc


async def _router_no_results_executor(
    state: dict[str, Any], config: NoResultsConfig
) -> dict[str, Any]:
    """Wrap no_results_response (async function).

    Note: no_results_response returns AIMessage, not dict.
    Adapter converts to dict for platform tool contract.
    """
    try:
        from contextunity.router.cortex.graphs.rag_retrieval.no_results import (
            no_results_response,
        )

        user_query = state.get("user_query", "")
        conversation_history = ""
        messages = state.get("messages", [])
        if messages:
            parts = []
            for msg in list(messages)[-10:]:
                content = getattr(msg, "content", str(msg))
                role = "User" if getattr(msg, "type", "") == "human" else "Assistant"
                if content:
                    parts.append(f"{role}: {str(content)[:500]}")
            conversation_history = "\n".join(parts)

        result_msg = await no_results_response(
            user_query=str(user_query),
            conversation_history=conversation_history,
            state=state,
            prompt_override=str(state.get("no_results_prompt") or ""),
        )

        return {
            "messages": [result_msg],
            "citations": [],
            "generation_complete": True,
            "should_retrieve": False,
        }
    except PlatformServiceError:
        raise
    except Exception as exc:
        raise PlatformServiceError(
            message="router_no_results execution failed",
            tool_binding="router_no_results",
        ) from exc


# ── Registration ────────────────────────────────────────────────────


def register_router_tools(registry: PlatformToolRegistry) -> None:
    """Register all Router domain tools into a PlatformToolRegistry.

    8 RAG tools — each wraps an existing node function.
    All require `router:execute` scope. `router_retrieve` also needs `brain:read`.
    """
    registry.register(
        binding="router_extract_query",
        executor=_router_extract_query_executor,
        config_schema=ExtractQueryConfig,
        required_scopes=["router:execute"],
    )
    registry.register(
        binding="router_detect_intent",
        executor=_router_detect_intent_executor,
        config_schema=DetectIntentConfig,
        required_scopes=["router:execute"],
    )
    registry.register(
        binding="router_retrieve",
        executor=_router_retrieve_executor,
        config_schema=RetrieveConfig,
        required_scopes=["router:execute", "brain:read"],
    )
    registry.register(
        binding="router_ground",
        executor=_router_ground_executor,
        config_schema=GroundConfig,
        required_scopes=["router:execute"],
    )
    registry.register(
        binding="router_generate",
        executor=_router_generate_executor,
        config_schema=GenerateConfig,
        required_scopes=["router:execute"],
    )
    registry.register(
        binding="router_reflect",
        executor=_router_reflect_executor,
        config_schema=ReflectConfig,
        required_scopes=["router:execute"],
    )
    registry.register(
        binding="router_suggest",
        executor=_router_suggest_executor,
        config_schema=SuggestConfig,
        required_scopes=["router:execute"],
    )
    registry.register(
        binding="router_no_results",
        executor=_router_no_results_executor,
        config_schema=NoResultsConfig,
        required_scopes=["router:execute"],
    )


__all__ = [
    "register_router_tools",
    "ExtractQueryConfig",
    "DetectIntentConfig",
    "RetrieveConfig",
    "GroundConfig",
    "GenerateConfig",
    "ReflectConfig",
    "SuggestConfig",
    "NoResultsConfig",
]
