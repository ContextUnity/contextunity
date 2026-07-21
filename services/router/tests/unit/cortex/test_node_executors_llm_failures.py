from unittest.mock import patch

import pytest

from contextunity.router.cortex.compiler.node_executors.llm import make_llm_node

from .node_executor_test_support import CATALOG_PATH, _make_llm_mock, _make_state


@pytest.mark.asyncio
async def test_llm_executor_emits_llm_error_on_failure(
    caplog: pytest.LogCaptureFixture,
):
    """LLM executor must emit llm_error BrainEvent when LLM invocation fails."""
    from contextunity.router.core.exceptions import RouterLLMError

    node_spec = {
        "name": "broken_llm",
        "type": "llm",
        "model": "gpt-4o",
        "config": {"state_output_key": "output"},
    }

    dispatched_events = []

    def capture_event(name, data):
        dispatched_events.append((name, data))

    with (
        patch(
            "contextunity.router.cortex.compiler.node_executors.llm._get_model_registry"
        ) as mock_get_registry,
        patch(
            "contextunity.router.cortex.compiler.node_executors.llm.dispatch_custom_event",
            side_effect=capture_event,
        ),
    ):
        mock_model = _make_llm_mock()
        raw_sentinel = "RAW_PROVIDER_SENTINEL_must_not_enter_logs_or_domain_errors"
        mock_model.generate.side_effect = Exception(raw_sentinel)
        mock_get_registry.return_value.create_llm.return_value = mock_model

        executor = make_llm_node(node_spec, {})
        with pytest.raises(RouterLLMError) as error:
            await executor(_make_state(messages=[{"role": "user", "content": "test"}]), {})
    assert raw_sentinel not in str(error.value)
    assert raw_sentinel not in caplog.text

    llm_error_events = [e for e in dispatched_events if e[1].get("event", {}).type == "llm_error"]
    assert len(llm_error_events) == 1, f"Expected 1 llm_error event, got {len(llm_error_events)}"
    assert llm_error_events[0][1]["event"].node == "broken_llm"


# ── LLM Node Factory — Mutation Killers ───────────────────────────────────


@pytest.mark.asyncio
async def test_llm_conductor_event_dispatch_failure_records_alarm_not_static_fallback():
    from contextunity.router.conductor import (
        clear_conductor_runtime_metrics,
        conductor_runtime_metrics,
    )
    from contextunity.router.core.config import RouterConfig, reset_core_config, set_core_config
    from contextunity.router.modules.models.types import ModelResponse, ProviderInfo

    cfg = RouterConfig()
    cfg.conductor.cost_aware_enabled = True
    cfg.conductor.models_catalog_path = str(CATALOG_PATH)
    cfg.conductor.quality_threshold = 0.7
    cfg.conductor.default_safe_model = "balanced"
    clear_conductor_runtime_metrics()
    set_core_config(cfg)
    node_spec = {
        "name": "cost_node",
        "type": "llm",
        "model": "cheap-fast",
        "config": {"state_output_key": "answer"},
    }
    try:
        with (
            patch(
                "contextunity.router.cortex.compiler.node_executors.llm._get_model_registry"
            ) as mock_get_registry,
            patch(
                "contextunity.router.cortex.compiler.node_executors.llm.dispatch_custom_event",
                side_effect=RuntimeError("callback failed"),
            ),
        ):
            mock_model = _make_llm_mock()
            mock_model.generate.return_value = ModelResponse(
                text="ok",
                raw_provider=ProviderInfo(
                    provider="mock", model_name="balanced", model_key="balanced"
                ),
            )
            mock_get_registry.return_value.create_llm.return_value = mock_model
            executor = make_llm_node(node_spec, {})
            result = await executor(_make_state(messages=[{"role": "user", "content": "hi"}]), {})
            assert result["answer"] == "ok"
            mock_get_registry.return_value.create_llm.assert_called_once()
            create_args = mock_get_registry.return_value.create_llm.call_args
            assert create_args.args[0] == "mock/cheap-fast"
            assert create_args.kwargs["tenant_id"] == "test_tenant"
            assert conductor_runtime_metrics()["model_selection_event_dispatch_failed"] == 1
    finally:
        clear_conductor_runtime_metrics()
        reset_core_config()


