"""Regression fixtures for the legacy LangChain callback projection."""

from __future__ import annotations

import asyncio
from collections.abc import AsyncIterator

import pytest
from contextunity.core.sdk.provider_usage import ProviderUsageDetails
from langchain_core.callbacks.base import BaseCallbackHandler
from langchain_core.messages import AIMessage, BaseMessage, HumanMessage, SystemMessage
from langchain_core.outputs import LLMResult
from langchain_core.runnables.config import RunnableConfig

from contextunity.router.core.config import RouterConfig
from contextunity.router.modules.models.agentic_guidance import default_agentic_guidance_release
from contextunity.router.modules.models.base import BaseLLM
from contextunity.router.modules.models.invocation_gateway import ModelInvocationContext
from contextunity.router.modules.models.langchain_gateway import (
    create_langchain_model_invocation_gateway,
    invoke_langchain_tool_bound_model,
)
from contextunity.router.modules.models.registry import FallbackModel
from contextunity.router.modules.models.types import (
    ErrorEvent,
    FinalTextEvent,
    ModelError,
    ModelQuotaExhaustedError,
    ModelRequest,
    ModelResponse,
    ModelStreamEvent,
    TextDeltaEvent,
    TextPart,
    UsageEvent,
    UsageStats,
)


class CallbackCapture(BaseCallbackHandler):
    """Collect the current callback's bounded compatibility outputs."""

    def __init__(self) -> None:
        super().__init__()
        self.starts: list[dict[str, object]] = []
        self.ends: list[LLMResult] = []
        self.errors: list[BaseException] = []

    async def on_chat_model_start(
        self,
        serialized: dict[str, object],
        messages: list[list[BaseMessage]],
        **kwargs: object,
    ) -> None:
        self.starts.append(
            {
                "name": serialized.get("name"),
                "messages": messages,
                "invocation_params": kwargs.get("invocation_params"),
            }
        )

    async def on_llm_end(self, response: LLMResult, **kwargs: object) -> None:
        _ = kwargs
        self.ends.append(response)

    async def on_llm_error(self, error: BaseException, **kwargs: object) -> None:
        _ = kwargs
        self.errors.append(error)


class CallbackStubLLM(BaseLLM):
    """Provider fixture with fixed normalized generate and stream usage."""

    def __init__(
        self,
        *,
        failure: BaseException | None = None,
        response_text: str = "provider response",
        with_provider_details: bool = False,
    ) -> None:
        super().__init__(
            provider="openai" if with_provider_details else "test",
            model_name="callback",
        )
        self._failure = failure
        self._response_text = response_text
        self._with_provider_details = with_provider_details

    async def _generate(self, request: ModelRequest) -> ModelResponse:
        _ = request
        if self._failure is not None:
            raise self._failure
        return ModelResponse(
            text=self._response_text,
            usage=UsageStats(
                input_tokens=11,
                output_tokens=7,
                total_tokens=18,
                total_cost=0.000021,
                provider_details=(
                    ProviderUsageDetails(
                        schema_id="openai.responses.usage/v1",
                        values={"openai.cached_input_tokens": 5},
                    )
                    if self._with_provider_details
                    else None
                ),
            ),
            raw_provider=self.provider_info,
        )

    async def _stream(self, request: ModelRequest) -> AsyncIterator[ModelStreamEvent]:
        _ = request
        if self._failure is not None:
            raise self._failure
        yield TextDeltaEvent(delta="provider")
        yield FinalTextEvent(text="provider response")
        yield UsageEvent(
            usage=UsageStats(
                input_tokens=3,
                output_tokens=2,
                total_tokens=5,
                total_cost=0.000009,
                provider_details=(
                    ProviderUsageDetails(
                        schema_id="openai.responses.usage/v1",
                        values={"openai.cached_input_tokens": 2},
                    )
                    if self._with_provider_details
                    else None
                ),
            )
        )


class ToolBoundStub:
    """One deterministic LangChain-bound response."""

    def __init__(self, response_text: str = "tool-bound provider response") -> None:
        self._response_text = response_text
        self.inputs: list[list[BaseMessage]] = []

    async def ainvoke(self, input: list[BaseMessage]) -> BaseMessage:
        self.inputs.append(input)
        return AIMessage(
            content=self._response_text,
            usage_metadata={"input_tokens": 13, "output_tokens": 8, "total_tokens": 21},
            response_metadata={"total_cost": 0.000034},
        )


