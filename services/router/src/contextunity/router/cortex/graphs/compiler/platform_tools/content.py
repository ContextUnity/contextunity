"""Router Content Platform Tools — universal LLM capabilities as compiled graph nodes.

Registers 6 generic content-oriented tools wrapping pure LLM capabilities.
These tools have ZERO domain imports (no commerce/, news_engine/).
They accept generic dict[str, Any] state and produce generic output.

Architecture:
    Executor(state, config) → reads state keys → LLM call → writes state keys

Security:
    - All tools require `router:execute` scope
    - Config schemas: frozen=True, extra=forbid, bounded fields
    - No bare `except Exception` — typed PlatformServiceError

Tools:
    router_classify          — Taxonomy/intent classification
    router_generate_content  — Structured content generation
    router_review_content    — Quality review + correction
    router_filter_content    — Content filtering/validation
    router_plan_content      — Editorial/batch planning
    router_match_semantic    — Semantic similarity matching
"""

from __future__ import annotations

from typing import (  # Any tolerated: LangGraph state dicts are dict[str, Any]
    TYPE_CHECKING,
    Any,
    Literal,
)

from contextunity.core import get_contextunit_logger
from contextunity.core.exceptions import PlatformServiceError
from pydantic import BaseModel, Field

if TYPE_CHECKING:
    from contextunity.router.cortex.graphs.compiler.platform_registry import (
        PlatformToolRegistry,
    )

logger = get_contextunit_logger(__name__)


# ── Config Schemas ──────────────────────────────────────────────────


class ClassifyConfig(BaseModel, frozen=True):
    """Config for router_classify tool."""

    model_config = {"extra": "forbid"}

    model: str = Field(default="", description="LLM model key override")
    taxonomy_key: str = Field(default="taxonomy", description="State key holding taxonomy/schema")
    input_key: str = Field(default="input_text", description="State key holding input to classify")
    output_key: str = Field(default="classification_result", description="State key for output")
    response_format: Literal["text", "json"] = "json"
    confidence_threshold: float = Field(default=0.7, ge=0.0, le=1.0)
    temperature: float = Field(default=0.0, ge=0.0, le=2.0)


class GenerateContentConfig(BaseModel, frozen=True):
    """Config for router_generate_content tool."""

    model_config = {"extra": "forbid"}

    model: str = Field(default="", description="LLM model key override")
    input_key: str = Field(
        default="content_input", description="State key holding generation context"
    )
    output_key: str = Field(default="generated_content", description="State key for output")
    language: str = Field(default="en", description="Target language code")
    response_format: Literal["text", "json"] = "text"
    max_tokens: int = Field(default=4096, ge=64, le=32768)
    temperature: float = Field(default=0.7, ge=0.0, le=2.0)


class ReviewContentConfig(BaseModel, frozen=True):
    """Config for router_review_content tool."""

    model_config = {"extra": "forbid"}

    model: str = Field(default="", description="LLM model key override")
    input_key: str = Field(default="content_to_review", description="State key holding content")
    output_key: str = Field(default="reviewed_content", description="State key for output")
    strict_mode: bool = Field(default=True, description="Reject content below quality threshold")
    language: str = Field(default="en", description="Language for grammar checks")
    temperature: float = Field(default=0.1, ge=0.0, le=2.0)


class FilterContentConfig(BaseModel, frozen=True):
    """Config for router_filter_content tool."""

    model_config = {"extra": "forbid"}

    model: str = Field(default="", description="LLM model key override")
    input_key: str = Field(default="items_to_filter", description="State key holding items")
    output_key: str = Field(default="filtered_items", description="State key for output")
    criteria_key: str = Field(
        default="filter_criteria",
        description="State key holding filtering criteria prompt",
    )
    pass_threshold: float = Field(default=0.5, ge=0.0, le=1.0)
    temperature: float = Field(default=0.0, ge=0.0, le=2.0)


class PlanContentConfig(BaseModel, frozen=True):
    """Config for router_plan_content tool."""

    model_config = {"extra": "forbid"}

    model: str = Field(default="", description="LLM model key override")
    input_key: str = Field(default="items_to_plan", description="State key holding source items")
    output_key: str = Field(default="content_plan", description="State key for output plan")
    max_items: int = Field(default=20, ge=1, le=500)
    strategy: Literal["editorial", "chronological", "priority"] = "editorial"
    temperature: float = Field(default=0.3, ge=0.0, le=2.0)


class MatchSemanticConfig(BaseModel, frozen=True):
    """Config for router_match_semantic tool."""

    model_config = {"extra": "forbid"}

    model: str = Field(default="", description="LLM model key override")
    input_key: str = Field(default="match_candidates", description="State key holding candidates")
    output_key: str = Field(default="match_results", description="State key for output")
    threshold: float = Field(default=0.7, ge=0.0, le=1.0)
    max_candidates: int = Field(default=50, ge=1, le=1000)
    temperature: float = Field(default=0.0, ge=0.0, le=2.0)


