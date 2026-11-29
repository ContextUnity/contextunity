"""Load the canonical model-price catalog and calculate token costs."""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass
from datetime import date
from decimal import Decimal
from functools import lru_cache
from importlib.resources import files
from io import StringIO
from typing import Literal

from contextunity.core.parsing import yaml_load
from contextunity.core.sdk.provider_usage import (
    ANTHROPIC_USAGE_SCHEMA_V1,
    GOOGLE_USAGE_SCHEMA_V1,
    OPENAI_USAGE_SCHEMA_V1,
    ProviderUsageDetails,
    ProviderUsageDetailSchema,
    ProviderUsageRelation,
    ProviderUsageUnit,
)
from pydantic import BaseModel, ConfigDict, Field, StrictStr, model_validator

_MILLION = Decimal(1_000_000)
_PRICE_DATA = "data/model_pricing.yaml"
_PROVIDER_SCHEMAS: dict[str, ProviderUsageDetailSchema] = {
    "anthropic": ANTHROPIC_USAGE_SCHEMA_V1,
    "google": GOOGLE_USAGE_SCHEMA_V1,
    "vertex": GOOGLE_USAGE_SCHEMA_V1,
    "openai": OPENAI_USAGE_SCHEMA_V1,
}


def provider_usage_schema(provider: str) -> ProviderUsageDetailSchema | None:
    """Resolve the canonical Core schema for a provider id."""
    return _PROVIDER_SCHEMAS.get(provider)


class ModelPriceRate(BaseModel):
    """One effective-date and input-length band of per-million-token prices."""

    model_config = ConfigDict(extra="forbid", frozen=True)

    effective_from: date
    effective_until: date | None = None
    min_input_tokens: int = Field(default=0, ge=0)
    max_input_tokens: int | None = Field(default=None, ge=0)
    input_per_million: Decimal = Field(ge=0)
    cached_input_per_million: Decimal | None = Field(default=None, ge=0)
    output_per_million: Decimal = Field(ge=0)

    @model_validator(mode="after")
    def validate_range(self) -> "ModelPriceRate":
        """Reject empty date and input-token bands."""
        if self.effective_until is not None and self.effective_until < self.effective_from:
            raise ValueError("effective_until must not precede effective_from")
        if self.max_input_tokens is not None and self.max_input_tokens < self.min_input_tokens:
            raise ValueError("max_input_tokens must not be below min_input_tokens")
        return self


class ModelPriceEntry(BaseModel):
    """Canonical aliases, verification evidence, and prices for one provider model."""

    model_config = ConfigDict(extra="forbid", frozen=True)

    model_key: StrictStr = Field(min_length=1)
    aliases: tuple[StrictStr, ...] = ()
    provider: StrictStr = Field(min_length=1)
    model_type: Literal["llm", "classifier", "embedding"] = "llm"
    tier: Literal["frontier", "reasoning", "balanced", "fast", "small", "large"] | None = None
    supports_fast_mode: bool = False
    released_on: date
    verified_at: date
    source_url: StrictStr = Field(min_length=8)
    pricing_url: StrictStr = Field(min_length=8)
    max_output_tokens: int | None = Field(default=None, ge=1, strict=True)
    max_output_tokens_source_url: StrictStr | None = Field(default=None, min_length=8)
    max_output_tokens_verified_at: date | None = None
    max_output_tokens_note: StrictStr | None = None
    cache_usage_schema_id: StrictStr | None = None
    cache_usage_key: StrictStr | None = None
    rates: tuple[ModelPriceRate, ...] = Field(min_length=1)

    @model_validator(mode="after")
    def validate_cache_contract(self) -> "ModelPriceEntry":
        """Validate cache metadata and evidence for billed output-token bounds."""
        if (self.cache_usage_schema_id is None) != (self.cache_usage_key is None):
            raise ValueError("cache usage schema and key must be declared together")
        for url in (self.source_url, self.pricing_url):
            if not url.startswith("https://"):
                raise ValueError("model source URLs must use HTTPS")
        bound_evidence = (
            self.max_output_tokens_source_url is not None,
            self.max_output_tokens_verified_at is not None,
        )
        if self.max_output_tokens is None:
            if any(bound_evidence) or self.max_output_tokens_note is not None:
                raise ValueError("output token bound evidence requires a declared bound")
        else:
            source_url = self.max_output_tokens_source_url
            verified_at = self.max_output_tokens_verified_at
            if source_url is None or verified_at is None:
                raise ValueError("output token bound requires a source URL and check date")
            if not source_url.startswith("https://"):
                raise ValueError("output token bound source URL must use HTTPS")
        if (
            self.model_type == "llm"
            and self.provider != "local"
            and any(rate.output_per_million > 0 for rate in self.rates)
            and self.max_output_tokens is None
        ):
            raise ValueError("billed remote language models require a verified output token bound")
        if self.cache_usage_key is not None:
            schema = provider_usage_schema(self.provider)
            field = schema.field_map().get(self.cache_usage_key) if schema is not None else None
            if (
                schema is None
                or schema.schema_id != self.cache_usage_schema_id
                or field is None
                or field.unit is not ProviderUsageUnit.TOKENS
                or field.relation is not ProviderUsageRelation.INPUT_SUBSET
            ):
                raise ValueError("cache usage counter is not declared by the provider schema")
            if any(rate.cached_input_per_million is None for rate in self.rates):
                raise ValueError("cache-enabled model rates must price cached input")
        return self


