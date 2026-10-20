"""Contract tests for shared model-price estimation, modality tiers, and cache settlement."""

from __future__ import annotations

import math
from datetime import date
from decimal import Decimal

import pytest
from contextunity.core.sdk.provider_usage import ANTHROPIC_USAGE_SCHEMA_V1, ProviderUsageDetails
from contextunity.forge.dashboard.pages.cost import (
    estimate_cost as estimate_forge_cost,
)
from contextunity.forge.dashboard.pages.cost import (
    estimate_trace_cost,
)

from contextunity.router.modules.models import pricing as model_pricing
from contextunity.router.modules.models.base import BaseModel
from contextunity.router.modules.models.pricing import (
    ModelPriceCatalog,
    ModelPriceEntry,
    ModelPriceRate,
    calculate_model_cost,
    get_default_model,
    get_model_price,
    load_price_catalog,
)
from contextunity.router.modules.models.types import (
    ModelBudgetExceededError,
    ModelRequest,
    TextPart,
    UsageStats,
)


def test_usage_cost_uses_cold_rate_before_call_and_cache_rate_after_call() -> None:
    """Preflight reserves at base input price; settlement discounts admitted cache hits."""
    preflight = UsageStats(input_tokens=1_000, output_tokens=100).estimate_cost(
        "anthropic/claude-sonnet-5-5"
    )
    settled = UsageStats(
        input_tokens=1_000,
        output_tokens=100,
        provider_details=ProviderUsageDetails(
            schema_id=ANTHROPIC_USAGE_SCHEMA_V1.schema_id,
            values={"anthropic.cache_read_input_tokens": 500},
        ),
    ).estimate_cost("anthropic/claude-sonnet-5-5")

    assert preflight.total_cost == 0.003
    assert settled.total_cost == 0.00205


def test_preflight_ignores_reported_cache_reads() -> None:
    """A pre-call reservation uses the full input rate even with details present."""
    estimate = calculate_model_cost(
        "anthropic/claude-sonnet-5-5",
        1_000,
        100,
        phase="preflight",
        provider_details=ProviderUsageDetails(
            schema_id=ANTHROPIC_USAGE_SCHEMA_V1.schema_id,
            values={"anthropic.cache_read_input_tokens": 500},
        ),
    )

    assert estimate is not None
    assert estimate.total_cost == Decimal("0.003")


def test_invalid_cache_details_fall_back_to_cold_input_rate() -> None:
    """An over-counted cache counter cannot lower the settled charge."""
    estimate = calculate_model_cost(
        "anthropic/claude-sonnet-5-5",
        1_000,
        100,
        phase="settlement",
        provider_details=ProviderUsageDetails(
            schema_id=ANTHROPIC_USAGE_SCHEMA_V1.schema_id,
            values={"anthropic.cache_read_input_tokens": 1_001},
        ),
    )

    assert estimate is not None
    assert estimate.total_cost == Decimal("0.003")


def test_direct_cached_input_tokens_settlement() -> None:
    """Explicit cached_input_tokens counter is discounted during settlement."""
    estimate = calculate_model_cost(
        "openai/gpt-6-luna",
        1_000,
        100,
        phase="settlement",
        cached_input_tokens=400,
    )

    assert estimate is not None
    # 600 uncached * $0.10/M = 0.00006
    # 400 cached * $0.01/M = 0.000004
    # 100 output * $0.50/M = 0.00005
    # total = 0.000114
    assert estimate.input_cost == Decimal("0.000064")
    assert estimate.output_cost == Decimal("0.00005")
    assert estimate.total_cost == Decimal("0.000114")


def test_openai_long_context_rates_are_selected_from_total_input_tokens() -> None:
    """Long-context input uses the higher published tier after 272K tokens."""
    short = calculate_model_cost("gpt-6.1-sol", 272_000, 0)
    long = calculate_model_cost("gpt-6.1-sol", 272_001, 0)

    assert short is not None
    assert long is not None
    assert short.input_cost == Decimal("0.544")
    assert long.input_cost == Decimal("1.088004")


