from collections.abc import Mapping
from typing import Protocol

import pytest

from contextunity.router.cortex.compiler.node_executors.llm import (
    BrainEvent,
    BrainEventPayload,
    BrainEventType,
    LLMNodeRuntimePorts,
    make_llm_node,
)
from contextunity.router.cortex.compiler.types import CompilerNodeSpec
from contextunity.router.modules.models.base import BaseLLM

from .node_executor_test_support import (
    CATALOG_PATH,
    install_auto_extract_runtime_probe,
    make_state,
    model_registry_for,
    model_response,
)


class AutoExtractProbe(Protocol):
    scheduled: int
    completed: int
    append_port_calls: int
    persistence_calls: int

    async def drain(self) -> None: ...


class LLMNodeEventProbe:
    """Typed public event/alarm port probe for compiled LLM nodes."""

    def __init__(self, *, fail_selection_dispatch: bool = False) -> None:
        self.brain_events: list[BrainEvent] = []
        self.selection_dispatches = 0
        self.selection_dispatch_failures = 0
        self._fail_selection_dispatch = fail_selection_dispatch

    def emit_brain_event(
        self,
        event_type: BrainEventType,
        node_name: str,
        data: BrainEventPayload,
    ) -> None:
        self.brain_events.append(BrainEvent(type=event_type, node=node_name, data=data))

    def emit_model_selection_event(self, event_name: str, data: Mapping[str, object]) -> None:
        _ = event_name, data
        self.selection_dispatches += 1
        if self._fail_selection_dispatch:
            raise RuntimeError("callback failed")

    def record_model_selection_dispatch_failure(self) -> None:
        from contextunity.router.conductor import record_conductor_runtime_alarm

        self.selection_dispatch_failures += 1
        record_conductor_runtime_alarm("model_selection_event_dispatch_failed")


class FailingLLMNodeRegistry:
    """Typed registry port that raises its configured creation failure."""

    def __init__(self, failure: Exception) -> None:
        self._failure = failure

    def create_llm(
        self,
        key: str,
        *,
        config: object | None = None,
        **kwargs: object,
    ) -> BaseLLM:
        _ = key, config, kwargs
        raise self._failure


@pytest.fixture
def auto_extract_runtime_probe(monkeypatch: pytest.MonkeyPatch) -> AutoExtractProbe:
    return install_auto_extract_runtime_probe(monkeypatch)


@pytest.mark.asyncio
async def test_llm_failure_emits_typed_event_and_redacted_router_error(
    caplog: pytest.LogCaptureFixture,
) -> None:
    """The public node seam converts provider failure to a safe typed event/error."""
    from contextunity.router.core.exceptions import RouterLLMError

    raw_sentinel = "RAW_PROVIDER_SENTINEL_must_not_enter_logs_or_domain_errors"
    registry = model_registry_for(("fixture/broken",), failure=Exception(raw_sentinel))
    events = LLMNodeEventProbe()

    executor = make_llm_node(
        {
            "name": "broken_llm",
            "type": "llm",
            "model": "fixture/broken",
            "config": {"state_output_key": "output"},
        },
        {},
        ports=LLMNodeRuntimePorts(registry=registry, events=events),
    )
    with pytest.raises(RouterLLMError) as error:
        await executor(make_state(messages=[{"role": "user", "content": "test"}]), {})
    assert raw_sentinel not in str(error.value)
    assert raw_sentinel not in caplog.text
    assert [(event.type, event.node, event.data) for event in events.brain_events] == [
        ("llm_error", "broken_llm", {"model": "fixture/broken", "error": "unexpected_error"})
    ]


@pytest.mark.asyncio
async def test_llm_registry_creation_failure_is_redacted_and_emits_one_typed_event(
    caplog: pytest.LogCaptureFixture,
) -> None:
    """Registry failures never expose raw details at the public node boundary."""
    from contextunity.router.core.exceptions import RouterLLMError

    raw_sentinel = "RAW_REGISTRY_SENTINEL_must_not_enter_logs_or_domain_errors"
    events = LLMNodeEventProbe()
    executor = make_llm_node(
        {
            "name": "broken_registry",
            "type": "llm",
            "model": "fixture/missing",
            "config": {"state_output_key": "output"},
        },
        {},
        ports=LLMNodeRuntimePorts(
            registry=FailingLLMNodeRegistry(Exception(raw_sentinel)),
            events=events,
        ),
    )

    with pytest.raises(RouterLLMError) as error:
        await executor(make_state(messages=[{"role": "user", "content": "test"}]), {})

    assert error.value.__cause__ is None
    assert error.value.__context__ is None
    assert raw_sentinel not in str(error.value)
    assert raw_sentinel not in caplog.text
    assert [(event.type, event.node, event.data) for event in events.brain_events] == [
        ("llm_error", "broken_registry", {"model": "fixture/missing", "error": "registry_error"})
    ]


# ── LLM Node Factory — Mutation Killers ───────────────────────────────────