class ModelPriceCatalog(BaseModel):
    """Validated catalog snapshot and the release-date eligibility threshold."""

    model_config = ConfigDict(extra="forbid", frozen=True)

    schema_version: Literal[1]
    verified_at: date
    minimum_release_date: date
    models: tuple[ModelPriceEntry, ...]

    @model_validator(mode="after")
    def validate_catalog(self) -> "ModelPriceCatalog":
        """Require fresh generative models and globally unique exact aliases."""
        aliases: set[str] = set()
        for model in self.models:
            if (
                model.model_type == "llm"
                and model.provider != "local"
                and model.released_on < self.minimum_release_date
            ):
                raise ValueError(f"model {model.model_key!r} is older than the catalog cutoff")
            for alias in (model.model_key, *model.aliases):
                if alias in aliases:
                    raise ValueError(f"duplicate model-price alias: {alias}")
                aliases.add(alias)
            _validate_non_overlapping_rates(model)
        if self.minimum_release_date > self.verified_at:
            raise ValueError("minimum_release_date cannot follow verified_at")
        return self

    def get_default_model(
        self,
        model_type: Literal["llm", "classifier", "embedding"] = "llm",
        tier: str | None = "balanced",
    ) -> str:
        """Resolve the canonical default model key for a modality and capability tier."""
        if model_type == "llm":
            canonical = {
                "frontier": "openai/gpt-6-astra",
                "reasoning": "openai/gpt-6.1-sol",
                "balanced": "openai/gpt-6-luna",
                "fast": "anthropic/claude-haiku-5-5",
            }
            if tier in canonical:
                return canonical[tier]
        elif model_type == "classifier":
            return "subq/subq-snap-preview"
        elif model_type == "embedding":
            canonical_emb = {
                "small": "openai/text-embedding-3-small",
                "large": "openai/text-embedding-3-large",
            }
            if tier in canonical_emb:
                return canonical_emb[tier]

        for model in self.models:
            if model.model_type == model_type and (tier is None or model.tier == tier):
                return model.model_key
        raise KeyError(f"No default model found for model_type={model_type!r}, tier={tier!r}")


@dataclass(frozen=True, slots=True)
class CostEstimate:
    """Exact USD input, output, and total charges for one model invocation."""

    input_cost: Decimal
    output_cost: Decimal
    total_cost: Decimal


_LOCAL_PRICE_ENTRY = ModelPriceEntry(
    model_key="local/*",
    aliases=("local-vllm/*",),
    provider="local",
    model_type="llm",
    tier="balanced",
    supports_fast_mode=False,
    released_on=date(2026, 1, 1),
    verified_at=date(2026, 10, 18),
    source_url="https://github.com/vllm-project/vllm",
    pricing_url="https://github.com/vllm-project/vllm",
    rates=(
        ModelPriceRate(
            effective_from=date(2026, 1, 1),
            input_per_million=Decimal("0.00"),
            cached_input_per_million=Decimal("0.00"),
            output_per_million=Decimal("0.00"),
        ),
    ),
)


def _input_bands_overlap(left: ModelPriceRate, right: ModelPriceRate) -> bool:
    """Return whether two inclusive input-token ranges overlap."""
    left_end = left.max_input_tokens if left.max_input_tokens is not None else 2**63 - 1
    right_end = right.max_input_tokens if right.max_input_tokens is not None else 2**63 - 1
    return max(left.min_input_tokens, right.min_input_tokens) <= min(left_end, right_end)


def _date_bands_overlap(left: ModelPriceRate, right: ModelPriceRate) -> bool:
    """Return whether two inclusive effective-date ranges overlap."""
    left_end = left.effective_until or date.max
    right_end = right.effective_until or date.max
    return max(left.effective_from, right.effective_from) <= min(left_end, right_end)


def _validate_non_overlapping_rates(entry: ModelPriceEntry) -> None:
    """Reject ambiguous effective rates for a model."""
    for index, left in enumerate(entry.rates):
        for right in entry.rates[index + 1 :]:
            if _date_bands_overlap(left, right) and _input_bands_overlap(left, right):
                raise ValueError(f"overlapping price bands for {entry.model_key!r}")


@lru_cache(maxsize=1)
def load_price_catalog() -> ModelPriceCatalog:
    """Load and validate the packaged YAML model-price catalog."""
    resource = files(__package__).joinpath(_PRICE_DATA)
    wire_value = yaml_load(StringIO(resource.read_text(encoding="utf-8")))
    return ModelPriceCatalog.model_validate(wire_value)