def _gateway(capture: CallbackCapture):
    return create_langchain_model_invocation_gateway(
        RunnableConfig(callbacks=[capture]),
        display_name="test/callback",
    )


@pytest.mark.asyncio
async def test_callback_gateway_projects_generate_usage_cost_and_prompt_identity() -> None:
    capture = CallbackCapture()
    result = await _gateway(capture).generate(
        CallbackStubLLM(),
        ModelRequest(parts=[TextPart(text="legacy callback prompt")]),
        context=ModelInvocationContext.graph_llm_node(
            prompt_ref="projects/demo/prompts.py::SYSTEM",
            prompt_version="a1b2c3d4",
        ),
    )

    assert result.telemetry.input_tokens == 11
    assert len(capture.starts) == len(capture.ends) == 1
    assert capture.starts[0]["name"] == "test/callback"
    assert capture.starts[0]["invocation_params"] == {
        "prompt_ref": "projects/demo/prompts.py::SYSTEM",
        "prompt_version": "a1b2c3d4",
    }
    token_usage = capture.ends[0].llm_output["token_usage"]
    assert token_usage == {
        "prompt_tokens": 11,
        "completion_tokens": 7,
        "total_tokens": 18,
        "total_cost": 0.000021,
    }
    assert capture.errors == []


@pytest.mark.asyncio
async def test_callback_gateway_projects_stream_usage() -> None:
    capture = CallbackCapture()
    events = [
        event
        async for event in _gateway(capture).stream(
            CallbackStubLLM(),
            ModelRequest(parts=[TextPart(text="legacy callback stream prompt")]),
            context=ModelInvocationContext.graph_llm_node(),
        )
    ]

    assert len(events) == 3
    assert len(capture.starts) == len(capture.ends) == 1
    assert capture.ends[0].llm_output["token_usage"] == {
        "prompt_tokens": 3,
        "completion_tokens": 2,
        "total_tokens": 5,
        "total_cost": 0.000009,
    }


@pytest.mark.asyncio
async def test_callback_gateway_projects_tool_bound_usage_cost() -> None:
    capture = CallbackCapture()
    bound_model = ToolBoundStub()
    result = await invoke_langchain_tool_bound_model(
        bound_model,
        [HumanMessage(content="tool-bound prompt")],
        config=RunnableConfig(callbacks=[capture]),
        model_key="test/tool-bound",
        context=ModelInvocationContext.compiled_agent(
            prompt_ref="projects/demo/prompts.py::TOOL",
            prompt_version="b1c2d3e4",
        ),
    )

    assert result.content == "tool-bound provider response"
    assert len(capture.starts) == len(capture.ends) == 1
    assert isinstance(bound_model.inputs[0][0], SystemMessage)
    assert "Preserve the operator's declared intent" in str(bound_model.inputs[0][0].content)
    assert capture.ends[0].llm_output["token_usage"] == {
        "prompt_tokens": 13,
        "completion_tokens": 8,
        "total_tokens": 21,
        "total_cost": 0.000034,
    }


@pytest.mark.asyncio
async def test_callback_gateway_projects_fallback_provider_attempts() -> None:
    fallback = FallbackModel(
        None,
        ["test/primary", "test/backup"],
        "fallback",
        RouterConfig(),
    )
    fallback._candidates = [
        (
            "test/primary",
            CallbackStubLLM(
                failure=ModelQuotaExhaustedError("raw provider failure", provider_info=None)
            ),
        ),
        ("test/backup", CallbackStubLLM()),
    ]
    capture = CallbackCapture()

    result = await _gateway(capture).generate(
        fallback,
        ModelRequest(parts=[TextPart(text="legacy callback prompt")]),
        context=ModelInvocationContext.graph_llm_node(),
    )

    assert result.response.text == "provider response"
    assert len(capture.starts) == 3
    assert len(capture.errors) == 1
    assert len(capture.ends) == 2
    projected_usage = [end.llm_output["token_usage"] for end in capture.ends]
    assert [usage["total_tokens"] for usage in projected_usage] == [18, 0]
    assert sum(usage["total_cost"] for usage in projected_usage) == pytest.approx(0.000021)


