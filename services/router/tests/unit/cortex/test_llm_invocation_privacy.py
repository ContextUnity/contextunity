"""LLM-node prompt privacy tests."""

from __future__ import annotations

from collections.abc import AsyncIterator

import pytest
from contextunity.core.tokens import TokenBuilder

from contextunity.router.core.context import reset_current_access_token, set_current_access_token
from contextunity.router.cortex.compiler.node_executors.llm_invocation import (
    generate_with_node_privacy,
)
from contextunity.router.cortex.types import require_graph_state
from contextunity.router.modules.models.base import BaseLLM
from contextunity.router.modules.models.invocation_gateway import ModelInvocationContext
from contextunity.router.modules.models.types import (
    ModelRequest,
    ModelResponse,
    ModelStreamEvent,
    TextDeltaEvent,
    TextPart,
)


class CapturingProvider(BaseLLM):
    """Typed provider accepted by the public LLM invocation boundary."""

    def __init__(self) -> None:
        super().__init__(provider="fake", model_name="masked-request")
        self.requests: list[ModelRequest] = []

    async def _generate(self, request: ModelRequest) -> ModelResponse:
        self.requests.append(request)
        text_part = request.parts[0]
        assert isinstance(text_part, TextPart)
        return ModelResponse(text=text_part.text, raw_provider=self.provider_info)

    async def _stream(self, request: ModelRequest) -> AsyncIterator[ModelStreamEvent]:
        _ = request
        if False:
            yield TextDeltaEvent(text="")


@pytest.mark.asyncio
async def test_node_privacy_masks_provider_request() -> None:
    token = TokenBuilder().mint_root(
        user_ctx={"user_id": "test-user"},
        permissions=["privacy:anonymize", "privacy:deanonymize"],
        ttl_s=3600,
        allowed_tenants=["default"],
    )
    token_ref = set_current_access_token(token)
    provider = CapturingProvider()

    try:
        response = await generate_with_node_privacy(
            provider,
            ModelRequest(parts=[TextPart(text="Лікар Іван Петренко, john@example.com")]),
            None,
            invocation_context=ModelInvocationContext.graph_llm_node(),
            node_name="planner",
            state=require_graph_state({"metadata": {"session_id": "test-session"}}),
        )
    finally:
        reset_current_access_token(token_ref)

    assert len(provider.requests) == 1
    sent_part = provider.requests[0].parts[0]
    assert isinstance(sent_part, TextPart)
    assert "Іван Петренко" not in sent_part.text
    assert "john@example.com" not in sent_part.text
    assert "Іван Петренко" in response.text
    assert "john@example.com" in response.text


pytestmark = pytest.mark.ordinary
