"""Model-owned text-stream completion and gateway compatibility contracts."""

from __future__ import annotations

import ast
import asyncio
from collections.abc import AsyncIterator
from inspect import getsource
from textwrap import dedent
from typing import Protocol, override, runtime_checkable

import pytest

from contextunity.router.core.config import RouterConfig
from contextunity.router.modules.models.base import AsyncClosableModelStream
from contextunity.router.modules.models.invocation_gateway import (
    ModelInvocationContext,
    ModelInvocationGateway,
    SafeModelTelemetryRecord,
)
from contextunity.router.modules.models.registry import ModelRegistry
from contextunity.router.modules.models.types import (
    ErrorEvent,
    FinalTextEvent,
    ModelError,
    ModelRequest,
    ModelResponse,
    ModelStreamEvent,
    TextDeltaEvent,
    UsageEvent,
    UsageStats,
)

from ...models.test_base_classifier import BudgetReservationStreamLLM
from ...models.test_base_model import ControlledModel, request
from ...models.test_invocation_fallback_gateway import Capture, gateway

pytestmark = [pytest.mark.ordinary, pytest.mark.asyncio]


@runtime_checkable
class CompletionStream(Protocol):
    """Per-invocation model state and completion exposed to the gateway."""

    def __aiter__(self) -> AsyncIterator[ModelStreamEvent]: ...

    async def __anext__(self) -> ModelStreamEvent: ...

    async def aclose(self) -> None: ...

    @property
    def state(self) -> str: ...

    @property
    def response(self) -> ModelResponse | None: ...


class ResponseCapture(Capture):
    """Retain the response delivered to the terminal observer port."""

    def __init__(self) -> None:
        super().__init__()
        self.responses: list[ModelResponse] = []

    @override
    async def on_succeeded(self, record: SafeModelTelemetryRecord, response: ModelResponse) -> None:
        self.responses.append(response)
        await super().on_succeeded(record, response)


def _register_tracking_provider(
    registry: ModelRegistry,
    model_name: str,
    events: tuple[ModelStreamEvent, ...],
    providers: list[ControlledModel],
    close_counts: dict[str, int],
    close_errors: dict[str, Exception] | None = None,
) -> None:
    class RegisteredProvider(ControlledModel):
        def __init__(self, config: RouterConfig, **kwargs: object) -> None:
            del config, kwargs
            super().__init__(stream_events=events)
            providers.append(self)

        @override
        async def _stream(self, request: ModelRequest) -> AsyncIterator[ModelStreamEvent]:
            self.requests.append(request)
            try:
                for event in events:
                    yield event
            finally:
                self.stream_closed = True
                close_counts[model_name] += 1
                if close_errors is not None and model_name in close_errors:
                    raise close_errors[model_name]

    registry.register_llm("controlled", model_name)(RegisteredProvider)


async def test_gateway_delegates_text_and_usage_ownership_to_model_stream() -> None:
    tree = ast.parse(dedent(getsource(ModelInvocationGateway.stream_attempt)))
    concrete_event_dispatch = {
        node.id
        for node in ast.walk(tree)
        if isinstance(node, ast.Name)
        and node.id in {"TextDeltaEvent", "FinalTextEvent", "UsageEvent"}
    }
    event_names = {
        node.target.id
        for node in ast.walk(tree)
        if isinstance(node, ast.AsyncFor) and isinstance(node.target, ast.Name)
    }
    event_payload_reads = {
        node.attr
        for node in ast.walk(tree)
        if isinstance(node, ast.Attribute)
        and isinstance(node.value, ast.Name)
        and node.value.id in event_names
        and node.attr in {"text", "delta", "usage"}
    }
    assert concrete_event_dispatch == set(), "gateway must consume model-owned completion"
    assert event_payload_reads == set(), "gateway must not rebuild text/usage from stream events"