def test_catalog_tracks_recent_models_and_scheduled_price_changes() -> None:
    """The catalog enforces the 60-day release cutoff for LLMs and future rate dates."""
    catalog = load_price_catalog()
    assert catalog.minimum_release_date == date(2026, 8, 18)
    assert all(isinstance(entry.verified_at, date) for entry in catalog.models)
    assert all(
        entry.released_on >= catalog.minimum_release_date
        for entry in catalog.models
        if entry.model_type == "llm" and entry.provider != "local"
    )
    assert get_model_price("typesafe/jev-1.13.0") is not None

    future_rate = calculate_model_cost(
        "vertex/gemini-3.8-flash",
        1_000_000,
        0,
        phase="preflight",
        as_of=date(2027, 1, 1),
    )
    assert future_rate is not None
    assert future_rate.input_cost == Decimal("1.65")


def test_price_entry_requires_its_own_verification_date() -> None:
    """A catalog-level date cannot substitute for each model's audit date."""
    entry = get_model_price("openai/gpt-6-astra")
    assert entry is not None

    payload = entry.model_dump()
    payload.pop("verified_at", None)
    with pytest.raises(ValueError, match="verified_at"):
        ModelPriceEntry.model_validate(payload)


def test_entry_verification_date_is_independent_of_catalog_snapshot_date() -> None:
    """A model's audit date can differ from the catalog snapshot verification date."""
    entry = get_model_price("openai/gpt-6-astra")
    catalog = load_price_catalog()
    assert entry is not None

    payload = catalog.model_dump()
    entry_payload = entry.model_dump()
    entry_payload["verified_at"] = date(2026, 10, 17)
    payload["models"] = (entry_payload,)
    independently_verified = ModelPriceCatalog.model_validate(payload)

    assert independently_verified.verified_at == date(2026, 10, 18)
    assert independently_verified.models[0].verified_at == date(2026, 10, 17)


def test_price_rate_rejects_reversed_effective_ranges() -> None:
    """A rate band must have an inclusive date range and input-token range."""
    base = {
        "effective_from": date(2026, 1, 2),
        "min_input_tokens": 10,
        "input_per_million": Decimal("1"),
        "output_per_million": Decimal("1"),
    }
    with pytest.raises(ValueError, match="effective_until must not precede"):
        ModelPriceRate.model_validate(base | {"effective_until": date(2026, 1, 1)})
    with pytest.raises(ValueError, match="max_input_tokens must not be below"):
        ModelPriceRate.model_validate(base | {"max_input_tokens": 9})


def test_price_entry_rejects_invalid_source_and_cache_contracts() -> None:
    """Source and provider-cache metadata must match their typed evidence contract."""
    entry = get_model_price("openai/gpt-6-astra")
    assert entry is not None

    cache_pair = entry.model_dump()
    cache_pair["cache_usage_key"] = None
    with pytest.raises(ValueError, match="must be declared together"):
        ModelPriceEntry.model_validate(cache_pair)

    source_url = entry.model_dump()
    source_url["source_url"] = "http://provider.example/model"
    with pytest.raises(ValueError, match="model source URLs must use HTTPS"):
        ModelPriceEntry.model_validate(source_url)

    bound_evidence = entry.model_dump()
    bound_evidence["max_output_tokens"] = None
    with pytest.raises(ValueError, match="evidence requires a declared bound"):
        ModelPriceEntry.model_validate(bound_evidence)

    unknown_counter = entry.model_dump()
    unknown_counter["cache_usage_key"] = "openai.unknown_cache_counter"
    with pytest.raises(ValueError, match="not declared by the provider schema"):
        ModelPriceEntry.model_validate(unknown_counter)

    unpriced_cache = entry.model_dump()
    unpriced_cache["rates"][0]["cached_input_per_million"] = None
    with pytest.raises(ValueError, match="must price cached input"):
        ModelPriceEntry.model_validate(unpriced_cache)


