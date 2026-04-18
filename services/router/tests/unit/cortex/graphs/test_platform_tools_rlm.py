"""Tests for router_rlm_process platform tool — RLM deep processing.

Phase 5d: Universal RLM platform tool that wraps model_registry.create_llm("rlm/...")
for massive-context processing (50k+ items). Zero domain imports.

Config security: frozen=True, extra=forbid, bounded fields.
Scope security: requires router:execute.
"""

from __future__ import annotations

import pytest
from pydantic import ValidationError

from contextunity.router.cortex.graphs.compiler.platform_registry import (
    PlatformToolRegistry,
)

# ── Config Schema Tests ─────────────────────────────────────────────


class TestRLMProcessConfig:
    """RLMProcessConfig schema validation."""

    def test_defaults(self):
        from contextunity.router.cortex.graphs.compiler.platform_tools.rlm import (
            RLMProcessConfig,
        )

        config = RLMProcessConfig()
        assert config.model == ""
        assert config.system_prompt == ""
        assert config.input_key == "rlm_prompt"
        assert config.output_key == "rlm_result"
        assert config.custom_tools_key == "rlm_data"
        assert config.max_output_tokens == 50000
        assert config.temperature == 0.3
        assert config.confidence_threshold == 0.7
        assert config.reasoning_effort == "none"

    def test_frozen(self):
        from contextunity.router.cortex.graphs.compiler.platform_tools.rlm import (
            RLMProcessConfig,
        )

        config = RLMProcessConfig()
        with pytest.raises(ValidationError):
            config.temperature = 0.5  # type: ignore[misc]

    def test_forbid_extra(self):
        from contextunity.router.cortex.graphs.compiler.platform_tools.rlm import (
            RLMProcessConfig,
        )

        with pytest.raises(ValidationError):
            RLMProcessConfig(unknown_field="bad")  # type: ignore[call-arg]

    def test_max_output_tokens_bounds(self):
        from contextunity.router.cortex.graphs.compiler.platform_tools.rlm import (
            RLMProcessConfig,
        )

        RLMProcessConfig(max_output_tokens=64)  # lower bound
        RLMProcessConfig(max_output_tokens=200000)  # upper bound

        with pytest.raises(ValidationError):
            RLMProcessConfig(max_output_tokens=63)

        with pytest.raises(ValidationError):
            RLMProcessConfig(max_output_tokens=200001)

    def test_temperature_bounds(self):
        from contextunity.router.cortex.graphs.compiler.platform_tools.rlm import (
            RLMProcessConfig,
        )

        RLMProcessConfig(temperature=0.0)
        RLMProcessConfig(temperature=2.0)

        with pytest.raises(ValidationError):
            RLMProcessConfig(temperature=-0.1)

        with pytest.raises(ValidationError):
            RLMProcessConfig(temperature=2.1)

    def test_confidence_threshold_bounds(self):
        from contextunity.router.cortex.graphs.compiler.platform_tools.rlm import (
            RLMProcessConfig,
        )

        RLMProcessConfig(confidence_threshold=0.0)
        RLMProcessConfig(confidence_threshold=1.0)

        with pytest.raises(ValidationError):
            RLMProcessConfig(confidence_threshold=-0.1)

        with pytest.raises(ValidationError):
            RLMProcessConfig(confidence_threshold=1.1)

    def test_reasoning_effort_enum(self):
        from contextunity.router.cortex.graphs.compiler.platform_tools.rlm import (
            RLMProcessConfig,
        )

        RLMProcessConfig(reasoning_effort="none")
        RLMProcessConfig(reasoning_effort="low")
        RLMProcessConfig(reasoning_effort="medium")
        RLMProcessConfig(reasoning_effort="high")

        with pytest.raises(ValidationError):
            RLMProcessConfig(reasoning_effort="ultra")  # type: ignore[arg-type]


# ── Registration Tests ───────────────────────────────────────────────