@pytest.mark.parametrize(
    ("events", "expected_text"),
    [
        pytest.param((), "", id="empty-eof"),
        pytest.param(
            (TextDeltaEvent(delta="one"), TextDeltaEvent(delta=" two")),
            "one two",
            id="deltas-without-final",
        ),
        pytest.param(
            (
                TextDeltaEvent(delta="discarded long draft"),
                FinalTextEvent(text="final"),
                TextDeltaEvent(delta=" tail"),
            ),
            "final tail",
            id="final-overwrites-then-deltas-append",
        ),
        pytest.param(
            (FinalTextEvent(text="first"), FinalTextEvent(text="last")),
            "last",
            id="last-final-wins",
        ),
    ],
)
async def test_base_stream_owns_completion_after_forwarding_exact_events(
    events: tuple[ModelStreamEvent, ...], expected_text: str
) -> None:
    model = ControlledModel(stream_events=events)
    stream = model.stream(request())
    assert model.requests == []

    observed = [event async for event in stream]

    assert len(observed) == len(events)
    assert all(actual is original for actual, original in zip(observed, events, strict=True))
    assert model.requests == [request()]
    assert model.stream_closed
    assert isinstance(stream, CompletionStream), "BaseLLM.stream must own its completion"
    assert stream.state == "COMPLETE"
    response = stream.response
    assert response is not None
    assert response.text == expected_text
    assert response.usage is None
    assert response.raw_provider == model.provider_info
    await stream.aclose()
    assert stream.response is response


async def test_stream_state_waits_for_eof_and_retains_last_usage_without_synthetic_final() -> None:
    usage = UsageStats(input_tokens=1_000_000, output_tokens=1_000_000)
    last_usage = UsageStats(input_tokens=2, output_tokens=3, total_cost=0.123)
    events = (
        TextDeltaEvent(delta="text"),
        UsageEvent(usage=usage),
        UsageEvent(usage=last_usage),
    )
    model = ControlledModel(stream_events=events)
    stream = model.stream(request())
    assert isinstance(stream, CompletionStream)
    assert stream.state == "START"
    assert stream.response is None
    assert model.requests == []

    assert await anext(stream) is events[0]
    assert stream.state == "CHUNK"
    assert stream.response is None
    assert await anext(stream) is events[1]
    assert stream.state == "USAGE"
    assert usage.total_cost == 0.95
    assert stream.response is None
    assert await anext(stream) is events[2]
    assert last_usage.total_cost == 0.123
    with pytest.raises(StopAsyncIteration):
        await anext(stream)

    assert stream.state == "COMPLETE"
    assert stream.response is not None
    assert stream.response.text == "text"
    assert stream.response.usage is last_usage
    assert model.stream_closed


async def test_interleaved_streams_on_one_model_have_independent_completion() -> None:
    event = TextDeltaEvent(delta="once")
    model = ControlledModel(stream_events=(event,))
    first = model.stream(request())
    second = model.stream(request())
    assert isinstance(first, CompletionStream)
    assert isinstance(second, CompletionStream)
    assert first is not second

    assert await anext(first) is event
    assert first.state == "CHUNK"
    assert second.state == "START"
    assert second.response is None
    assert [item async for item in second] == [event]
    assert second.state == "COMPLETE"
    assert first.response is None
    assert [item async for item in first] == []
    assert first.response is not None
    assert second.response is not None
    assert first.response is not second.response
    assert first.response.text == second.response.text == "once"


@pytest.mark.parametrize("start_provider", [False, True], ids=["unstarted", "after-delta"])
async def test_early_close_is_lazy_idempotent_and_has_no_success_completion(
    start_provider: bool,
) -> None:
    unused_usage = UsageStats(input_tokens=1_000_000, output_tokens=1_000_000)
    delta = TextDeltaEvent(delta="partial")
    model = ControlledModel(stream_events=(delta, UsageEvent(usage=unused_usage)))
    stream = model.stream(request())
    assert isinstance(stream, AsyncClosableModelStream)
    if start_provider:
        assert await anext(stream) is delta
    await stream.aclose()
    await stream.aclose()

    assert model.requests == ([request()] if start_provider else [])
    assert model.stream_closed is start_provider
    assert unused_usage.total_cost is None
    assert [event async for event in stream] == []
    assert isinstance(stream, CompletionStream)
    assert stream.response is None