def test_catalog_rejects_stale_duplicate_and_overlapping_entries() -> None:
    """Catalog entries must meet release cutoffs and have unique unambiguous rates."""
    catalog = load_price_catalog()
    base_payload = catalog.model_dump()
    astra = get_model_price("openai/gpt-6-astra")
    assert astra is not None

    stale_entry = astra.model_dump()
    stale_entry["released_on"] = date(2026, 8, 17)
    stale_catalog = base_payload | {"models": (stale_entry,)}
    with pytest.raises(ValueError, match="older than the catalog cutoff"):
        ModelPriceCatalog.model_validate(stale_catalog)

    duplicate_catalog = base_payload | {"models": (astra.model_dump(), astra.model_dump())}
    with pytest.raises(ValueError, match="duplicate model-price alias"):
        ModelPriceCatalog.model_validate(duplicate_catalog)

    overlapping_entry = astra.model_dump()
    overlapping_entry["rates"] = (overlapping_entry["rates"][0],) * 2
    overlapping_catalog = base_payload | {"models": (overlapping_entry,)}
    with pytest.raises(ValueError, match="overlapping price bands"):
        ModelPriceCatalog.model_validate(overlapping_catalog)

    invalid_cutoff = base_payload | {
        "minimum_release_date": date(2026, 10, 19),
        "models": (),
    }
    with pytest.raises(ValueError, match="cannot follow verified_at"):
        ModelPriceCatalog.model_validate(invalid_cutoff)


def test_catalog_default_uses_first_matching_noncanonical_tier() -> None:
    """A catalog fallback resolves matching entries when a tier has no canonical default."""
    embedding = get_model_price("openai/text-embedding-3-small")
    assert embedding is not None
    payload = embedding.model_dump()
    payload["model_key"] = "openai/custom-embedding"
    payload["aliases"] = ()
    payload["tier"] = None
    entry = ModelPriceEntry.model_validate(payload)
    catalog = ModelPriceCatalog(
        schema_version=1,
        verified_at=date(2026, 10, 18),
        minimum_release_date=date(2026, 8, 18),
        models=(entry,),
    )

    assert catalog.get_default_model(model_type="embedding", tier=None) == entry.model_key
    with pytest.raises(KeyError, match="No default model"):
        catalog.get_default_model(model_type="embedding", tier="nonexistent")
    with pytest.raises(KeyError, match="No default model"):
        catalog.get_default_model(
            model_type="unsupported",  # type: ignore[arg-type]
            tier=None,
        )


def test_unknown_model_names_fail_closed() -> None:
    """Only exact eligible identifiers resolve to a price."""
    assert get_model_price("") is None
    assert calculate_model_cost("anthropic/claude-sonnet-5-5-preview", 100, 10) is None
    assert calculate_model_cost("openai/gpt-6-luna-preview", 100, 10) is None


def test_cost_estimate_rejects_invalid_phase_and_token_totals() -> None:
    """Invalid runtime values fail closed instead of producing a partial charge."""
    with pytest.raises(ValueError, match="phase must be"):
        calculate_model_cost(
            "openai/gpt-6-luna",
            1,
            1,
            phase="preflightx",  # type: ignore[arg-type]
        )

    assert calculate_model_cost("openai/gpt-6-luna", -1, 1) is None
    assert calculate_model_cost("openai/gpt-6-luna", 1, -1) is None
    assert calculate_model_cost("openai/gpt-6-luna", True, 1) is None
    assert calculate_model_cost("openai/gpt-6-luna", 1, True) is None
    assert calculate_model_cost("openai/gpt-6-luna", 1, 1, as_of=date(2026, 8, 17)) is None