@lru_cache(maxsize=1)
def _model_aliases() -> Mapping[str, ModelPriceEntry]:
    """Build the exact, case-sensitive alias map for the packaged catalog."""
    aliases: dict[str, ModelPriceEntry] = {}
    for entry in load_price_catalog().models:
        for alias in (entry.model_key, *entry.aliases):
            aliases[alias] = entry
    return aliases


def get_model_price(model_key: str) -> ModelPriceEntry | None:
    """Return the price entry for an exact canonical key, alias, or local wildcard."""
    if not model_key:
        return None
    entry = _model_aliases().get(model_key)
    if entry is not None:
        return entry
    if model_key.startswith("local/") or model_key.startswith("local-vllm/"):
        return _LOCAL_PRICE_ENTRY
    return None


def get_default_model(
    model_type: Literal["llm", "classifier", "embedding"] = "llm",
    tier: str | None = "balanced",
) -> str:
    """Resolve the default model key for a given modality and tier."""
    return load_price_catalog().get_default_model(model_type=model_type, tier=tier)


def _cached_input_tokens(
    entry: ModelPriceEntry,
    details: ProviderUsageDetails | None,
    *,
    input_tokens: int,
    output_tokens: int,
) -> int:
    """Return only cache-read tokens validated against the provider contract."""
    if details is None or entry.cache_usage_schema_id is None or entry.cache_usage_key is None:
        return 0
    schema = provider_usage_schema(entry.provider)
    if schema is None or schema.schema_id != entry.cache_usage_schema_id:
        return 0
    try:
        details.validate_against(schema, input_tokens=input_tokens, output_tokens=output_tokens)
    except ValueError:
        return 0
    return details.values.get(entry.cache_usage_key, 0)


def calculate_model_cost(
    model_key: str,
    input_tokens: int,
    output_tokens: int,
    *,
    phase: Literal["preflight", "settlement"] = "settlement",
    service_tier: Literal["standard", "fast", "flex"] = "standard",
    cached_input_tokens: int = 0,
    provider_details: ProviderUsageDetails | None = None,
    as_of: date | None = None,
) -> CostEstimate | None:
    """Calculate a model charge, supporting conservative preflight, service tiers, and cache reads.

    Unknown models, invalid token totals, and dates outside a published rate
    schedule return ``None`` so callers can fail closed. Preflight always uses
    the full uncached input rate. Settlement discounts provider counters or declared
    cached token counts. Service tier multipliers (2.0x for fast, 0.5x for flex) apply
    uniformly.
    """
    if phase not in ("preflight", "settlement"):
        raise ValueError("phase must be 'preflight' or 'settlement'")
    if service_tier not in ("standard", "fast", "flex"):
        raise ValueError(f"Invalid service_tier: {service_tier!r}")
    if (
        not model_key
        or isinstance(input_tokens, bool)
        or isinstance(output_tokens, bool)
        or input_tokens < 0
        or output_tokens < 0
    ):
        return None

    entry = get_model_price(model_key)
    if entry is None:
        return None

    rate = _effective_rate(entry, input_tokens=input_tokens, as_of=as_of or date.today())
    if rate is None:
        return None

    cached_tokens = 0
    if phase == "settlement" and rate.cached_input_per_million is not None:
        if provider_details is not None:
            cached_tokens = _cached_input_tokens(
                entry,
                provider_details,
                input_tokens=input_tokens,
                output_tokens=output_tokens,
            )
        elif cached_input_tokens > 0:
            cached_tokens = min(input_tokens, max(0, cached_input_tokens))

    uncached_tokens = input_tokens - cached_tokens

    multiplier = Decimal("1.0")
    if service_tier == "fast":
        multiplier = Decimal("2.0")
    elif service_tier == "flex":
        multiplier = Decimal("0.5")

    input_cost = (
        (
            Decimal(uncached_tokens) * rate.input_per_million
            + Decimal(cached_tokens) * (rate.cached_input_per_million or rate.input_per_million)
        )
        / _MILLION
    ) * multiplier

    output_cost = (Decimal(output_tokens) * rate.output_per_million / _MILLION) * multiplier

    return CostEstimate(
        input_cost=input_cost,
        output_cost=output_cost,
        total_cost=input_cost + output_cost,
    )


def _effective_rate(
    entry: ModelPriceEntry,
    *,
    input_tokens: int,
    as_of: date,
) -> ModelPriceRate | None:
    """Select the unique rate band active on a date and prompt length."""
    for rate in entry.rates:
        if as_of < rate.effective_from or (rate.effective_until is not None and as_of > rate.effective_until):
            continue
        if input_tokens < rate.min_input_tokens:
            continue
        if rate.max_input_tokens is not None and input_tokens > rate.max_input_tokens:
            continue
        return rate
    return None


__all__ = [
    "CostEstimate",
    "ModelPriceCatalog",
    "ModelPriceEntry",
    "ModelPriceRate",
    "calculate_model_cost",
    "get_default_model",
    "get_model_price",
    "load_price_catalog",
    "provider_usage_schema",
]