class TestRLMToolRegistration:
    """router_rlm_process must register with correct metadata."""

    def test_registers_in_registry(self):
        from contextunity.router.cortex.graphs.compiler.platform_tools.rlm import (
            register_router_rlm_tools,
        )

        registry = PlatformToolRegistry()
        register_router_rlm_tools(registry)

        assert registry.has("router_rlm_process")

    def test_requires_execute_scope(self):
        from contextunity.router.cortex.graphs.compiler.platform_tools.rlm import (
            register_router_rlm_tools,
        )

        registry = PlatformToolRegistry()
        register_router_rlm_tools(registry)

        reg = registry.get("router_rlm_process")
        assert "router:execute" in reg.required_scopes

    def test_router_service_prefix(self):
        from contextunity.router.cortex.graphs.compiler.platform_tools.rlm import (
            register_router_rlm_tools,
        )

        registry = PlatformToolRegistry()
        register_router_rlm_tools(registry)

        reg = registry.get("router_rlm_process")
        assert reg.service_prefix == "router"

    def test_no_duplicate_registration(self):
        from contextunity.core.exceptions import PlatformServiceError

        from contextunity.router.cortex.graphs.compiler.platform_tools.rlm import (
            register_router_rlm_tools,
        )

        registry = PlatformToolRegistry()
        register_router_rlm_tools(registry)

        with pytest.raises(PlatformServiceError):
            register_router_rlm_tools(registry)


# ── Config Validation via Registry ───────────────────────────────────


class TestRLMConfigValidation:
    """Registry.validate_config works for RLM tool."""

    def test_valid_config(self):
        from contextunity.router.cortex.graphs.compiler.platform_tools.rlm import (
            register_router_rlm_tools,
        )

        registry = PlatformToolRegistry()
        register_router_rlm_tools(registry)

        config = registry.validate_config(
            "router_rlm_process",
            {"max_output_tokens": 100000, "temperature": 0.1},
        )
        assert config.max_output_tokens == 100000  # type: ignore[attr-defined]

    def test_invalid_config_rejected(self):
        from contextunity.core.exceptions import PlatformServiceError

        from contextunity.router.cortex.graphs.compiler.platform_tools.rlm import (
            register_router_rlm_tools,
        )

        registry = PlatformToolRegistry()
        register_router_rlm_tools(registry)

        with pytest.raises(PlatformServiceError):
            registry.validate_config("router_rlm_process", {"unknown_key": "bad"})

    def test_out_of_bounds_config_rejected(self):
        from contextunity.core.exceptions import PlatformServiceError

        from contextunity.router.cortex.graphs.compiler.platform_tools.rlm import (
            register_router_rlm_tools,
        )

        registry = PlatformToolRegistry()
        register_router_rlm_tools(registry)

        with pytest.raises(PlatformServiceError):
            registry.validate_config("router_rlm_process", {"max_output_tokens": 0})


# ── Scope Enforcement Tests ──────────────────────────────────────────


class TestRLMScopeEnforcement:
    """Token scope checking for RLM tool."""

    def test_missing_token_raises_security_error(self):
        from contextunity.core.exceptions import SecurityError

        from contextunity.router.cortex.graphs.compiler.platform_tools.rlm import (
            register_router_rlm_tools,
        )

        registry = PlatformToolRegistry()
        register_router_rlm_tools(registry)

        with pytest.raises(SecurityError):
            registry.check_scopes("router_rlm_process", None)

    def test_wrong_scope_raises_security_error(self):
        from contextunity.core.exceptions import SecurityError

        from contextunity.router.cortex.graphs.compiler.platform_tools.rlm import (
            register_router_rlm_tools,
        )

        registry = PlatformToolRegistry()
        register_router_rlm_tools(registry)

        class FakeToken:
            permissions = ["brain:read"]

        with pytest.raises(SecurityError):
            registry.check_scopes("router_rlm_process", FakeToken())

    def test_valid_scope_passes(self):
        from contextunity.router.cortex.graphs.compiler.platform_tools.rlm import (
            register_router_rlm_tools,
        )

        registry = PlatformToolRegistry()
        register_router_rlm_tools(registry)

        class FakeToken:
            permissions = ["router:execute"]

        # Should not raise
        registry.check_scopes("router_rlm_process", FakeToken())


# ── Executor Tests ───────────────────────────────────────────────────


