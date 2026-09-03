"""Fallback contracts through the real public ModelRegistry factory."""

from __future__ import annotations

import pytest

from contextunity.router.core.config import RouterConfig
from contextunity.router.modules.models.registry import (
    FallbackModel,
    ModelRegistry,
    ModelSelectionStrategy,
)
from contextunity.router.modules.models.types import (
    ErrorEvent,
    ImagePart,
    ModelBudgetExceededError,
    ModelCapabilities,
    ModelCapabilityError,
    ModelExhaustedError,
    ModelQuotaExhaustedError,
    ModelRateLimitError,
    ModelRequest,
    ModelTimeoutError,
    TextDeltaEvent,
    TextPart,
)

from .fallback_logic_support import ControlledProvider, ProviderLifecycle, ProviderPlan


def request() -> ModelRequest:
    return ModelRequest(parts=[TextPart(text="request")])


def registry_for(plans: dict[str, ProviderPlan]) -> tuple[ModelRegistry, ProviderLifecycle]:
    """Register controlled providers through the public production registry API."""
    registry = ModelRegistry()
    lifecycle = ProviderLifecycle(plans=plans, attempts=[])
    ControlledProvider.lifecycle = lifecycle
    for name in plans:
        registry.register_llm("controlled", name)(ControlledProvider)
    return registry, lifecycle


def fallback(
    registry: ModelRegistry,
    primary: str,
    *backups: str,
    budget: float | None = None,
    strategy: ModelSelectionStrategy = "fallback",
) -> FallbackModel:
    model = registry.get_llm_with_fallback(
        f"controlled/{primary}",
        fallback_keys=[f"controlled/{name}" for name in backups],
        config=RouterConfig(),
        budget_usd=budget,
        strategy=strategy,
    )
    assert isinstance(model, FallbackModel)
    return model


@pytest.mark.anyio
async def test_public_factory_accepts_primary_before_backup() -> None:
    registry, lifecycle = registry_for(
        {"primary": ProviderPlan("primary"), "backup": ProviderPlan("backup")}
    )
    response = await fallback(registry, "primary", "backup").generate(request())
    assert response.text == "primary"
    assert lifecycle.attempts == ["primary"]


@pytest.mark.anyio
@pytest.mark.parametrize(
    ("error", "expected_attempts"),
    [
        (RuntimeError("error"), ["primary", "backup"]),
        (ModelTimeoutError("timeout", provider_info=None), ["primary", "primary", "backup"]),
        (ModelQuotaExhaustedError("quota", provider_info=None), ["primary", "backup"]),
        (ModelRateLimitError("limited", provider_info=None), ["primary", "primary", "backup"]),
    ],
)
async def test_public_factory_fails_over_in_strict_order(
    error: Exception, expected_attempts: list[str]
) -> None:
    registry, lifecycle = registry_for(
        {"primary": ProviderPlan(error=error), "backup": ProviderPlan("backup")}
    )
    response = await fallback(registry, "primary", "backup").generate(request())
    assert response.text == "backup"
    assert lifecycle.attempts == expected_attempts


@pytest.mark.anyio
async def test_public_factory_preserves_three_candidate_order() -> None:
    registry, lifecycle = registry_for(
        {
            "one": ProviderPlan(error=RuntimeError()),
            "two": ProviderPlan(error=RuntimeError()),
            "three": ProviderPlan("three"),
        }
    )
    response = await fallback(registry, "one", "two", "three").generate(request())
    assert response.text == "three"
    assert lifecycle.attempts == ["one", "two", "three"]


@pytest.mark.anyio
async def test_public_factory_parallel_strategy_returns_registered_provider_response() -> None:
    registry, lifecycle = registry_for({"one": ProviderPlan("one"), "two": ProviderPlan("two")})
    response = await fallback(registry, "one", "two", strategy="parallel").generate(request())
    assert response.text == "one"
    assert lifecycle.attempts == ["one", "two"]


@pytest.mark.anyio
async def test_public_factory_parallel_ignores_one_failed_candidate() -> None:
    registry, lifecycle = registry_for(
        {"one": ProviderPlan(error=RuntimeError("unavailable")), "two": ProviderPlan("two")}
    )
    response = await fallback(registry, "one", "two", strategy="parallel").generate(request())
    assert response.text == "two"
    assert lifecycle.attempts == ["one", "two"]


@pytest.mark.anyio
async def test_public_factory_parallel_exhausts_all_failed_candidates() -> None:
    registry, lifecycle = registry_for(
        {
            "one": ProviderPlan(error=RuntimeError("one")),
            "two": ProviderPlan(error=RuntimeError("two")),
        }
    )
    with pytest.raises(ModelExhaustedError, match="parallel mode"):
        await fallback(registry, "one", "two", strategy="parallel").generate(request())
    assert lifecycle.attempts == ["one", "two"]


@pytest.mark.anyio
async def test_public_factory_skips_unregistered_primary_for_registered_backup() -> None:
    registry, lifecycle = registry_for({"backup": ProviderPlan("backup")})
    response = await fallback(registry, "missing", "backup").generate(request())
    assert response.text == "backup"
    assert lifecycle.attempts == ["backup"]


@pytest.mark.anyio
async def test_public_factory_reports_exhaustion_without_provider_detail() -> None:
    registry, lifecycle = registry_for({"primary": ProviderPlan(error=RuntimeError("secret"))})
    with pytest.raises(ModelExhaustedError, match="All 1 candidate models failed") as error:
        await fallback(registry, "primary").generate(request())
    assert "secret" not in str(error.value)
    assert lifecycle.attempts == ["primary"]