# ── Executor Adapters ───────────────────────────────────────────────


async def _router_classify_executor(
    state: dict[str, Any], config: ClassifyConfig
) -> dict[str, Any]:
    """Classify input against a taxonomy/schema using LLM.

    Reads taxonomy from state[config.taxonomy_key] and input from
    state[config.input_key]. Produces classification in state[config.output_key].
    """
    try:
        from contextunity.router.modules.models import model_registry
        from contextunity.router.modules.models.types import ModelRequest, TextPart

        model_key = config.model or state.get("model_key", "")
        if not model_key:
            raise PlatformServiceError(
                message="router_classify requires a model key (config.model or state.model_key)",
                tool_binding="router_classify",
            )

        taxonomy = state.get(config.taxonomy_key, "")
        input_text = state.get(config.input_key, "")
        system_prompt = state.get("system_prompt", "")

        prompt = f"{system_prompt}\n\nSchema:\n{taxonomy}\n\nInput:\n{input_text}".strip()

        llm = model_registry.create_llm(model_key)
        request = ModelRequest(
            parts=[TextPart(text=prompt)],
            temperature=config.temperature,
        )
        resp = await llm.generate(request)
        return {config.output_key: resp.text}
    except PlatformServiceError:
        raise
    except Exception as exc:
        raise PlatformServiceError(
            message="router_classify execution failed",
            tool_binding="router_classify",
        ) from exc


async def _router_generate_content_executor(
    state: dict[str, Any], config: GenerateContentConfig
) -> dict[str, Any]:
    """Generate structured content from prompt + context.

    Reads context from state[config.input_key], produces output in
    state[config.output_key].
    """
    try:
        from contextunity.router.modules.models import model_registry
        from contextunity.router.modules.models.types import ModelRequest, TextPart

        model_key = config.model or state.get("model_key", "")
        if not model_key:
            raise PlatformServiceError(
                message="router_generate_content requires a model key",
                tool_binding="router_generate_content",
            )

        content_input = state.get(config.input_key, "")
        system_prompt = state.get("system_prompt", "")
        language = config.language

        prompt = f"{system_prompt}\n\nLanguage: {language}\n\n{content_input}".strip()

        llm = model_registry.create_llm(model_key)
        request = ModelRequest(
            parts=[TextPart(text=prompt)],
            temperature=config.temperature,
            max_output_tokens=config.max_tokens,
        )
        resp = await llm.generate(request)
        return {config.output_key: resp.text}
    except PlatformServiceError:
        raise
    except Exception as exc:
        raise PlatformServiceError(
            message="router_generate_content execution failed",
            tool_binding="router_generate_content",
        ) from exc


async def _router_review_content_executor(
    state: dict[str, Any], config: ReviewContentConfig
) -> dict[str, Any]:
    """Review content quality and optionally correct issues.

    Reads content from state[config.input_key], produces reviewed content
    in state[config.output_key].
    """
    try:
        from contextunity.router.modules.models import model_registry
        from contextunity.router.modules.models.types import ModelRequest, TextPart

        model_key = config.model or state.get("model_key", "")
        if not model_key:
            raise PlatformServiceError(
                message="router_review_content requires a model key",
                tool_binding="router_review_content",
            )

        content = state.get(config.input_key, "")
        system_prompt = state.get("system_prompt", "")
        mode = "strict" if config.strict_mode else "lenient"

        prompt = (
            f"{system_prompt}\n\n"
            f"Review mode: {mode}\nLanguage: {config.language}\n\n"
            f"Content to review:\n{content}"
        ).strip()

        llm = model_registry.create_llm(model_key)
        request = ModelRequest(
            parts=[TextPart(text=prompt)],
            temperature=config.temperature,
        )
        resp = await llm.generate(request)
        return {config.output_key: resp.text}
    except PlatformServiceError:
        raise
    except Exception as exc:
        raise PlatformServiceError(
            message="router_review_content execution failed",
            tool_binding="router_review_content",
        ) from exc


async def _router_filter_content_executor(
    state: dict[str, Any], config: FilterContentConfig
) -> dict[str, Any]:
    """Filter/validate content items against criteria.

    Reads items from state[config.input_key] and criteria from
    state[config.criteria_key]. Produces filtered items in state[config.output_key].
    """
    try:
        from contextunity.router.modules.models import model_registry
        from contextunity.router.modules.models.types import ModelRequest, TextPart

        model_key = config.model or state.get("model_key", "")
        if not model_key:
            raise PlatformServiceError(
                message="router_filter_content requires a model key",
                tool_binding="router_filter_content",
            )

        items = state.get(config.input_key, "")
        criteria = state.get(config.criteria_key, "")
        system_prompt = state.get("system_prompt", "")

        prompt = (
            f"{system_prompt}\n\nFilter criteria:\n{criteria}\n\nItems to evaluate:\n{items}"
        ).strip()

        llm = model_registry.create_llm(model_key)
        request = ModelRequest(
            parts=[TextPart(text=prompt)],
            temperature=config.temperature,
        )
        resp = await llm.generate(request)
        return {config.output_key: resp.text}
    except PlatformServiceError:
        raise
    except Exception as exc:
        raise PlatformServiceError(
            message="router_filter_content execution failed",
            tool_binding="router_filter_content",
        ) from exc