@pytest.mark.asyncio
async def test_callback_gateway_projects_streaming_fallback_provider_attempts() -> None:
    class ErrorEventStreamLLM(CallbackStubLLM):
        async def _stream(self, request: ModelRequest) -> AsyncIterator[ModelStreamEvent]:
            _ = request
            yield ErrorEvent(error="raw provider stream error")

    fallback = FallbackModel(
        None,
        ["test/primary", "test/backup"],
        "fallback",
        RouterConfig(),
    )
    fallback._candidates = [
        ("test/primary", ErrorEventStreamLLM()),
        ("test/backup", CallbackStubLLM()),
    ]
    capture = CallbackCapture()

    events = [
        event
        async for event in _gateway(capture).stream(
            fallback,
            ModelRequest(parts=[TextPart(text="legacy callback prompt")]),
            context=ModelInvocationContext.graph_llm_node(),
        )
    ]

    assert not any(isinstance(event, ErrorEvent) for event in events)
    assert len(capture.starts) == 3
    assert len(capture.errors) == 1
    assert len(capture.ends) == 2
    projected_usage = [end.llm_output["token_usage"] for end in capture.ends]
    assert [usage["total_tokens"] for usage in projected_usage] == [5, 0]
    assert sum(usage["total_cost"] for usage in projected_usage) == pytest.approx(0.000009)


@pytest.mark.asyncio
async def test_tool_bound_rejects_caller_injected_guidance_before_model_io() -> None:
    bound_model = ToolBoundStub()
    release = default_agentic_guidance_release()

    with pytest.raises(ValueError, match="already contains"):
        await invoke_langchain_tool_bound_model(
            bound_model,
            [HumanMessage(content=release.artifact_content)],
            config=None,
            model_key="test/tool-bound",
            context=ModelInvocationContext.compiled_agent(),
        )

    assert bound_model.inputs == []

    split = len(release.artifact_content) // 2
    fragmented_blocks = [
        {"type": "text", "text": release.artifact_content[:split]},
        {"type": "text", "text": release.artifact_content[split:]},
    ]
    with pytest.raises(ValueError, match="already contains"):
        await invoke_langchain_tool_bound_model(
            bound_model,
            [HumanMessage(content=fragmented_blocks)],
            config=None,
            model_key="test/tool-bound",
            context=ModelInvocationContext.compiled_agent(),
        )
    assert bound_model.inputs == []

    with pytest.raises(ValueError, match="already contains"):
        await invoke_langchain_tool_bound_model(
            bound_model,
            [
                AIMessage(
                    content="",
                    tool_calls=[
                        {
                            "name": "review",
                            "args": {"payload": release.artifact_content},
                            "id": "call-guidance",
                        }
                    ],
                )
            ],
            config=None,
            model_key="test/tool-bound",
            context=ModelInvocationContext.compiled_agent(),
        )
    assert bound_model.inputs == []

    with pytest.raises(ValueError, match="already contains"):
        await invoke_langchain_tool_bound_model(
            bound_model,
            [
                AIMessage(
                    content="",
                    tool_calls=[
                        {
                            "name": release.artifact_content,
                            "args": {},
                            "id": "call-guidance-name",
                        }
                    ],
                )
            ],
            config=None,
            model_key="test/tool-bound",
            context=ModelInvocationContext.compiled_agent(),
        )
    assert bound_model.inputs == []

    with pytest.raises(ValueError, match="already contains"):
        await invoke_langchain_tool_bound_model(
            bound_model,
            [HumanMessage(content="tool input", id=release.artifact_content)],
            config=None,
            model_key="test/tool-bound",
            context=ModelInvocationContext.compiled_agent(),
        )
    assert bound_model.inputs == []

    with pytest.raises(ValueError, match="caller-owned guidance policy"):
        await invoke_langchain_tool_bound_model(
            bound_model,
            [HumanMessage(content="tool input", additional_kwargs={"purpose": "probe"})],
            config=None,
            model_key="test/tool-bound",
            context=ModelInvocationContext.compiled_agent(),
        )
    assert bound_model.inputs == []