def test_cost_estimate_rejects_input_below_first_published_band(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """An input count below every published band returns no estimate."""
    entry = ModelPriceEntry(
        model_key="provider/banded-model",
        provider="provider",
        model_type="classifier",
        released_on=date(2026, 1, 1),
        verified_at=date(2026, 10, 18),
        source_url="https://provider.example/models",
        pricing_url="https://provider.example/pricing",
        rates=(
            ModelPriceRate(
                effective_from=date(2026, 1, 1),
                min_input_tokens=10,
                max_input_tokens=20,
                input_per_million=Decimal("1"),
                output_per_million=Decimal("0"),
            ),
        ),
    )

    def resolve_entry(_model_key: str) -> ModelPriceEntry:
        return entry

    monkeypatch.setattr(model_pricing, "get_model_price", resolve_entry)

    assert calculate_model_cost("provider/banded-model", 9, 0) is None


def test_openai_decisions_uses_its_published_input_only_rate() -> None:
    """The Decisions endpoint charges $0.10 per million input tokens."""
    estimate = calculate_model_cost("openai/decisions/gpt-6-luna", 50, 2)

    assert estimate is not None
    assert estimate.input_cost == Decimal("0.000005")
    assert estimate.output_cost == Decimal("0")
    assert estimate.total_cost == Decimal("0.000005")


def test_forge_dashboard_uses_shared_rates_and_settled_trace_cost() -> None:
    """Forge trace estimates use the catalog and prefer Router settlement totals."""
    assert estimate_forge_cost("openai/gpt-6-luna", 1_000, 100) == 0.00015
    assert (
        estimate_trace_cost(
            {
                "metadata": {"model_key": "openai/gpt-6-luna"},
                "token_usage": {"input_tokens": 1_000, "output_tokens": 100, "cost_micros": 77},
            }
        )
        == 0.000077
    )


def test_default_model_resolution_by_tier_and_modality() -> None:
    """get_default_model cleanly resolves the canonical 2026 models for each tier."""
    assert get_default_model("llm", "frontier") == "openai/gpt-6-astra"
    assert get_default_model("llm", "reasoning") == "openai/gpt-6.1-sol"
    assert get_default_model("llm", "balanced") == "openai/gpt-6-luna"
    assert get_default_model("llm", "fast") == "anthropic/claude-haiku-5-5"

    assert get_default_model("classifier") == "subq/subq-snap-preview"

    assert get_default_model("embedding", "small") == "openai/text-embedding-3-small"
    assert get_default_model("embedding", "large") == "openai/text-embedding-3-large"

    with pytest.raises(KeyError, match="No default model"):
        get_default_model("llm", "nonexistent_tier")


def test_frontier_models_isolation_and_pricing() -> None:
    """Frontier models are isolated in tier frontier with verified $10-$20 rates."""
    astra_entry = get_model_price("openai/gpt-6-astra")
    assert astra_entry is not None
    assert astra_entry.tier == "frontier"
    assert astra_entry.model_type == "llm"

    fable_entry = get_model_price("anthropic/claude-fable-5-1")
    assert fable_entry is not None
    assert fable_entry.tier == "frontier"
    assert fable_entry.model_type == "llm"

    # 100k input, 20k output on Astra: (100k * 10 + 20k * 50) / 1M = 1.0 + 1.0 = $2.00
    astra_cost = calculate_model_cost("openai/gpt-6-astra", 100_000, 20_000)
    assert astra_cost is not None
    assert astra_cost.input_cost == Decimal("1.00")
    assert astra_cost.output_cost == Decimal("1.00")
    assert astra_cost.total_cost == Decimal("2.00")

    # 100k input, 20k output on Fable: (100k * 10 + 20k * 50) / 1M = 1.0 + 1.0 = $2.00
    fable_cost = calculate_model_cost("anthropic/claude-fable-5-1", 100_000, 20_000)
    assert fable_cost is not None
    assert fable_cost.input_cost == Decimal("1.00")
    assert fable_cost.output_cost == Decimal("1.00")
    assert fable_cost.total_cost == Decimal("2.00")


def test_fast_mode_service_tier_multipliers() -> None:
    """Service tiers apply exact multipliers (standard=1.0x, fast=2.0x, flex=0.5x)."""
    std = calculate_model_cost("gpt-6-luna", 100_000, 10_000, service_tier="standard")
    fast = calculate_model_cost("gpt-6-luna", 100_000, 10_000, service_tier="fast")
    flex = calculate_model_cost("gpt-6-luna", 100_000, 10_000, service_tier="flex")

    assert std is not None
    assert fast is not None
    assert flex is not None

    # Base cost: 100k * 0.10/M = 0.01 in; 10k * 0.50/M = 0.005 out -> 0.015 total
    assert std.total_cost == Decimal("0.015")
    assert fast.total_cost == Decimal("0.030")
    assert flex.total_cost == Decimal("0.0075")

    with pytest.raises(ValueError, match="Invalid service_tier"):
        calculate_model_cost("gpt-6-luna", 100_000, 10_000, service_tier="unsupported")  # type: ignore[arg-type]


def test_local_wildcards_zero_cost_policy() -> None:
    """Local inference (local/* and local-vllm/*) bypasses token costs with $0.00 rates."""
    ollama_cost = calculate_model_cost("local/qwen-2.5-coder-32b", 500_000, 100_000)
    vllm_cost = calculate_model_cost("local-vllm/deepseek-r1", 1_000_000, 200_000)

    assert ollama_cost is not None
    assert ollama_cost.input_cost == Decimal("0.00")
    assert ollama_cost.output_cost == Decimal("0.00")
    assert ollama_cost.total_cost == Decimal("0.00")

    assert vllm_cost is not None
    assert vllm_cost.input_cost == Decimal("0.00")
    assert vllm_cost.output_cost == Decimal("0.00")
    assert vllm_cost.total_cost == Decimal("0.00")

    local_price = get_model_price("local/custom-fine-tuned-model")
    assert local_price is not None
    assert local_price.provider == "local"
    assert local_price.verified_at == date(2026, 10, 18)

    local_with_provider_details = calculate_model_cost(
        "local/custom-fine-tuned-model",
        500,
        100,
        provider_details=ProviderUsageDetails(schema_id="unknown.provider.schema/v1", values={}),
    )
    assert local_with_provider_details is not None
    assert local_with_provider_details.total_cost == Decimal("0.00")


def test_unavailable_provider_usage_schema_keeps_cold_settlement_cost(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Cache details cannot discount usage when the provider schema is unavailable."""

    def no_provider_schema(_provider: str) -> None:
        return None

    monkeypatch.setattr(model_pricing, "provider_usage_schema", no_provider_schema)
    estimate = calculate_model_cost(
        "anthropic/claude-sonnet-5-5",
        1_000,
        100,
        provider_details=ProviderUsageDetails(
            schema_id="anthropic.messages.usage/v1",
            values={"anthropic.cache_read_input_tokens": 500},
        ),
    )

    assert estimate is not None
    assert estimate.total_cost == Decimal("0.003")


def test_embedding_models_pricing_and_zero_output() -> None:
    """Embedding models are first-class catalog citizens with zero output token charge."""
    emb_small = calculate_model_cost("openai/text-embedding-3-small", 1_000_000, 0)
    emb_large = calculate_model_cost("openai/text-embedding-3-large", 1_000_000, 0)
    voyage_large = calculate_model_cost("voyage/voyage-4", 1_000_000, 0)
    voyage_small = calculate_model_cost("voyage/voyage-4-lite", 1_000_000, 0)
    vertex_emb = calculate_model_cost("vertex/text-embedding-005", 1_000_000, 0)

    assert emb_small is not None and emb_small.total_cost == Decimal("0.02")
    assert emb_large is not None and emb_large.total_cost == Decimal("0.13")
    assert voyage_large is not None and voyage_large.total_cost == Decimal("0.06")
    assert voyage_small is not None and voyage_small.total_cost == Decimal("0.02")
    assert vertex_emb is not None and vertex_emb.total_cost == Decimal("0.10")

    # Output tokens on embedding models incur $0 output cost
    emb_with_output = calculate_model_cost("openai/text-embedding-3-small", 1_000_000, 10_000)
    assert emb_with_output is not None
    assert emb_with_output.output_cost == Decimal("0")
    assert emb_with_output.total_cost == Decimal("0.02")


def test_billed_model_api_output_bounds_have_catalog_provenance() -> None:
    """Every billed LLM has its verified synchronous provider output bound."""
    expected_bounds = {
        "openai/gpt-6-astra": 128_000,
        "openai/gpt-6.1-sol": 128_000,
        "openai/gpt-6-luna": 128_000,
        "anthropic/claude-fable-5-1": 128_000,
        "anthropic/claude-opus-5-5": 128_000,
        "anthropic/claude-sonnet-5-5": 128_000,
        "anthropic/claude-haiku-5-5": 128_000,
        "vertex/gemini-3.7-flash": 65_536,
        "vertex/gemini-2.5-flash-lite": 65_536,
        "vertex/gemini-4-argon": 1_048_576,
        "inception/mercury-2.5": 65_536,
    }
    for model_key, expected in expected_bounds.items():
        entry = get_model_price(model_key)
        assert entry is not None
        assert entry.max_output_tokens == expected
        assert entry.max_output_tokens_source_url is not None
        assert entry.max_output_tokens_source_url.startswith("https://")
        assert entry.max_output_tokens_verified_at == date(2026, 10, 19)

    argon = get_model_price("vertex/gemini-4-argon")
    assert argon is not None
    assert "SDK continuation" in (argon.max_output_tokens_note or "")


@pytest.mark.parametrize("invalid_bound", [0, True, 128_000.5, -1])
def test_billed_model_output_bound_schema_rejects_invalid_caps(
    invalid_bound: object,
) -> None:
    """Remote LLM API caps must be positive whole integers."""
    entry = get_model_price("openai/gpt-6-astra")
    assert entry is not None

    invalid_cap = entry.model_dump()
    invalid_cap["max_output_tokens"] = invalid_bound
    with pytest.raises(ValueError):
        ModelPriceEntry.model_validate(invalid_cap)

    invalid_evidence = entry.model_dump()
    invalid_evidence["max_output_tokens_source_url"] = "http://provider.example/models"
    with pytest.raises(ValueError, match="must use HTTPS"):
        ModelPriceEntry.model_validate(invalid_evidence)

    missing_date = entry.model_dump()
    missing_date["max_output_tokens_verified_at"] = None
    with pytest.raises(ValueError, match="requires a source URL and check date"):
        ModelPriceEntry.model_validate(missing_date)

    missing_bound = entry.model_dump()
    missing_bound["max_output_tokens"] = None
    missing_bound["max_output_tokens_source_url"] = None
    missing_bound["max_output_tokens_verified_at"] = None
    with pytest.raises(ValueError, match="require a verified output token bound"):
        ModelPriceEntry.model_validate(missing_bound)


def test_preflight_uses_forwarded_output_limit_and_effective_standard_tier() -> None:
    """Request token precedence narrows output cost and ignored flex cannot under-reserve."""
    model = BaseModel(provider="openai", model_name="gpt-6-luna")
    request = ModelRequest(
        parts=[TextPart(text="probe")],
        provider_config={"max_completion_tokens": 12, "service_tier": "flex"},
    )
    with_flex_key = model.estimate_cost(request)
    without_flex_key = model.estimate_cost(
        request.model_copy(update={"provider_config": {"max_completion_tokens": 12}})
    )
    expected = calculate_model_cost(
        model.model_key,
        len("probe") + 32,
        12,
        phase="preflight",
        service_tier="standard",
        cached_input_tokens=0,
    )

    assert expected is not None
    assert with_flex_key == without_flex_key
    assert with_flex_key == math.ceil(expected.total_cost * 1_000_000)


def test_unknown_billed_model_fails_preflight_while_zero_cost_local_model_passes() -> None:
    """Unknown prices fail before spend while known local zero-cost entries remain usable."""
    request = ModelRequest(parts=[TextPart(text="probe")])
    with pytest.raises(ModelBudgetExceededError, match="price unavailable"):
        BaseModel(provider="openai", model_name="unverified-model").estimate_cost(request)
    assert BaseModel(provider="local", model_name="custom-model").estimate_cost(request) == 0