async def _router_plan_content_executor(
    state: dict[str, Any], config: PlanContentConfig
) -> dict[str, Any]:
    """Plan editorial/batch content organisation from a set of items.

    Reads source items from state[config.input_key], produces a plan
    in state[config.output_key].
    """
    try:
        from contextunity.router.modules.models import model_registry
        from contextunity.router.modules.models.types import ModelRequest, TextPart

        model_key = config.model or state.get("model_key", "")
        if not model_key:
            raise PlatformServiceError(
                message="router_plan_content requires a model key",
                tool_binding="router_plan_content",
            )

        items = state.get(config.input_key, "")
        system_prompt = state.get("system_prompt", "")

        prompt = (
            f"{system_prompt}\n\n"
            f"Strategy: {config.strategy}\n"
            f"Max items: {config.max_items}\n\n"
            f"Source items:\n{items}"
        ).strip()

        llm = model_registry.create_llm(model_key)
        request = ModelRequest(
            parts=[TextPart(text=prompt)],
            temperature=config.temperature,
        )
        resp = await llm.generate(request)
        return {config.output_key: resp.text}
    except PlatformServiceError:
        raise
    except Exception as exc:
        raise PlatformServiceError(
            message="router_plan_content execution failed",
            tool_binding="router_plan_content",
        ) from exc


async def _router_match_semantic_executor(
    state: dict[str, Any], config: MatchSemanticConfig
) -> dict[str, Any]:
    """Semantic similarity matching and reranking via LLM.

    Reads candidates from state[config.input_key], produces ranked matches
    in state[config.output_key].
    """
    try:
        from contextunity.router.modules.models import model_registry
        from contextunity.router.modules.models.types import ModelRequest, TextPart

        model_key = config.model or state.get("model_key", "")
        if not model_key:
            raise PlatformServiceError(
                message="router_match_semantic requires a model key",
                tool_binding="router_match_semantic",
            )

        candidates = state.get(config.input_key, "")
        query = state.get("match_query", state.get("user_query", ""))
        system_prompt = state.get("system_prompt", "")

        prompt = (
            f"{system_prompt}\n\n"
            f"Threshold: {config.threshold}\n"
            f"Max candidates: {config.max_candidates}\n\n"
            f"Query:\n{query}\n\n"
            f"Candidates:\n{candidates}"
        ).strip()

        llm = model_registry.create_llm(model_key)
        request = ModelRequest(
            parts=[TextPart(text=prompt)],
            temperature=config.temperature,
        )
        resp = await llm.generate(request)
        return {config.output_key: resp.text}
    except PlatformServiceError:
        raise
    except Exception as exc:
        raise PlatformServiceError(
            message="router_match_semantic execution failed",
            tool_binding="router_match_semantic",
        ) from exc


# ── Registration ────────────────────────────────────────────────────


def register_router_content_tools(registry: PlatformToolRegistry) -> None:
    """Register all universal content LLM tools into a PlatformToolRegistry."""
    registry.register(
        binding="router_classify",
        executor=_router_classify_executor,
        config_schema=ClassifyConfig,
        required_scopes=["router:execute"],
    )
    registry.register(
        binding="router_generate_content",
        executor=_router_generate_content_executor,
        config_schema=GenerateContentConfig,
        required_scopes=["router:execute"],
    )
    registry.register(
        binding="router_review_content",
        executor=_router_review_content_executor,
        config_schema=ReviewContentConfig,
        required_scopes=["router:execute"],
    )
    registry.register(
        binding="router_filter_content",
        executor=_router_filter_content_executor,
        config_schema=FilterContentConfig,
        required_scopes=["router:execute"],
    )
    registry.register(
        binding="router_plan_content",
        executor=_router_plan_content_executor,
        config_schema=PlanContentConfig,
        required_scopes=["router:execute"],
    )
    registry.register(
        binding="router_match_semantic",
        executor=_router_match_semantic_executor,
        config_schema=MatchSemanticConfig,
        required_scopes=["router:execute"],
    )


__all__ = [
    "register_router_content_tools",
    "ClassifyConfig",
    "GenerateContentConfig",
    "ReviewContentConfig",
    "FilterContentConfig",
    "PlanContentConfig",
    "MatchSemanticConfig",
]
