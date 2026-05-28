"""Web search platform tool — internet search via Tavily/SerpAPI with result formatting."""

import importlib
import logging
import time
from collections.abc import Mapping
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field

from contextunity.router.cortex.types import GraphState, StateUpdate
from contextunity.router.cortex.utils.pipeline import pipeline_log
from contextunity.router.modules.observability import retrieval_span

logger = logging.getLogger(__name__)


class WebSearchConfig(BaseModel):
    """Configuration for web search data source."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    provider: Literal["google", "serper", "duckduckgo"] = Field(
        default="google", description="Search provider"
    )
    max_results: int = Field(default=5, ge=1, le=20)
    search_kwargs: dict[str, Any] = Field(default_factory=dict)
    output_mode: str = "direct"


async def perform_web_search(state: GraphState) -> StateUpdate:
    """Execute a web search using the provided configuration."""
    from contextunity.router.cortex.config_resolution import get_node_manifest_config

    node_config = get_node_manifest_config(state, "web_search")

    # ── Dynmamic Data Source Resolution ──
    # If called via fanout, __source_binding__ dictates the concrete configured data source.
    source_binding = state.get("__source_binding__")
    dynamic_cfg = dict(node_config)

    if source_binding:
        state_config = state.get("config", {})
        data_sources = state_config.get("data_sources", [])
        for ds in data_sources:
            if isinstance(ds, dict) and ds.get("binding") == source_binding:
                if "provider" in ds:
                    dynamic_cfg["provider"] = ds["provider"]
                if "max_results" in ds:
                    dynamic_cfg["max_results"] = ds["max_results"]
                if "search_kwargs" in ds:
                    dynamic_cfg["search_kwargs"] = ds["search_kwargs"]
                break

    # Enforce strict Pydantic validation over dynamically bound data source values
    try:
        validated_cfg = WebSearchConfig.model_validate(dynamic_cfg)
        provider = validated_cfg.provider
        max_results = validated_cfg.max_results
    except Exception as e:  # graceful-degrade: tool failure returns empty result
        from contextunity.core.exceptions import ConfigurationError

        raise ConfigurationError(
            message=f"Invalid web search configuration for binding '{source_binding}': {str(e)}",
            component="router",
        ) from e

    # Use intent queries or fallback to user query
    intermediate = state.get("intermediate_results", {})
    detect_intent = (
        intermediate.get("detect_intent", {}) if isinstance(intermediate, Mapping) else {}
    )
    raw_queries = (
        detect_intent.get("retrieval_queries", []) if isinstance(detect_intent, Mapping) else []
    )
    raw_queries_list = raw_queries if isinstance(raw_queries, list) else []
    queries = [q for q in raw_queries_list if isinstance(q, str) and q.strip()]
    if not queries:
        messages = state.get("messages", [])
        if messages:
            last_msg = messages[-1]
            content = last_msg.content if hasattr(last_msg, "content") else str(last_msg)
            queries = [content]

    with retrieval_span(name=f"web_search_{provider}", input_data={"queries": queries}):
        t0 = time.perf_counter()

        results = []
        if provider == "google":
            from contextunity.router.core import get_core_config

            cfg = get_core_config()
            if not cfg.google_cse.enabled or not cfg.google_cse.api_key or not cfg.google_cse.cx:
                logger.error("Google CSE is not enabled or lacks credentials in CoreConfig.")
                results = ["Search Error: Google provider not configured."]
            else:
                try:
                    search_mod = importlib.import_module("langchain_google_community.search")
                    GoogleSearchAPIWrapper = getattr(search_mod, "GoogleSearchAPIWrapper")

                    wrapper = GoogleSearchAPIWrapper(
                        google_api_key=cfg.google_cse.api_key, google_cse_id=cfg.google_cse.cx
                    )
                    for q in queries:
                        res = wrapper.results(query=q, num_results=max_results)
                        if isinstance(res, list):
                            snippets = [r.get("snippet", "") for r in res if isinstance(r, dict)]
                            results.append(f"🔍 Google [{q}]:\n" + "\n".join(snippets))
                except Exception as e:  # graceful-degrade: tool failure returns empty result
                    logger.exception("Google CSE failed during web_search platform tool")
                    results.append(f"Search Error: {e}")
        elif provider == "serper":
            results = [f"🔍 SERPER stub search results for '{q}': NotImplemented" for q in queries]
        elif provider == "duckduckgo":
            results = [f"🔍 DDG stub search results for '{q}': NotImplemented" for q in queries]
        else:
            results = [f"🔍 Unknown provider '{provider}' for '{q}'" for q in queries]

        formatted_result = "\n".join(results)

        pipeline_log(
            "web_search.out",
            provider=provider,
            query_count=len(queries),
            duration_ms=int((time.perf_counter() - t0) * 1000),
        )

        route = node_config.get("next_node") or "synthesize"

        return {
            "intermediate_results": {
                "web_search_results": formatted_result,
                "fanout_outputs": [formatted_result],
            },
            "web_route": route,
        }
