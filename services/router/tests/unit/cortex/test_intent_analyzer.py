from collections.abc import AsyncIterator
from unittest.mock import patch

import pytest
from langchain_core.messages import HumanMessage

from contextunity.router.cortex.compiler.platform_tools.intent import (
    detect_intent,
)
from contextunity.router.modules.models.base import BaseLLM
from contextunity.router.modules.models.types import (
    FinalTextEvent,
    ModelRequest,
    ModelResponse,
    ModelStreamEvent,
    ProviderInfo,
)


class _StubLLM(BaseLLM):
    def __init__(self, response_text: str) -> None:
        super().__init__(provider="test", model_name="intent")
        self.response_text = response_text
        self.requests: list[ModelRequest] = []

    async def _generate(self, request: ModelRequest) -> ModelResponse:
        self.requests.append(request)
        return ModelResponse(
            text=self.response_text,
            raw_provider=ProviderInfo(
                provider="test",
                model_name="intent",
                model_key="test/intent",
            ),
        )

    async def _stream(self, request: ModelRequest) -> AsyncIterator[ModelStreamEvent]:
        _ = request
        yield FinalTextEvent(text="")


@pytest.mark.asyncio
async def test_intent_analyzer_with_data_sources():
    """Given data_sources in manifest config, it includes them in prompt and selects them."""
    # Setup mock LLM
    mock_llm = _StubLLM('{"intent": "rag", "selected_sources": ["wiki_vector"]}')

    state = {
        "messages": [HumanMessage(content="What is the company policy?")],
        "config": {
            "data_sources": [
                {"binding": "wiki_vector", "type": "vector", "description": "Corporate wiki"},
                {"binding": "sales_sql", "type": "sql", "description": "Sales database"},
            ]
        },
        "__manifest_node_config__": {"model": "mock-model"},
    }

    with patch(
        "contextunity.router.modules.models.model_registry.create_llm", return_value=mock_llm
    ):
        result = await detect_intent(state)

    # Must invoke LLM
    assert len(mock_llm.requests) == 1
    assert mock_llm.requests[0].system is None
    prompt_used = mock_llm.requests[0].parts[0].text

    # Prompt must contain the data sources
    assert "wiki_vector" in prompt_used
    assert "Corporate wiki" in prompt_used
    assert "sales_sql" in prompt_used

    # Result must include selected_sources
    assert "dynamic" in result
    dyn = result["dynamic"]
    assert "selected_sources" in dyn
    assert dyn["selected_sources"] == ["wiki_vector"]


@pytest.mark.asyncio
async def test_intent_analyzer_no_sources():
    """If no data_sources provided, returns empty selected_sources and keeps existing flow."""
    mock_llm = _StubLLM('{"intent": "rag"}')

    state = {
        "messages": [HumanMessage(content="Hello world")],
        "config": {},  # No data sources
    }

    with patch(
        "contextunity.router.modules.models.model_registry.create_llm", return_value=mock_llm
    ):
        result = await detect_intent(state)

    assert "dynamic" in result
    dyn = result["dynamic"]
    assert "selected_sources" in dyn
    assert dyn["selected_sources"] == []