@pytest.mark.asyncio
async def test_llm_conductor_dispatch_failure_alarms_without_static_fallback(
    auto_extract_runtime_probe: AutoExtractProbe,
) -> None:
    from contextunity.router.conductor import (
        clear_conductor_runtime_metrics,
        conductor_runtime_metrics,
    )
    from contextunity.router.core.config import RouterConfig, reset_core_config, set_core_config

    cfg = RouterConfig()
    cfg.conductor.cost_aware_enabled = True
    cfg.conductor.models_catalog_path = str(CATALOG_PATH)
    cfg.conductor.quality_threshold = 0.7
    cfg.conductor.default_safe_model = "balanced"
    clear_conductor_runtime_metrics()
    set_core_config(cfg)
    node_spec: CompilerNodeSpec = {
        "name": "cost_node",
        "type": "llm",
        "model": "cheap-fast",
        "config": {"state_output_key": "answer"},
    }
    registry = model_registry_for(
        ("mock/cheap-fast",),
        response=model_response("ok", model_key="mock/cheap-fast"),
    )

    events = LLMNodeEventProbe(fail_selection_dispatch=True)
    try:
        executor = make_llm_node(
            node_spec,
            {},
            ports=LLMNodeRuntimePorts(registry=registry, events=events),
        )
        result = await executor(make_state(messages=[{"role": "user", "content": "hi"}]), {})
        assert result["answer"] == "ok"
        assert events.selection_dispatches == 1
        assert events.selection_dispatch_failures == 1
        assert conductor_runtime_metrics()["model_selection_event_dispatch_failed"] == 1
        await auto_extract_runtime_probe.drain()
        assert auto_extract_runtime_probe.scheduled == 1
        assert auto_extract_runtime_probe.completed == 1
        assert auto_extract_runtime_probe.append_port_calls == 1
        assert auto_extract_runtime_probe.persistence_calls == 0
    finally:
        clear_conductor_runtime_metrics()
        reset_core_config()


def test_llm_node_rejects_parallel_mode() -> None:
    """mode='parallel' is reserved — must raise NotImplementedError.

    Kills mutant: NotImplementedError removal.
    """
    node_spec: CompilerNodeSpec = {"name": "par_node", "mode": "parallel"}
    with pytest.raises(NotImplementedError, match="parallel"):
        make_llm_node(node_spec, {})


@pytest.mark.asyncio
async def test_llm_node_uses_default_output_and_records_last_node(
    auto_extract_runtime_probe: AutoExtractProbe,
) -> None:
    """Default state_output_key is 'final_output' when not specified in config.

    Kills mutant: state_output_key default mutation.
    """
    node_spec: CompilerNodeSpec = {
        "name": "default_key_node",
        "type": "llm",
        "config": {},
    }

    registry = model_registry_for(("fixture/default",), response=model_response("output"))
    node_spec["model"] = "fixture/default"
    result = await make_llm_node(
        node_spec,
        {},
        ports=LLMNodeRuntimePorts(registry=registry, events=LLMNodeEventProbe()),
    )(make_state(messages=[{"role": "user", "content": "x"}]), {})
    assert result["final_output"] == "output"
    assert result["_last_node"] == "default_key_node"
    await auto_extract_runtime_probe.drain()
    assert auto_extract_runtime_probe.scheduled == 1
    assert auto_extract_runtime_probe.completed == 1
    assert auto_extract_runtime_probe.append_port_calls == 1
    assert auto_extract_runtime_probe.persistence_calls == 0


@pytest.mark.asyncio
async def test_llm_node_projects_json_output(
    auto_extract_runtime_probe: AutoExtractProbe,
) -> None:
    """output_format='json' parses LLM output as JSON and merges with input.

    Kills mutant: output_format branch removal.
    """
    node_spec: CompilerNodeSpec = {
        "name": "json_node",
        "type": "llm",
        "config": {
            "output_format": "json",
            "state_input_key": "intermediate_results",
            "state_output_key": "parsed",
        },
    }

    registry = model_registry_for(
        ("fixture/json",),
        response=model_response('{"valid": true, "reason": "looks good"}'),
    )
    node_spec["model"] = "fixture/json"
    result = await make_llm_node(
        node_spec,
        {},
        ports=LLMNodeRuntimePorts(registry=registry, events=LLMNodeEventProbe()),
    )(
        make_state(
            messages=[{"role": "user", "content": "x"}],
            intermediate_results={"prior": "input"},
        ),
        {},
    )
    assert result["parsed"] == {
        "prior": "input",
        "valid": True,
        "reason": "looks good",
    }
    assert result["intermediate_results"] == {"json_node": {"valid": True, "reason": "looks good"}}
    await auto_extract_runtime_probe.drain()
    assert auto_extract_runtime_probe.scheduled == 1
    assert auto_extract_runtime_probe.completed == 1
    assert auto_extract_runtime_probe.append_port_calls == 1
    assert auto_extract_runtime_probe.persistence_calls == 0


pytestmark = pytest.mark.ordinary