class TestRLMProcessExecutor:
    """Executor adapter contract tests."""

    @pytest.mark.asyncio
    async def test_missing_model_raises_error(self):
        from contextunity.core.exceptions import PlatformServiceError

        from contextunity.router.cortex.graphs.compiler.platform_tools.rlm import (
            RLMProcessConfig,
            _router_rlm_process_executor,
        )

        config = RLMProcessConfig()
        state: dict = {"rlm_prompt": "match these products"}

        with pytest.raises(PlatformServiceError, match="requires a model"):
            await _router_rlm_process_executor(state, config)

    @pytest.mark.asyncio
    async def test_calls_create_llm_with_rlm_prefix(self):
        from unittest.mock import AsyncMock, MagicMock, patch

        from contextunity.router.cortex.graphs.compiler.platform_tools.rlm import (
            RLMProcessConfig,
            _router_rlm_process_executor,
        )

        config = RLMProcessConfig(model="rlm/gpt-5-mini")

        mock_response = MagicMock()
        mock_response.text = '{"matches": []}'
        mock_response.usage = MagicMock(input_tokens=100, output_tokens=200, total_tokens=300)

        mock_llm = AsyncMock()
        mock_llm.generate = AsyncMock(return_value=mock_response)

        state = {
            "rlm_prompt": "match products",
            "rlm_data": {"products": [{"name": "Widget"}]},
        }

        with patch(
            "contextunity.router.cortex.graphs.compiler.platform_tools.rlm.model_registry"
        ) as mock_reg:
            mock_reg.create_llm.return_value = mock_llm
            await _router_rlm_process_executor(state, config)

        mock_reg.create_llm.assert_called_once()
        call_args = mock_reg.create_llm.call_args
        assert call_args[0][0] == "rlm/gpt-5-mini"

    @pytest.mark.asyncio
    async def test_passes_custom_tools_from_state(self):
        from unittest.mock import AsyncMock, MagicMock, patch

        from contextunity.router.cortex.graphs.compiler.platform_tools.rlm import (
            RLMProcessConfig,
            _router_rlm_process_executor,
        )

        config = RLMProcessConfig(model="rlm/gpt-5-mini")
        custom_data = {"supplier_products": [{"id": 1}], "site_products": [{"id": 2}]}

        mock_response = MagicMock()
        mock_response.text = '{"result": "ok"}'
        mock_response.usage = MagicMock(input_tokens=10, output_tokens=20, total_tokens=30)

        mock_llm = AsyncMock()
        mock_llm.generate = AsyncMock(return_value=mock_response)

        state = {
            "rlm_prompt": "process this",
            "rlm_data": custom_data,
        }

        with patch(
            "contextunity.router.cortex.graphs.compiler.platform_tools.rlm.model_registry"
        ) as mock_reg:
            mock_reg.create_llm.return_value = mock_llm
            await _router_rlm_process_executor(state, config)

        # Verify custom_tools passed to generate()
        generate_call = mock_llm.generate.call_args
        assert generate_call.kwargs.get("custom_tools") == custom_data

    @pytest.mark.asyncio
    async def test_writes_output_to_state_key(self):
        from unittest.mock import AsyncMock, MagicMock, patch

        from contextunity.router.cortex.graphs.compiler.platform_tools.rlm import (
            RLMProcessConfig,
            _router_rlm_process_executor,
        )

        config = RLMProcessConfig(model="rlm/gpt-5-mini", output_key="my_result")

        mock_response = MagicMock()
        mock_response.text = '{"matches": [1, 2, 3]}'
        mock_response.usage = MagicMock(input_tokens=10, output_tokens=20, total_tokens=30)

        mock_llm = AsyncMock()
        mock_llm.generate = AsyncMock(return_value=mock_response)

        state = {"rlm_prompt": "go", "rlm_data": {}}

        with patch(
            "contextunity.router.cortex.graphs.compiler.platform_tools.rlm.model_registry"
        ) as mock_reg:
            mock_reg.create_llm.return_value = mock_llm
            result = await _router_rlm_process_executor(state, config)

        assert "my_result" in result
        assert result["my_result"] == '{"matches": [1, 2, 3]}'

    @pytest.mark.asyncio
    async def test_returns_usage_stats(self):
        from unittest.mock import AsyncMock, MagicMock, patch

        from contextunity.router.cortex.graphs.compiler.platform_tools.rlm import (
            RLMProcessConfig,
            _router_rlm_process_executor,
        )

        config = RLMProcessConfig(model="rlm/gpt-5-mini")

        mock_response = MagicMock()
        mock_response.text = "done"
        mock_response.usage = MagicMock(input_tokens=500, output_tokens=1000, total_tokens=1500)

        mock_llm = AsyncMock()
        mock_llm.generate = AsyncMock(return_value=mock_response)

        state = {"rlm_prompt": "go", "rlm_data": {}}

        with patch(
            "contextunity.router.cortex.graphs.compiler.platform_tools.rlm.model_registry"
        ) as mock_reg:
            mock_reg.create_llm.return_value = mock_llm
            result = await _router_rlm_process_executor(state, config)

        assert "rlm_usage" in result
        assert result["rlm_usage"]["input_tokens"] == 500
        assert result["rlm_usage"]["output_tokens"] == 1000
        assert result["rlm_usage"]["total_tokens"] == 1500

    @pytest.mark.asyncio
    async def test_executor_wraps_unexpected_errors(self):
        """Non-PlatformServiceError exceptions get wrapped, not leaked."""
        from unittest.mock import patch

        from contextunity.core.exceptions import PlatformServiceError

        from contextunity.router.cortex.graphs.compiler.platform_tools.rlm import (
            RLMProcessConfig,
            _router_rlm_process_executor,
        )

        config = RLMProcessConfig(model="rlm/gpt-5-mini")
        state = {"rlm_prompt": "go", "rlm_data": {}}

        with patch(
            "contextunity.router.cortex.graphs.compiler.platform_tools.rlm.model_registry"
        ) as mock_reg:
            mock_reg.create_llm.side_effect = RuntimeError("unexpected")

            with pytest.raises(PlatformServiceError, match="execution failed"):
                await _router_rlm_process_executor(state, config)

    @pytest.mark.asyncio
    async def test_system_prompt_passed_to_model_request(self):
        from unittest.mock import AsyncMock, MagicMock, patch

        from contextunity.router.cortex.graphs.compiler.platform_tools.rlm import (
            RLMProcessConfig,
            _router_rlm_process_executor,
        )

        config = RLMProcessConfig(
            model="rlm/gpt-5-mini",
            system_prompt="You are a product matcher",
        )

        mock_response = MagicMock()
        mock_response.text = "matched"
        mock_response.usage = MagicMock(input_tokens=10, output_tokens=20, total_tokens=30)

        mock_llm = AsyncMock()
        mock_llm.generate = AsyncMock(return_value=mock_response)

        state = {"rlm_prompt": "match", "rlm_data": {}}

        with patch(
            "contextunity.router.cortex.graphs.compiler.platform_tools.rlm.model_registry"
        ) as mock_reg:
            mock_reg.create_llm.return_value = mock_llm
            await _router_rlm_process_executor(state, config)

        generate_call = mock_llm.generate.call_args
        request = generate_call[0][0]
        assert request.system == "You are a product matcher"


