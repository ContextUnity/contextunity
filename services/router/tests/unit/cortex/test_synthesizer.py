"""Tests for synthesizer node (Phase 6.4)."""

from collections.abc import AsyncIterator
from unittest.mock import patch

import pytest

from contextunity.router.cortex.compiler.platform_tools.synthesizer import (
    synthesize_results,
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
    def __init__(self, response: ModelResponse) -> None:
        super().__init__(provider="test", model_name="synthesizer")
        self.response = response
        self.requests: list[ModelRequest] = []

    async def _generate(self, request: ModelRequest) -> ModelResponse:
        self.requests.append(request)
        return self.response

    async def _stream(self, request: ModelRequest) -> AsyncIterator[ModelStreamEvent]:
        _ = request
        yield FinalTextEvent(text="")


@pytest.mark.asyncio
async def test_synthesizer_passes_through_if_no_results():
    """If there are no results to synthesize, it returns a placeholder."""
    state = {"intermediate_results": {}}
    result = await synthesize_results(state)
    assert "synthesizer" in result["intermediate_results"]
    assert result["intermediate_results"]["synthesizer"] == "No results to synthesize."


@pytest.mark.asyncio
async def test_synthesizer_merges_multiple_results():
    """Given results from multiple sources, it merges them using an LLM."""
    state = {
        "intermediate_results": {"fanout_outputs": ["result A", "result B"]},
        "__manifest_node_config__": {"model": "my_model"},
    }

    mock_llm = _StubLLM(
        ModelResponse(
            text="Merged AB!",
            raw_provider=ProviderInfo(
                provider="test",
                model_name="synthesizer",
                model_key="test/synthesizer",
            ),
        )
    )

    with patch(
        "contextunity.router.modules.models.model_registry.create_llm", return_value=mock_llm
    ):
        result = await synthesize_results(state)

    assert len(mock_llm.requests) == 1
    assert "synthesized_output" in result["intermediate_results"]
    assert result["intermediate_results"]["synthesized_output"] == "Merged AB!"