@pytest.mark.anyio
async def test_public_factory_exhausts_multiple_generation_candidates_in_order() -> None:
    registry, lifecycle = registry_for(
        {
            "one": ProviderPlan(error=RuntimeError("one")),
            "two": ProviderPlan(error=RuntimeError("two")),
        }
    )
    with pytest.raises(ModelExhaustedError, match="All 2 candidate models failed"):
        await fallback(registry, "one", "two").generate(request())
    assert lifecycle.attempts == ["one", "two"]


@pytest.mark.anyio
async def test_public_factory_rejects_incompatible_candidates() -> None:
    registry, _ = registry_for(
        {
            "text": ProviderPlan(
                capabilities=ModelCapabilities(supports_text=True, supports_image=False)
            )
        }
    )
    with pytest.raises(ModelCapabilityError):
        await fallback(registry, "text").generate(
            ModelRequest(parts=[ImagePart(mime="image/png", data_b64="AA==")])
        )


@pytest.mark.anyio
async def test_public_factory_stops_after_budget_exceeded() -> None:
    registry, lifecycle = registry_for(
        {"primary": ProviderPlan("primary", cost=2.0), "backup": ProviderPlan("backup")}
    )
    with pytest.raises(ModelBudgetExceededError):
        await fallback(registry, "primary", "backup", budget=1.0).generate(request())
    assert lifecycle.attempts == ["primary"]


@pytest.mark.anyio
async def test_public_factory_accepts_response_within_budget() -> None:
    registry, lifecycle = registry_for({"primary": ProviderPlan("primary", cost=0.5)})
    response = await fallback(registry, "primary", budget=1.0).generate(request())
    assert response.text == "primary"
    assert lifecycle.attempts == ["primary"]


@pytest.mark.anyio
async def test_public_factory_exhausts_when_no_candidate_can_be_created() -> None:
    registry, lifecycle = registry_for({})
    with pytest.raises(ModelExhaustedError, match="No candidate models could be initialized"):
        await fallback(registry, "missing").generate(request())
    assert lifecycle.attempts == []


@pytest.mark.anyio
async def test_public_factory_cost_priority_preserves_declared_order() -> None:
    registry, lifecycle = registry_for(
        {
            "primary": ProviderPlan(error=RuntimeError("unavailable")),
            "backup": ProviderPlan("backup"),
        }
    )
    response = await fallback(registry, "primary", "backup", strategy="cost-priority").generate(
        request()
    )
    assert response.text == "backup"
    assert lifecycle.attempts == ["primary", "backup"]


@pytest.mark.anyio
async def test_public_factory_streams_backup_after_error_event() -> None:
    registry, lifecycle = registry_for(
        {"primary": ProviderPlan(stream_error=True), "backup": ProviderPlan("backup")}
    )
    events = [event async for event in fallback(registry, "primary", "backup").stream(request())]
    assert [event.delta for event in events if isinstance(event, TextDeltaEvent)] == ["backup"]
    assert not any(isinstance(event, ErrorEvent) for event in events)
    assert lifecycle.attempts == ["primary", "backup"]


@pytest.mark.anyio
async def test_public_factory_streams_primary_success_without_backup() -> None:
    registry, lifecycle = registry_for(
        {"primary": ProviderPlan("primary"), "backup": ProviderPlan("backup")}
    )
    events = [event async for event in fallback(registry, "primary", "backup").stream(request())]
    assert [event.delta for event in events if isinstance(event, TextDeltaEvent)] == ["primary"]
    assert lifecycle.attempts == ["primary"]


@pytest.mark.anyio
async def test_public_factory_streams_terminal_exhaustion_after_raised_failures() -> None:
    registry, lifecycle = registry_for(
        {
            "one": ProviderPlan(error=RuntimeError()),
            "two": ProviderPlan(error=ModelQuotaExhaustedError("quota", provider_info=None)),
        }
    )
    events = [event async for event in fallback(registry, "one", "two").stream(request())]
    assert len([event for event in events if isinstance(event, ErrorEvent)]) == 1
    assert lifecycle.attempts == ["one", "two"]


def test_public_factory_uses_primary_for_token_count() -> None:
    registry, _ = registry_for({"primary": ProviderPlan(), "backup": ProviderPlan()})
    assert fallback(registry, "primary", "backup").get_token_count("one two") == 2


def test_public_factory_rejects_tool_binding_without_provider_support() -> None:
    registry, _ = registry_for({"primary": ProviderPlan()})
    with pytest.raises(AttributeError, match="No candidate model supports bind_tools"):
        fallback(registry, "primary").bind_tools([])


@pytest.mark.anyio
async def test_identity_scopes_do_not_mutate_or_cross_fallback_candidates() -> None:
    registry, lifecycle = registry_for(
        {"tenant-a": ProviderPlan("tenant-a"), "tenant-b": ProviderPlan("tenant-b")}
    )
    config = RouterConfig()
    tenant_a = FallbackModel(
        registry,
        ["controlled/tenant-a"],
        "fallback",
        config,
        tenant_id="tenant-a",
        project_id="project-a",
    )
    tenant_b = FallbackModel(
        registry,
        ["controlled/tenant-b"],
        "fallback",
        config,
        tenant_id="tenant-b",
        project_id="project-b",
    )
    first = await tenant_a.generate(request())
    second = await tenant_b.generate(request())
    assert [first.raw_provider.model_key, second.raw_provider.model_key] == [
        "controlled/tenant-a",
        "controlled/tenant-b",
    ]
    assert lifecycle.attempts == ["tenant-a", "tenant-b"]
    assert config == RouterConfig()


pytestmark = pytest.mark.ordinary