@pytest.mark.asyncio
async def test_tool_bound_rejects_message_scan_bound_exhaustion_before_model_io() -> None:
    bound_model = ToolBoundStub()
    nested: object = "leaf"
    for _ in range(34):
        nested = {"payload": nested}

    for payload in (nested, ["value"] * 4097):
        with pytest.raises(ValueError, match="guidance scan bounds"):
            await invoke_langchain_tool_bound_model(
                bound_model,
                [HumanMessage(content="tool input", additional_kwargs={"payload": payload})],
                config=None,
                model_key="test/tool-bound",
                context=ModelInvocationContext.compiled_agent(),
            )
    assert bound_model.inputs == []


@pytest.mark.asyncio
async def test_tool_bound_gateway_preserves_valid_langchain_content_blocks() -> None:
    class ContentBlockToolBoundStub:
        async def ainvoke(self, input: list[BaseMessage]) -> BaseMessage:
            _ = input
            return AIMessage(content=[{"type": "text", "text": "provider block response"}])

    capture = CallbackCapture()
    result = await invoke_langchain_tool_bound_model(
        ContentBlockToolBoundStub(),
        [HumanMessage(content="tool-bound prompt")],
        config=RunnableConfig(callbacks=[capture]),
        model_key="anthropic/claude",
        context=ModelInvocationContext.compiled_agent(),
    )

    assert isinstance(result, AIMessage)
    assert result.content == [{"type": "text", "text": "provider block response"}]
    assert len(capture.starts) == len(capture.ends) == 1


@pytest.mark.asyncio
async def test_callback_payloads_never_include_raw_model_or_tool_content() -> None:
    system_sentinel = "SYSTEM_SECRET_SENTINEL_7ad9"
    user_sentinel = "USER_SECRET_SENTINEL_91c2"
    tool_sentinel = "TOOL_SECRET_SENTINEL_4ef3"
    response_sentinel = "RESPONSE_SECRET_SENTINEL_b805"
    capture = CallbackCapture()

    await _gateway(capture).generate(
        CallbackStubLLM(response_text=response_sentinel),
        ModelRequest(system=system_sentinel, parts=[TextPart(text=user_sentinel)]),
        context=ModelInvocationContext.graph_llm_node(
            prompt_ref="projects/demo/prompts.py::SAFE",
            prompt_version="privacy-v1",
        ),
    )
    await invoke_langchain_tool_bound_model(
        ToolBoundStub(response_text=response_sentinel),
        [HumanMessage(content=tool_sentinel)],
        config=RunnableConfig(callbacks=[capture]),
        model_key="test/tool-bound",
        context=ModelInvocationContext.compiled_agent(
            prompt_ref="projects/demo/prompts.py::TOOL",
            prompt_version="privacy-tool-v1",
        ),
    )

    callback_payload = repr((capture.starts, capture.ends))
    for sentinel in (system_sentinel, user_sentinel, tool_sentinel, response_sentinel):
        assert sentinel not in callback_payload
    assert "test/callback" in callback_payload
    assert "test/tool-bound" in callback_payload
    assert "privacy-v1" in callback_payload
    assert "privacy-tool-v1" in callback_payload
    assert "total_tokens" in callback_payload
    assert "total_cost" in callback_payload


@pytest.mark.asyncio
async def test_callback_gateway_stream_preserves_final_provider_details_once() -> None:
    capture = CallbackCapture()
    events = [
        event
        async for event in _gateway(capture).stream(
            CallbackStubLLM(with_provider_details=True),
            ModelRequest(parts=[TextPart(text="never exported")]),
            context=ModelInvocationContext.graph_llm_node(),
        )
    ]

    callback_payload = capture.ends[0].llm_output
    assert callback_payload is not None
    assert callback_payload["provider_usage_details"] == {
        "schema_id": "openai.responses.usage/v1",
        "values": {"openai.cached_input_tokens": 2},
    }
    assert sum(isinstance(event, UsageEvent) for event in events) == 1