async def test_direct_model_forwards_post_error_events_without_success_completion() -> None:
    events = (
        TextDeltaEvent(delta="before"),
        ErrorEvent(error="provider rejected"),
        TextDeltaEvent(delta="after"),
    )
    model = ControlledModel(stream_events=events)
    stream = model.stream(request())

    observed = [event async for event in stream]

    assert all(actual is original for actual, original in zip(observed, events, strict=True))
    assert model.stream_closed
    assert isinstance(stream, CompletionStream)
    assert stream.state == "ERROR"
    assert stream.response is None


async def test_public_fallback_stream_preserves_model_owned_completion() -> None:
    usage = UsageStats(input_tokens=1, output_tokens=2, total_cost=0.01)
    events = (
        TextDeltaEvent(delta="draft"),
        FinalTextEvent(text="answer"),
        UsageEvent(usage=usage),
    )
    providers: list[ControlledModel] = []
    registry = ModelRegistry()

    @registry.register_llm("controlled", "primary")
    @registry.register_llm("controlled", "backup")
    class RegisteredProvider(ControlledModel):
        def __init__(self, config: RouterConfig, **kwargs: object) -> None:
            del config, kwargs
            super().__init__(stream_events=events)
            providers.append(self)

    _ = RegisteredProvider
    fallback = registry.get_llm_with_fallback(
        "controlled/primary", fallback_keys=["controlled/backup"], config=RouterConfig()
    )
    stream = fallback.stream(request())
    assert providers == []

    observed = [event async for event in stream]

    assert len(observed) == len(events)
    assert all(actual is original for actual, original in zip(observed, events, strict=True))
    assert len(providers) == 2
    assert providers[0].requests == [request()]
    assert providers[0].stream_closed
    assert providers[1].requests == []
    assert not providers[1].stream_closed
    assert isinstance(stream, CompletionStream), "fallback must inherit the model-owned stream"
    assert stream.state == "COMPLETE"
    response = stream.response
    assert response is not None
    assert response.text == "answer"
    assert response.usage is usage
    assert response.raw_provider == fallback.provider_info
    await stream.aclose()
    assert stream.response is response


async def test_public_fallback_early_close_closes_selected_provider_once() -> None:
    first = TextDeltaEvent(delta="partial")
    later = TextDeltaEvent(delta="must not escape")
    providers: list[ControlledModel] = []
    close_counts = {"primary": 0, "backup": 0}
    registry = ModelRegistry()
    _register_tracking_provider(registry, "primary", (first, later), providers, close_counts)
    _register_tracking_provider(
        registry, "backup", (TextDeltaEvent(delta="backup"),), providers, close_counts
    )
    fallback = registry.get_llm_with_fallback(
        "controlled/primary", fallback_keys=["controlled/backup"], config=RouterConfig()
    )

    stream = fallback.stream(request())
    assert providers == []
    assert isinstance(stream, CompletionStream)
    assert await anext(stream) is first
    assert len(providers) == 2
    assert providers[0].requests == [request()]
    assert providers[1].requests == []

    await stream.aclose()
    await stream.aclose()

    assert close_counts == {"primary": 1, "backup": 0}
    assert providers[0].stream_closed
    assert not providers[1].stream_closed
    assert stream.response is None
    assert await anext(stream, None) is None


async def test_public_fallback_propagates_close_failure_without_starting_backup() -> None:
    first = TextDeltaEvent(delta="partial")
    providers: list[ControlledModel] = []
    close_counts = {"primary": 0, "backup": 0}
    cleanup_error = RuntimeError("provider close failed: primary")
    registry = ModelRegistry()
    _register_tracking_provider(
        registry,
        "primary",
        (first, TextDeltaEvent(delta="must not escape")),
        providers,
        close_counts,
        close_errors={"primary": cleanup_error},
    )
    _register_tracking_provider(
        registry, "backup", (TextDeltaEvent(delta="backup"),), providers, close_counts
    )
    fallback = registry.get_llm_with_fallback(
        "controlled/primary", fallback_keys=["controlled/backup"], config=RouterConfig()
    )
    stream = fallback.stream(request())
    assert isinstance(stream, CompletionStream)
    assert await anext(stream) is first

    with pytest.raises(RuntimeError, match="provider close failed: primary") as raised:
        await stream.aclose()
    await stream.aclose()

    assert raised.value is cleanup_error
    assert close_counts == {"primary": 1, "backup": 0}
    assert providers[0].requests == [request()]
    assert providers[1].requests == []
    assert providers[0].stream_closed
    assert not providers[1].stream_closed
    assert stream.response is None
    assert await anext(stream, None) is None


