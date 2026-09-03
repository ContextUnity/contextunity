"""Public contract tests for the platform tool registry."""

from __future__ import annotations

import pytest
from contextunity.core.exceptions import PlatformServiceError, SecurityError
from contextunity.core.tokens import ContextToken
from pydantic import BaseModel
from typing_extensions import Literal

from contextunity.router.cortex.compiler.platform_registry import PlatformToolRegistry
from contextunity.router.cortex.compiler.platform_tools.helpers.contracts import (
    PlatformExecutor,
)
from contextunity.router.cortex.types import GraphState, StateUpdate


class SampleToolConfig(BaseModel):
    """Config schema used by accepted registry registrations."""

    top_k: int = 10
    collection: str = "default"


class BadToolConfig(BaseModel):
    """Config schema with a required value."""

    required_field: str


async def _executor(state: GraphState, config: BaseModel, /) -> StateUpdate:
    """A typed public executor contract used by registry-only tests."""
    return {}


def _registry(
    *,
    binding: str = "brain_search",
    config_schema: type[BaseModel] = SampleToolConfig,
    required_scopes: list[str] | None = None,
    executor: PlatformExecutor = _executor,
    effect_policy: Literal["read_only", "effectful"] = "effectful",
) -> PlatformToolRegistry:
    registry = PlatformToolRegistry()
    registry.register(
        binding=binding,
        executor=executor,
        config_schema=config_schema,
        required_scopes=required_scopes or ["brain:read"],
        effect_policy=effect_policy,
    )
    return registry


class TestPlatformToolRegistryCore:
    """Registration and lookup behavior through the public registry API."""

    def test_register_and_get_tool(self) -> None:
        registry = _registry()

        registration = registry.get("brain_search")
        assert registry.get("brain_search") is registration
        assert registration.executor is _executor
        assert registration.config_schema is SampleToolConfig
        assert registration.required_scopes == ["brain:read"]
        assert registration.service_prefix == "brain"
        assert registration.effect_policy == "effectful"

    def test_read_only_effect_policy_is_an_explicit_closed_declaration(self) -> None:
        registry = _registry(effect_policy="read_only")

        assert registry.get("brain_search").effect_policy == "read_only"

    def test_get_unknown_binding_raises(self) -> None:
        with pytest.raises(PlatformServiceError, match="not registered"):
            PlatformToolRegistry().get("nonexistent_tool")

    def test_list_bindings(self) -> None:
        registry = _registry()
        registry.register(
            binding="shield_scan",
            executor=_executor,
            config_schema=SampleToolConfig,
            required_scopes=["shield:scan"],
        )

        assert registry.list_bindings() == ["brain_search", "shield_scan"]

    def test_has_reports_registered_and_missing_binding(self) -> None:
        registry = _registry()

        assert registry.has("brain_search") is True
        assert registry.has("shield_scan") is False

    def test_unknown_prefix_rejection_does_not_register_binding(self) -> None:
        registry = _registry()

        with pytest.raises(PlatformServiceError, match="Unknown service prefix"):
            registry.register(
                binding="unknown_tool",
                executor=_executor,
                config_schema=SampleToolConfig,
                required_scopes=["brain:read"],
            )

        assert registry.list_bindings() == ["brain_search"]
        assert registry.has("unknown_tool") is False

    def test_duplicate_registration_raises(self) -> None:
        registry = _registry()

        with pytest.raises(PlatformServiceError, match="already registered"):
            registry.register(
                binding="brain_search",
                executor=_executor,
                config_schema=SampleToolConfig,
                required_scopes=["brain:read"],
            )

        assert registry.get("brain_search").executor is _executor
        assert registry.get("brain_search").required_scopes == ["brain:read"]

    def test_required_scopes_are_live_public_registration_data(self) -> None:
        registration = _registry().get("brain_search")

        registration.required_scopes.append("brain:write")

        assert registration.required_scopes == ["brain:read", "brain:write"]

    def test_service_prefix_extracted_from_binding(self) -> None:
        shield_registry = _registry(binding="shield_scan", required_scopes=["shield:scan"])
        worker_registry = _registry(
            binding="worker_start_workflow", required_scopes=["worker:execute"]
        )

        assert shield_registry.get("shield_scan").service_prefix == "shield"
        assert worker_registry.get("worker_start_workflow").service_prefix == "worker"


class TestPlatformToolConfigValidation:
    """Pydantic validation through the public registry API."""

    def test_valid_config_passes(self) -> None:
        validated = _registry().validate_config("brain_search", {"top_k": 5, "collection": "docs"})

        assert isinstance(validated, SampleToolConfig)
        assert validated.top_k == 5
        assert validated.collection == "docs"

    def test_config_with_defaults(self) -> None:
        validated = _registry().validate_config("brain_search", {})

        assert isinstance(validated, SampleToolConfig)
        assert validated.top_k == 10
        assert validated.collection == "default"

    def test_invalid_config_raises(self) -> None:
        registry = _registry(
            binding="brain_upsert",
            config_schema=BadToolConfig,
            required_scopes=["brain:write"],
        )

        with pytest.raises(PlatformServiceError, match="config validation"):
            registry.validate_config("brain_upsert", {})


class TestPlatformToolScopeEnforcement:
    """Authentication checks through the public registry API."""

    def test_valid_scopes_pass(self) -> None:
        token = ContextToken(token_id="test-token", permissions=("brain:read", "brain:write"))

        _registry().check_scopes("brain_search", token)

    def test_inherited_scope_passes(self) -> None:
        """brain:write expands to brain:read via permission inheritance."""
        token = ContextToken(token_id="test-token", permissions=("brain:write",))

        _registry().check_scopes("brain_search", token)

    def test_memory_scope_inheritance_passes_brain_read_tool(self) -> None:
        """memory:write expands to the canonical Brain read permission."""
        token = ContextToken(token_id="test-token", permissions=("memory:write",))

        _registry().check_scopes("brain_search", token)

    def test_missing_scope_raises_security_error(self) -> None:
        token = ContextToken(token_id="test-token", permissions=("trace:write",))

        with pytest.raises(SecurityError, match="brain:read"):
            _registry().check_scopes("brain_search", token)

    def test_no_token_raises_security_error(self) -> None:
        with pytest.raises(SecurityError, match="token"):
            _registry().check_scopes("brain_search", None)


pytestmark = pytest.mark.ordinary
