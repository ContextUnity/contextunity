"""Provider-adapter declarations and strict usage-detail extraction."""

from __future__ import annotations

from collections.abc import Mapping

from contextunity.core.sdk.provider_usage import (
    ANTHROPIC_USAGE_SCHEMA_V1,
    GOOGLE_USAGE_SCHEMA_V1,
    OPENAI_USAGE_SCHEMA_V1,
    ProviderUsageDetails,
    ProviderUsageDetailSchema,
)
from contextunity.core.types import is_object_dict

_PROVIDER_SCHEMAS: dict[str, ProviderUsageDetailSchema] = {
    "anthropic": ANTHROPIC_USAGE_SCHEMA_V1,
    "google": GOOGLE_USAGE_SCHEMA_V1,
    "vertex": GOOGLE_USAGE_SCHEMA_V1,
    "openai": OPENAI_USAGE_SCHEMA_V1,
}


def provider_usage_schema(provider: str) -> ProviderUsageDetailSchema | None:
    """Resolve the adapter-owned schema for a canonical provider id."""
    return _PROVIDER_SCHEMAS.get(provider)


def _counter(mapping: Mapping[str, object], key: str) -> int | None:
    value = mapping.get(key)
    if value is None:
        return None
    if isinstance(value, bool) or not isinstance(value, int) or value < 0:
        raise ValueError("provider usage detail must be a non-negative integer")
    return value


def _mapping(value: object) -> Mapping[str, object]:
    if is_object_dict(value):
        return value
    if value is None:
        return {}
    raise ValueError("provider usage details must be a string-keyed mapping")


def langchain_provider_usage_details(
    *,
    provider: str,
    usage_metadata: Mapping[str, object],
    input_tokens: int,
    output_tokens: int,
) -> ProviderUsageDetails | None:
    """Extract only declared LangChain usage detail counters."""
    input_details = _mapping(usage_metadata.get("input_token_details"))
    output_details = _mapping(usage_metadata.get("output_token_details"))
    values: dict[str, int] = {}
    if provider == "anthropic":
        source_keys = {
            "cache_read": "anthropic.cache_read_input_tokens",
            "cache_creation": "anthropic.cache_creation_input_tokens",
            "ephemeral_5m_input_tokens": ("anthropic.cache_creation.ephemeral_5m_input_tokens"),
            "ephemeral_1h_input_tokens": ("anthropic.cache_creation.ephemeral_1h_input_tokens"),
        }
        for source, target in source_keys.items():
            value = _counter(input_details, source)
            if value is not None:
                values[target] = value
    elif provider in ("google", "vertex"):
        cache_read = _counter(input_details, "cache_read")
        reasoning = _counter(output_details, "reasoning")
        if cache_read is not None:
            values["google.cache_read_input_tokens"] = cache_read
        if reasoning is not None:
            values["google.reasoning_output_tokens"] = reasoning
    else:
        return None
    if not values:
        return None
    schema = provider_usage_schema(provider)
    if schema is None:
        raise ValueError("provider usage schema is unavailable")
    return ProviderUsageDetails(schema_id=schema.schema_id, values=values).validate_against(
        schema,
        input_tokens=input_tokens,
        output_tokens=output_tokens,
    )


def openai_provider_usage_details(
    *,
    usage: object,
    input_tokens: int,
    output_tokens: int,
) -> ProviderUsageDetails | None:
    """Extract declared counters from the typed OpenAI usage object."""
    input_details_obj = getattr(usage, "input_tokens_details", None)
    if input_details_obj is None:
        input_details_obj = getattr(usage, "prompt_tokens_details", None)
    output_details_obj = getattr(usage, "output_tokens_details", None)
    if output_details_obj is None:
        output_details_obj = getattr(usage, "completion_tokens_details", None)
    source = (
        (input_details_obj, "cached_tokens", "openai.cached_input_tokens"),
        (input_details_obj, "audio_tokens", "openai.audio_input_tokens"),
        (output_details_obj, "reasoning_tokens", "openai.reasoning_output_tokens"),
        (output_details_obj, "audio_tokens", "openai.audio_output_tokens"),
        (
            output_details_obj,
            "accepted_prediction_tokens",
            "openai.accepted_prediction_output_tokens",
        ),
        (
            output_details_obj,
            "rejected_prediction_tokens",
            "openai.rejected_prediction_output_tokens",
        ),
    )
    values: dict[str, int] = {}
    for obj, attribute, target in source:
        value = getattr(obj, attribute, None) if obj is not None else None
        if value is None:
            continue
        if isinstance(value, bool) or not isinstance(value, int) or value < 0:
            raise ValueError("provider usage detail must be a non-negative integer")
        values[target] = value
    if not values:
        return None
    return ProviderUsageDetails(
        schema_id=OPENAI_USAGE_SCHEMA_V1.schema_id,
        values=values,
    ).validate_against(
        OPENAI_USAGE_SCHEMA_V1,
        input_tokens=input_tokens,
        output_tokens=output_tokens,
    )


__all__ = [
    "langchain_provider_usage_details",
    "openai_provider_usage_details",
    "provider_usage_schema",
]
