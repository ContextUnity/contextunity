from collections.abc import AsyncIterator

import pytest
from contextunity.core.types import is_object_dict
from langchain_core.messages import HumanMessage

from contextunity.router.core.config import RouterConfig
from contextunity.router.cortex.compiler.platform_tools.intent import (
    detect_intent,
)
from contextunity.router.cortex.types import GraphState, require_graph_state
from contextunity.router.modules.models import ModelRegistry
from contextunity.router.modules.models.base import BaseLLM
from contextunity.router.modules.models.types import (
    FinalTextEvent,
    ModelRequest,
    ModelResponse,
    ModelStreamEvent,
    ProviderInfo,
    TextPart,
)


def _intent_registry(response_text: str) -> tuple[ModelRegistry, list[ModelRequest]]:
    """Build a fresh typed registry whose provider records its public request."""
    requests: list[ModelRequest] = []
    registry = ModelRegistry()

    @registry.register_llm("test", "intent")
    class StubLLM(BaseLLM):
        def __init__(
            self, config: RouterConfig, *, model_name: str | None = None, **kwargs: object
        ) -> None:
            del config, model_name, kwargs
            super().__init__(provider="test", model_name="intent")

        async def _generate(self, request: ModelRequest) -> ModelResponse:
            requests.append(request)
            return ModelResponse(
                text=response_text,
                raw_provider=ProviderInfo(
                    provider="test", model_name="intent", model_key="test/intent"
                ),
            )

        async def _stream(self, request: ModelRequest) -> AsyncIterator[ModelStreamEvent]:
            del request
            yield FinalTextEvent(text="")

    _ = StubLLM
    return registry, requests


@pytest.mark.asyncio
async def test_intent_analyzer_with_data_sources() -> None:
    """Given data_sources in manifest config, it includes them in prompt and selects them."""
    # Setup mock LLM
    registry, requests = _intent_registry('{"intent": "rag", "selected_sources": ["wiki_vector"]}')

    state: GraphState = require_graph_state(
        {
            "messages": [HumanMessage(content="What is the company policy?")],
            "config": {
                "data_sources": [
                    {"binding": "wiki_vector", "type": "vector", "description": "Corporate wiki"},
                    {"binding": "sales_sql", "type": "sql", "description": "Sales database"},
                ]
            },
            "metadata": {
                "project_config": {
                    "graph": {},
                    "nodes": [{"name": "detect_intent", "model": "test/intent"}],
                }
            },
        }
    )

    result = await detect_intent(state, registry=registry)

    # Must invoke LLM
    assert len(requests) == 1
    assert requests[0].system is None
    prompt_part = requests[0].parts[0]
    assert isinstance(prompt_part, TextPart)
    prompt_used = prompt_part.text

    # Prompt must contain the data sources
    assert "wiki_vector" in prompt_used
    assert "Corporate wiki" in prompt_used
    assert "sales_sql" in prompt_used

    # Result must include selected_sources
    assert "dynamic" in result
    dyn = result.get("dynamic")
    assert is_object_dict(dyn)
    assert "selected_sources" in dyn
    assert dyn["selected_sources"] == ["wiki_vector"]


@pytest.mark.asyncio
async def test_intent_analyzer_no_sources() -> None:
    """If no data_sources provided, returns empty selected_sources and keeps existing flow."""
    registry, _requests = _intent_registry('{"intent": "rag"}')

    state: GraphState = require_graph_state(
        {
            "messages": [HumanMessage(content="Hello world")],
            "config": {},  # No data sources
            "metadata": {
                "project_config": {
                    "graph": {},
                    "nodes": [{"name": "detect_intent", "model": "test/intent"}],
                }
            },
        }
    )

    result = await detect_intent(state, registry=registry)

    assert "dynamic" in result
    dyn = result.get("dynamic")
    assert is_object_dict(dyn)
    assert "selected_sources" in dyn
    assert dyn["selected_sources"] == []


pytestmark = pytest.mark.ordinary
