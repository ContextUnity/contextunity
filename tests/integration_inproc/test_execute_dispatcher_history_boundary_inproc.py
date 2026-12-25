"""``ExecuteDispatcher`` serializes only messages classified as this request's response."""

from __future__ import annotations

from collections.abc import Sequence

import contextunity.router.service.mixins.execution.dispatcher as dispatcher_module
import pytest
from contextunity.core import ContextUnit, TokenBuilder
from contextunity.core.types import ContextUnitPayload
from contextunity.router.cortex.dispatcher_agent.types import DispatcherState
from langchain_core.messages import AIMessage, HumanMessage

from tests.integration_inproc.dispatcher_authorization_support import (
    PROJECT_ID,
    allow_shield,
    dispatcher_state,
    execute_dispatcher,
    execution_token,
    registered_router,
)

pytestmark = pytest.mark.inproc


async def _response_payload(
    token_builder: TokenBuilder,
    monkeypatch: pytest.MonkeyPatch,
    *,
    request: list[str],
    result: Sequence[HumanMessage | AIMessage],
    trace_id: str,
) -> ContextUnitPayload:
    """Send ``request`` while the faked dispatcher answers with ``result``."""

    async def answer(**kwargs: object) -> DispatcherState:
        return dispatcher_state(kwargs, trace_id=trace_id, messages=result)

    async with registered_router(token_builder, monkeypatch) as router:
        monkeypatch.setattr(dispatcher_module, "invoke_dispatcher", answer)
        response = await execute_dispatcher(
            router,
            PROJECT_ID,
            execution_token(token_builder),
            messages=[{"role": "user", "content": content} for content in request],
        )
    return ContextUnit.from_protobuf(response).payload


@pytest.mark.asyncio
async def test_execute_dispatcher_generated_rpc_omits_prior_conversation_history(
    token_builder: TokenBuilder,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Generated ExecuteDispatcher returns only messages from this request."""
    monkeypatch.setattr(dispatcher_module, "check_user_input", allow_shield)
    payload = await _response_payload(
        token_builder,
        monkeypatch,
        request=["prior checkpoint message", "authorization ordering probe"],
        result=[
            HumanMessage(content="prior checkpoint message"),
            HumanMessage(content="authorization ordering probe"),
            AIMessage(content="current request response"),
        ],
        trace_id="inproc-dispatcher-history",
    )

    assert payload["messages"] == [{"role": "ai", "content": "current request response"}]
    assert "prior checkpoint message" not in str(payload["messages"])
    assert "authorization ordering probe" not in str(payload["messages"])


@pytest.mark.asyncio
@pytest.mark.parametrize("boundary_state", ["transformed", "absent"])
async def test_execute_dispatcher_generated_rpc_fails_closed_without_current_request_boundary(
    boundary_state: str,
    token_builder: TokenBuilder,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Generated ExecuteDispatcher never serializes unclassified result history."""
    prior_content = "prior checkpoint must not leak"
    current_content = "current request must not leak"
    unclassified_content = "unclassified result must not leak"
    result: list[HumanMessage | AIMessage] = [HumanMessage(content=prior_content)]
    if boundary_state == "transformed":
        result.append(HumanMessage(content=f"{current_content} transformed"))
    result.append(AIMessage(content=unclassified_content))
    monkeypatch.setattr(dispatcher_module, "check_user_input", allow_shield)
    payload = await _response_payload(
        token_builder,
        monkeypatch,
        request=[prior_content, current_content],
        result=result,
        trace_id="inproc-dispatcher-unclassified-history",
    )

    assert payload["messages"] == []
    serialized_messages = str(payload["messages"])
    assert prior_content not in serialized_messages
    assert current_content not in serialized_messages
    assert unclassified_content not in serialized_messages


@pytest.mark.asyncio
async def test_execute_dispatcher_generated_rpc_fails_closed_with_empty_request_messages(
    token_builder: TokenBuilder,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """An empty request has no response-history boundary to authorize output."""
    prior_content = "prior history must not leak to empty request"
    unclassified_content = "unclassified result must not leak to empty request"
    payload = await _response_payload(
        token_builder,
        monkeypatch,
        request=[],
        result=[HumanMessage(content=prior_content), AIMessage(content=unclassified_content)],
        trace_id="inproc-dispatcher-empty-request-history",
    )

    assert payload["messages"] == []
    serialized_messages = str(payload["messages"])
    assert prior_content not in serialized_messages
    assert unclassified_content not in serialized_messages