@pytest.mark.asyncio
async def test_callback_gateway_preserves_only_admitted_provider_details() -> None:
    capture = CallbackCapture()

    await _gateway(capture).generate(
        CallbackStubLLM(with_provider_details=True),
        ModelRequest(parts=[TextPart(text="never exported")]),
        context=ModelInvocationContext.graph_llm_node(),
    )

    callback_payload = capture.ends[0].llm_output
    assert callback_payload is not None
    assert callback_payload["provider_usage_details"] == {
        "schema_id": "openai.responses.usage/v1",
        "values": {"openai.cached_input_tokens": 5},
    }
    assert "never exported" not in repr(capture.ends)


@pytest.mark.asyncio
@pytest.mark.parametrize("failure", [ConnectionError("provider detail"), asyncio.CancelledError()])
async def test_callback_gateway_projects_a_redacted_terminal_error(
    failure: BaseException,
) -> None:
    capture = CallbackCapture()

    with pytest.raises(type(failure)):
        await _gateway(capture).generate(
            CallbackStubLLM(failure=failure),
            ModelRequest(parts=[TextPart(text="legacy callback error prompt")]),
            context=ModelInvocationContext.graph_llm_node(),
        )

    expected_attempts = 1 if isinstance(failure, asyncio.CancelledError) else 2
    assert len(capture.starts) == len(capture.errors) == expected_attempts
    if isinstance(failure, asyncio.CancelledError):
        assert isinstance(capture.errors[0], asyncio.CancelledError)
    else:
        assert str(capture.errors[0]) == "Model invocation failed"
    assert "provider detail" not in repr(capture.errors)


@pytest.mark.parametrize(
    "usage_metadata",
    (
        {"input_tokens": None, "output_tokens": 8, "total_tokens": 8},
        {"input_tokens": "13", "output_tokens": 8, "total_tokens": 21},
        {"input_tokens": -1, "output_tokens": 8, "total_tokens": 7},
        {"input_tokens": True, "output_tokens": 8, "total_tokens": 9},
    ),
)
def test_tool_bound_usage_rejects_missing_or_invalid_token_values(
    usage_metadata: dict[str, object],
) -> None:
    """Malformed LangChain usage fails closed instead of raising ``TypeError``."""
    from contextunity.router.modules.models.langchain_gateway import _usage_from_message

    message = AIMessage.model_construct(content="provider response", usage_metadata=usage_metadata)

    with pytest.raises(ModelError, match="Tool-bound model usage is invalid"):
        _usage_from_message(message)


def test_langchain_usage_preserves_declared_anthropic_details() -> None:
    from contextunity.router.modules.models.langchain_gateway import _usage_from_message

    message = AIMessage(
        content="provider response",
        usage_metadata={
            "input_tokens": 20,
            "output_tokens": 5,
            "total_tokens": 25,
            "input_token_details": {
                "cache_read": 10,
                "cache_creation": 2,
                "ephemeral_5m_input_tokens": 2,
            },
        },
    )

    usage = _usage_from_message(message, provider="anthropic")

    assert usage is not None
    assert usage.provider_details is not None
    assert usage.provider_details.schema_id == "anthropic.messages.usage/v1"
    assert usage.provider_details.values == {
        "anthropic.cache_read_input_tokens": 10,
        "anthropic.cache_creation_input_tokens": 2,
        "anthropic.cache_creation.ephemeral_5m_input_tokens": 2,
    }


def test_langchain_usage_keeps_unsupported_details_absent() -> None:
    from contextunity.router.modules.models.langchain_gateway import _usage_from_message

    message = AIMessage(
        content="provider response",
        usage_metadata={
            "input_tokens": 3,
            "output_tokens": 2,
            "total_tokens": 5,
            "input_token_details": {"future_raw_counter": 1},
        },
    )

    usage = _usage_from_message(message, provider="anthropic")

    assert usage is not None
    assert usage.provider_details is None


def test_langchain_usage_rejects_invalid_declared_detail_before_gateway_io_projection() -> None:
    from contextunity.router.modules.models.langchain_gateway import _usage_from_message

    message = AIMessage.model_construct(
        content="provider response",
        usage_metadata={
            "input_tokens": 3,
            "output_tokens": 2,
            "total_tokens": 5,
            "input_token_details": {"cache_read": True},
        },
    )

    with pytest.raises(ModelError, match="Tool-bound model usage is invalid"):
        _usage_from_message(message, provider="anthropic")
