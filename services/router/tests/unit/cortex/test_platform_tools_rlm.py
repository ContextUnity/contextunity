"""Tests for router_rlm_process platform tool — RLM deep processing.

Phase 5d: Universal RLM platform tool that wraps model_registry.create_llm("rlm/...")
for massive-context processing (50k+ items). Zero domain imports.

Config security: frozen=True, extra=forbid, bounded fields.
Scope security: requires router:execute.
"""

from __future__ import annotations

from collections.abc import AsyncIterator

import pytest
from contextunity.core.types import is_json_dict
from pydantic import ValidationError

from contextunity.router.cortex.types import GraphState, require_graph_state


def _state(values: dict[str, object]) -> GraphState:
    """Build platform-tool input through the public graph-state boundary."""
    return require_graph_state(values)


# ── Config Schema Tests ─────────────────────────────────────────────


class TestRLMProcessConfig:
    """RLMProcessConfig schema validation."""

    def test_reasoning_effort_enum(self):
        from contextunity.router.cortex.compiler.platform_tools.rlm import (
            RLMProcessConfig,
        )

        RLMProcessConfig(reasoning_effort="none")
        RLMProcessConfig(reasoning_effort="low")
        RLMProcessConfig(reasoning_effort="medium")
        RLMProcessConfig(reasoning_effort="high")

        with pytest.raises(ValidationError):
            RLMProcessConfig.model_validate({"reasoning_effort": "ultra"})


# ── Registration Tests ───────────────────────────────────────────────


# ── Config Validation via Registry ───────────────────────────────────


# ── Scope Enforcement Tests ──────────────────────────────────────────


# ── Executor Tests ───────────────────────────────────────────────────