async def test_public_fallback_closes_error_event_provider_before_backup() -> None:
    primary_events = (ErrorEvent(error="primary rejected"), TextDeltaEvent(delta="must not escape"))
    backup_events = (TextDeltaEvent(delta="backup"), FinalTextEvent(text="backup answer"))
    providers: list[ControlledModel] = []
    close_counts = {"primary": 0, "backup": 0}
    registry = ModelRegistry()
    _register_tracking_provider(registry, "primary", primary_events, providers, close_counts)
    _register_tracking_provider(registry, "backup", backup_events, providers, close_counts)
    fallback = registry.get_llm_with_fallback(
        "controlled/primary", fallback_keys=["controlled/backup"], config=RouterConfig()
    )
    stream = fallback.stream(request())

    observed = [event async for event in stream]

    assert all(actual is expected for actual, expected in zip(observed, backup_events, strict=True))
    assert close_counts == {"primary": 1, "backup": 1}
    assert providers[0].requests == [request()]
    assert providers[1].requests == [request()]
    assert providers[0].stream_closed
    assert providers[1].stream_closed
    assert isinstance(stream, CompletionStream)
    assert stream.response is not None
    assert stream.response.text == "backup answer"


async def test_gateway_observer_receives_final_overwrite_later_delta_and_last_usage() -> None:
    usage = UsageStats(input_tokens=1, output_tokens=2, total_cost=0.01)
    last_usage = UsageStats(input_tokens=3, output_tokens=4, total_cost=0.02)
    events = (
        TextDeltaEvent(delta="long discarded draft"),
        UsageEvent(usage=usage),
        FinalTextEvent(text="answer"),
        TextDeltaEvent(delta=" tail"),
        UsageEvent(usage=last_usage),
    )
    model = ControlledModel(stream_events=events)
    observer = ResponseCapture()

    observed = [
        event
        async for event in gateway(observer).stream(
            model, request(), context=ModelInvocationContext.platform_generation()
        )
    ]

    assert all(actual is original for actual, original in zip(observed, events, strict=True))
    assert len(observer.started) == len(observer.succeeded) == len(observer.responses) == 1
    assert observer.failed == []
    assert observer.responses[0].text == "answer tail"
    assert observer.responses[0].usage is last_usage
    assert observer.responses[0].raw_provider == model.provider_info
    assert model.stream_closed


async def test_gateway_stops_at_first_error_and_closes_delegate_once() -> None:
    error = ErrorEvent(error="provider rejected")
    model = ControlledModel(stream_events=(error, TextDeltaEvent(delta="must not escape")))
    observer = ResponseCapture()

    observed = [
        event
        async for event in gateway(observer).stream(
            model, request(), context=ModelInvocationContext.platform_generation()
        )
    ]

    assert observed == [error]
    assert observed[0] is error
    assert len(observer.started) == len(observer.failed) == 1
    assert observer.failed[0].error_code == "provider_error"
    assert observer.responses == observer.succeeded == []
    assert model.stream_closed


@pytest.mark.parametrize("mode", ["provider_error", "cancel"])
async def test_gateway_propagates_provider_failure_and_cancellation_with_one_terminal(
    mode: str,
) -> None:
    model = BudgetReservationStreamLLM(mode)
    observer = ResponseCapture()

    async def consume() -> list[ModelStreamEvent]:
        return [
            event
            async for event in gateway(observer).stream(
                model, request(), context=ModelInvocationContext.platform_generation()
            )
        ]

    if mode == "cancel":
        task = asyncio.create_task(consume())
        await asyncio.wait_for(model.provider_started.wait(), timeout=1)
        task.cancel()
        with pytest.raises(asyncio.CancelledError):
            await task
        assert observer.failed[0].status == "cancelled"
    else:
        with pytest.raises(ModelError, match="provider unavailable"):
            await consume()
    assert model.calls == 1
    assert len(observer.started) == len(observer.failed) == 1
    assert observer.responses == observer.succeeded == []
