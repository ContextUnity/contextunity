"""Regression fixtures for the legacy LangChain callback projection."""

from __future__ import annotations

import asyncio
from collections.abc import AsyncIterator

import pytest
from contextunity.core.manifest.router import RetryPolicy
from contextunity.core.sdk.provider_usage import ProviderUsageDetails
from langchain_core.callbacks.base import BaseCallbackHandler
from langchain_core.messages import AIMessage, BaseMessage, HumanMessage, SystemMessage
from langchain_core.outputs import LLMResult
from langchain_core.runnables.config import RunnableConfig

from contextunity.router.core.config import RouterConfig
from contextunity.router.modules.models.agentic_guidance import default_agentic_guidance_release
from contextunity.router.modules.models.base import BaseLLM
from contextunity.router.modules.models.invocation_gateway import (
    ModelInvocationContext,
    ModelInvocationResult,
)
from contextunity.router.modules.models.langchain_gateway import (
    create_langchain_model_invocation_gateway,
    invoke_langchain_tool_bound_model,
)
from contextunity.router.modules.models.registry import ModelRegistry
from contextunity.router.modules.models.types import (
    ErrorEvent,
    FinalTextEvent,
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
        self.failure = failure
        self.response_text = response_text
        self.with_provider_details = with_provider_details

    async def _generate(self, request: ModelRequest) -> ModelResponse:
        _ = request
        if self.failure is not None:
            raise self.failure
        return ModelResponse(
            text=self.response_text,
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
                    if self.with_provider_details
                    else None
                ),
            ),
            raw_provider=self.provider_info,
        )

    async def _stream(self, request: ModelRequest) -> AsyncIterator[ModelStreamEvent]:
        _ = request
        if self.failure is not None:
            raise self.failure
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
                    if self.with_provider_details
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
    assert result.telemetry.output_tokens == 7
    assert result.telemetry.total_tokens == 18
    assert result.telemetry.cost_micros == 21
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

    assert result is not None
    assert len(capture.starts) == len(capture.ends) == 1
    assert isinstance(bound_model.inputs[0][0], SystemMessage)
    assert bound_model.inputs


@pytest.mark.asyncio
async def test_callback_gateway_projects_native_pool_provider_attempts() -> None:
    registry = ModelRegistry()

    @registry.register_llm("test", "primary")
    class Primary(CallbackStubLLM):
        def __init__(self, config: RouterConfig, **kwargs: object) -> None:
            del config, kwargs
            super().__init__(
                failure=ModelQuotaExhaustedError("raw provider failure", provider_info=None)
            )

    @registry.register_llm("test", "backup")
    class Backup(CallbackStubLLM):
        def __init__(self, config: RouterConfig, **kwargs: object) -> None:
            del config, kwargs
            super().__init__()

    _ = Primary, Backup
    candidates = registry.resolve_llm_candidates(
        "test/primary", fallback_keys=["test/backup"], config=RouterConfig()
    )
    capture = CallbackCapture()

    result = await _gateway(capture).generate_pool(
        candidates,
        ModelRequest(parts=[TextPart(text="legacy callback prompt")]),
        context=ModelInvocationContext.graph_llm_node(),
        strategy="fallback",
        retry_policy=RetryPolicy(max_attempts=1, backoff="none"),
    )

    assert isinstance(result, ModelInvocationResult)
    assert result.response.text == "provider response"
    assert len(capture.starts) == 2
    assert len(capture.errors) == 1
    assert len(capture.ends) == 1


@pytest.mark.asyncio
async def test_callback_gateway_projects_native_stream_error_and_closes_provider() -> None:
    class ErrorEventStreamLLM(CallbackStubLLM):
        def __init__(self) -> None:
            super().__init__()
            self.closed: bool = False
            closed_providers.append(self)

        async def _stream(self, request: ModelRequest) -> AsyncIterator[ModelStreamEvent]:
            _ = request
            try:
                yield ErrorEvent(error="raw provider stream error")
                yield TextDeltaEvent(delta="must not escape")
            finally:
                self.closed = True

    closed_providers: list[ErrorEventStreamLLM] = []
    registry = ModelRegistry()

    @registry.register_llm("test", "primary")
    class Primary(ErrorEventStreamLLM):
        def __init__(self, config: RouterConfig, **kwargs: object) -> None:
            del config, kwargs
            super().__init__()

    _ = Primary
    model = registry.create_llm("test/primary", config=RouterConfig())
    assert isinstance(model, Primary)
    capture = CallbackCapture()

    events = [
        event
        async for event in _gateway(capture).stream(
            model,
            ModelRequest(parts=[TextPart(text="legacy callback prompt")]),
            context=ModelInvocationContext.graph_llm_node(),
        )
    ]

    assert len(events) == 1
    assert isinstance(events[0], ErrorEvent)
    assert len(capture.starts) == 1
    assert len(capture.errors) == 1
    assert capture.ends == []
    assert closed_providers[0].closed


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

    assert sum(isinstance(event, UsageEvent) for event in events) == 1


@pytest.mark.asyncio
async def test_callback_gateway_preserves_only_admitted_provider_details() -> None:
    capture = CallbackCapture()

    await _gateway(capture).generate(
        CallbackStubLLM(with_provider_details=True),
        ModelRequest(parts=[TextPart(text="never exported")]),
        context=ModelInvocationContext.graph_llm_node(),
    )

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


pytestmark = pytest.mark.ordinary
