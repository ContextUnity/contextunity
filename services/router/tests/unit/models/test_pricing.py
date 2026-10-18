"""Contract tests for shared model-price estimation, modality tiers, and cache settlement."""

from __future__ import annotations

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

from contextunity.router.modules.models.pricing import (
    calculate_model_cost,
    get_default_model,
    get_model_price,
    load_price_catalog,
)
from contextunity.router.modules.models.types import UsageStats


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


def test_unknown_model_names_fail_closed() -> None:
    """Only exact eligible identifiers resolve to a price."""
    assert calculate_model_cost("anthropic/claude-sonnet-5-5-preview", 100, 10) is None
    assert calculate_model_cost("openai/gpt-6-luna-preview", 100, 10) is None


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