@pytest.mark.asyncio
async def test_llm_node_parallel_mode_raises():
    """mode='parallel' is reserved — must raise NotImplementedError.

    Kills mutant: NotImplementedError removal.
    """
    node_spec = {"name": "par_node", "mode": "parallel"}
    with pytest.raises(NotImplementedError, match="parallel"):
        make_llm_node(node_spec, {})


@pytest.mark.asyncio
async def test_llm_node_default_output_key():
    """Default state_output_key is 'final_output' when not specified in config.

    Kills mutant: state_output_key default mutation.
    """
    node_spec = {
        "name": "default_key_node",
        "type": "llm",
        "config": {},
    }

    from contextunity.router.modules.models.types import ModelResponse, ProviderInfo

    with patch(
        "contextunity.router.cortex.compiler.node_executors.llm._get_model_registry"
    ) as mock_get_registry:
        mock_model = _make_llm_mock()
        mock_model.generate.return_value = ModelResponse(
            text="output",
            raw_provider=ProviderInfo(
                provider="openai", model_name="gpt-4o", model_key="openai/gpt-4o"
            ),
        )
        mock_get_registry.return_value.create_llm.return_value = mock_model

        executor = make_llm_node(node_spec, {})
        result = await executor(_make_state(messages=[{"role": "user", "content": "x"}]), {})

        assert "final_output" in result, "Default state_output_key must be 'final_output'"


@pytest.mark.asyncio
async def test_llm_node_json_output_format():
    """output_format='json' parses LLM output as JSON and merges with input.

    Kills mutant: output_format branch removal.
    """
    node_spec = {
        "name": "json_node",
        "type": "llm",
        "config": {
            "output_format": "json",
            "state_input_key": "messages",
            "state_output_key": "parsed",
        },
    }

    from contextunity.router.modules.models.types import ModelResponse, ProviderInfo

    with patch(
        "contextunity.router.cortex.compiler.node_executors.llm._get_model_registry"
    ) as mock_get_registry:
        mock_model = _make_llm_mock()
        mock_model.generate.return_value = ModelResponse(
            text='{"valid": true, "reason": "looks good"}',
            raw_provider=ProviderInfo(
                provider="openai", model_name="gpt-4o", model_key="openai/gpt-4o"
            ),
        )
        mock_get_registry.return_value.create_llm.return_value = mock_model

        executor = make_llm_node(node_spec, {})
        result = await executor(_make_state(messages=[{"role": "user", "content": "x"}]), {})

        assert "parsed" in result
        assert result["parsed"]["valid"] is True
        assert "intermediate_results" in result


@pytest.mark.asyncio
async def test_llm_node_records_last_node():
    """_last_node key records the node name for downstream routing.

    Kills mutant: _last_node assignment removal.
    """
    node_spec = {
        "name": "tracked_node",
        "type": "llm",
        "config": {},
    }

    from contextunity.router.modules.models.types import ModelResponse, ProviderInfo

    with patch(
        "contextunity.router.cortex.compiler.node_executors.llm._get_model_registry"
    ) as mock_get_registry:
        mock_model = _make_llm_mock()
        mock_model.generate.return_value = ModelResponse(
            text="result",
            raw_provider=ProviderInfo(
                provider="openai", model_name="gpt-4o", model_key="openai/gpt-4o"
            ),
        )
        mock_get_registry.return_value.create_llm.return_value = mock_model

        executor = make_llm_node(node_spec, {})
        result = await executor(_make_state(messages=[{"role": "user", "content": "x"}]), {})

        assert result["_last_node"] == "tracked_node"