class TestRLMProcessExecutor:
    """Executor adapter contract tests."""

    @pytest.mark.asyncio
    async def test_missing_model_raises_error(self):
        from contextunity.core.exceptions import PlatformServiceError

        from contextunity.router.cortex.compiler.platform_tools.rlm import (
            RLMProcessConfig,
            router_rlm_process_executor,
        )
        from contextunity.router.modules.models import ModelRegistry

        config = RLMProcessConfig()
        state = _state({"rlm_prompt": "match these products"})

        with pytest.raises(PlatformServiceError, match="requires a model"):
            await router_rlm_process_executor(state, config, registry=ModelRegistry())

    @pytest.mark.asyncio
    async def test_registered_model_writes_state_output_and_usage(self):
        """Executor writes result to config.output_key and returns usage stats."""
        from contextunity.router.core.config import RouterConfig
        from contextunity.router.cortex.compiler.platform_tools.rlm import (
            RLMProcessConfig,
            router_rlm_process_executor,
        )
        from contextunity.router.modules.models import ModelRegistry
        from contextunity.router.modules.models.base import BaseLLM
        from contextunity.router.modules.models.types import (
            FinalTextEvent,
            ModelCapabilities,
            ModelRequest,
            ModelResponse,
            ModelStreamEvent,
            ProviderInfo,
            UsageStats,
        )

        create_kwargs: dict[str, object] = {}

        class StubRLMLLM(BaseLLM):
            def __init__(
                self, config: RouterConfig, *, model_name: str | None = None, **kwargs: object
            ) -> None:
                del config, model_name
                create_kwargs.update(kwargs)
                super().__init__(provider="test", model_name="stub")

            @property
            def capabilities(self):
                return ModelCapabilities(
                    supports_text=True, supports_image=False, supports_audio=False
                )

            async def _generate(self, request: ModelRequest) -> ModelResponse:
                del request
                return ModelResponse(
                    text='{"matches": [1, 2]}',
                    raw_provider=ProviderInfo(
                        provider="test", model_name="stub", model_key="rlm/stub"
                    ),
                    usage=UsageStats(input_tokens=500, output_tokens=1000, total_tokens=1500),
                )

            async def _stream(self, request: ModelRequest) -> AsyncIterator[ModelStreamEvent]:
                _ = request
                yield FinalTextEvent(text="")

        registry = ModelRegistry()
        registry.register_llm("rlm-test", "stub")(StubRLMLLM)
        config = RLMProcessConfig(model="rlm-test/stub", output_key="my_result")
        state = _state({"rlm_prompt": "match", "rlm_data": {"products": [{"id": 1}]}})

        result = await router_rlm_process_executor(state, config, registry=registry)

        # Output written to configured key
        assert "my_result" in result
        assert result["my_result"] == '{"matches": [1, 2]}'
        # Usage stats extracted
        usage = result.get("rlm_usage")
        assert is_json_dict(usage)
        assert usage["input_tokens"] == 500
        assert usage["output_tokens"] == 1000
        assert usage["total_tokens"] == 1500
        # Custom tools are fixed at provider-adapter resolution, not passed around runtime calls.
        assert create_kwargs["custom_tools"] == {"products": [{"id": 1}]}
        assert create_kwargs["environment"] == "docker"

    @pytest.mark.asyncio
    async def test_registered_model_receives_system_prompt_and_temperature(self):
        """System prompt and temperature propagate to ModelRequest."""
        from contextunity.router.core.config import RouterConfig
        from contextunity.router.cortex.compiler.platform_tools.rlm import (
            RLMProcessConfig,
            router_rlm_process_executor,
        )
        from contextunity.router.modules.models import ModelRegistry
        from contextunity.router.modules.models.base import BaseLLM
        from contextunity.router.modules.models.types import (
            FinalTextEvent,
            ModelRequest,
            ModelResponse,
            ModelStreamEvent,
            ProviderInfo,
            UsageStats,
        )

        captured: dict[str, object] = {}

        class CaptureLLM(BaseLLM):
            def __init__(
                self, config: RouterConfig, *, model_name: str | None = None, **kwargs: object
            ) -> None:
                del config, model_name, kwargs
                super().__init__(provider="t", model_name="s")

            async def _generate(self, request: ModelRequest) -> ModelResponse:
                captured["system"] = request.system
                captured["temperature"] = request.temperature
                return ModelResponse(
                    text="ok",
                    raw_provider=ProviderInfo(provider="t", model_name="s", model_key="rlm/s"),
                    usage=UsageStats(input_tokens=1, output_tokens=1, total_tokens=2),
                )

            async def _stream(self, request: ModelRequest) -> AsyncIterator[ModelStreamEvent]:
                _ = request
                yield FinalTextEvent(text="")

        registry = ModelRegistry()
        registry.register_llm("rlm-test", "capture")(CaptureLLM)
        config = RLMProcessConfig(
            model="rlm-test/capture",
            system_prompt="You are a matcher",
            temperature=0.1,
        )
        await router_rlm_process_executor(
            _state({"rlm_prompt": "go", "rlm_data": {}}), config, registry=registry
        )

        system = captured["system"]
        assert isinstance(system, str)
        assert system.startswith("Preserve the operator's declared intent")
        assert system.endswith("You are a matcher")
        assert system.count("Preserve the operator's declared intent") == 1
        assert captured["temperature"] == 0.1

    @pytest.mark.asyncio
    async def test_registered_model_wraps_unexpected_errors(self):
        """Non-PlatformServiceError exceptions get wrapped, not leaked."""
        from contextunity.core.exceptions import PlatformServiceError

        from contextunity.router.core.config import RouterConfig
        from contextunity.router.cortex.compiler.platform_tools.rlm import (
            RLMProcessConfig,
            router_rlm_process_executor,
        )
        from contextunity.router.modules.models import ModelRegistry
        from contextunity.router.modules.models.base import BaseLLM
        from contextunity.router.modules.models.types import (
            ModelRequest,
            ModelResponse,
            ModelStreamEvent,
        )

        class ExplodingLLM(BaseLLM):
            def __init__(
                self, config: RouterConfig, *, model_name: str | None = None, **kwargs: object
            ) -> None:
                del config, model_name, kwargs
                raise RuntimeError("unexpected")

            async def _generate(self, request: ModelRequest) -> ModelResponse:
                del request
                raise AssertionError("unreachable")

            async def _stream(self, request: ModelRequest) -> AsyncIterator[ModelStreamEvent]:
                del request
                raise AssertionError("unreachable")
                yield

        registry = ModelRegistry()
        registry.register_llm("rlm-test", "explode")(ExplodingLLM)
        config = RLMProcessConfig(model="rlm-test/explode")
        with pytest.raises(PlatformServiceError, match="execution failed"):
            await router_rlm_process_executor(
                _state({"rlm_prompt": "go", "rlm_data": {}}), config, registry=registry
            )


pytestmark = pytest.mark.ordinary