# ── Template Loading Tests ───────────────────────────────────────────


class TestRLMBulkMatcherTemplate:
    """rlm_bulk_matcher YAML template loads and validates."""

    def test_template_loads(self):
        from contextunity.router.cortex.graphs.compiler.template_loader import load_template

        template = load_template("rlm_bulk_matcher")
        assert template.name == "rlm_bulk_matcher"

    def test_has_three_nodes(self):
        from contextunity.router.cortex.graphs.compiler.template_loader import load_template

        template = load_template("rlm_bulk_matcher")
        assert len(template.nodes) == 3

    def test_has_expected_node_names(self):
        from contextunity.router.cortex.graphs.compiler.template_loader import load_template

        template = load_template("rlm_bulk_matcher")
        node_names = [n.name for n in template.nodes]
        assert "fetch_brands" in node_names
        assert "iterate_brands" in node_names
        assert "aggregate_results" in node_names

    def test_iterate_brands_uses_rlm_process(self):
        from contextunity.router.cortex.graphs.compiler.template_loader import load_template

        template = load_template("rlm_bulk_matcher")
        iterate_node = next(n for n in template.nodes if n.name == "iterate_brands")
        assert iterate_node.tool_binding == "router_rlm_process"
        assert iterate_node.type == "platform"

    def test_federated_nodes(self):
        from contextunity.router.cortex.graphs.compiler.template_loader import load_template

        template = load_template("rlm_bulk_matcher")
        for name in ("fetch_brands", "aggregate_results"):
            node = next(n for n in template.nodes if n.name == name)
            assert node.type == "federated", f"{name} should be federated"

    def test_has_edges(self):
        from contextunity.router.cortex.graphs.compiler.template_loader import load_template

        template = load_template("rlm_bulk_matcher")
        assert len(template.edges) > 0

    def test_has_config(self):
        from contextunity.router.cortex.graphs.compiler.template_loader import load_template

        template = load_template("rlm_bulk_matcher")
        assert template.config is not None
        assert template.config.timeout > 0
