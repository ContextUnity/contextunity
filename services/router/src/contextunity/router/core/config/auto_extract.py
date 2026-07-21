"""Shared AutoExtract config models (router.yml C0 + graph config.memory C2).

Defaults live **once** here. Two public shapes:

- :class:`AutoExtractSettings` — full router.yml values (non-optional defaults).
- :class:`AutoExtractMemoryConfig` — graph override layer (all fields optional).

Flat legacy keys (``strategy`` / top-level ``hash_dedup`` / ``cooldown_seconds``)
are **rejected** — use nested ``graph_completion`` / ``user_message`` blocks.
"""

from __future__ import annotations

from typing import ClassVar

from contextunity.core.types import is_object_dict
from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator

# ── Single source of default values (no silent drift between C0 / C2) ──

AE_DEFAULT_ENABLED: bool = False
AE_DEFAULT_MIN_MESSAGES: int = 4
AE_DEFAULT_MAX_FACTS: int = 5
AE_DEFAULT_MAX_COST_USD: float = 0.001
AE_DEFAULT_CONFIDENCE: float = 0.65
AE_DEFAULT_EXTRACTION_MODEL: str = ""
AE_DEFAULT_GRAPH_COMPLETION_ENABLED: bool = True
AE_DEFAULT_HASH_DEDUP: bool = True
AE_DEFAULT_USER_MESSAGE_ENABLED: bool = False
AE_DEFAULT_COOLDOWN_SECONDS: int = 0
AE_DEFAULT_COORDINATION_LEASE_SECONDS: int = 300

_LEGACY_FLAT_KEYS: frozenset[str] = frozenset({"strategy", "hash_dedup", "cooldown_seconds"})


def _reject_legacy_auto_extract_flat_fields(data: object) -> object:
    """Fail closed on removed flat auto-extract keys."""
    if not is_object_dict(data):
        return data
    found = sorted(k for k in _LEGACY_FLAT_KEYS if k in data)
    if found:
        raise ValueError(
            "legacy auto_extract flat fields removed: "
            + ", ".join(found)
            + "; use nested graph_completion / user_message blocks"
        )
    return data


# ── Nested trigger blocks (C0 defaults) ───────────────────────────


class AutoExtractGraphCompletionSettings(BaseModel):
    """Extract scheduling after ``brain_memory_write`` (graph completion)."""

    model_config: ClassVar[ConfigDict] = ConfigDict(extra="forbid")

    enabled: bool = AE_DEFAULT_GRAPH_COMPLETION_ENABLED
    hash_dedup: bool = Field(
        default=AE_DEFAULT_HASH_DEDUP,
        description="Skip when conversation_hash was already extracted successfully (no timer).",
    )


class AutoExtractUserMessageSettings(BaseModel):
    """Extract scheduling after each user turn on an LLM node."""

    model_config: ClassVar[ConfigDict] = ConfigDict(extra="forbid")

    enabled: bool = AE_DEFAULT_USER_MESSAGE_ENABLED
    cooldown_seconds: int = Field(
        default=AE_DEFAULT_COOLDOWN_SECONDS,
        ge=0,
        description="Per-user rate limit after a successful extract. 0 disables the timer.",
    )


class AutoExtractSettings(BaseModel):
    """Fire-and-forget conversation extraction rollout gate (router.yml)."""

    model_config: ClassVar[ConfigDict] = ConfigDict(extra="forbid")

    enabled: bool = AE_DEFAULT_ENABLED
    graph_completion: AutoExtractGraphCompletionSettings = Field(
        default_factory=AutoExtractGraphCompletionSettings
    )
    user_message: AutoExtractUserMessageSettings = Field(
        default_factory=AutoExtractUserMessageSettings
    )
    min_messages: int = Field(default=AE_DEFAULT_MIN_MESSAGES, ge=1)
    max_facts_per_extraction: int = Field(default=AE_DEFAULT_MAX_FACTS, ge=1, le=50)
    max_cost_usd: float = Field(default=AE_DEFAULT_MAX_COST_USD, gt=0)
    confidence_threshold: float = Field(default=AE_DEFAULT_CONFIDENCE, ge=0.0, le=1.0)
    extraction_model: str = AE_DEFAULT_EXTRACTION_MODEL
    coordination_lease_seconds: int = Field(
        default=AE_DEFAULT_COORDINATION_LEASE_SECONDS,
        ge=30,
        le=3600,
        description="Lease TTL for one in-flight extraction coordination key.",
    )

    @field_validator("extraction_model")
    @classmethod
    def _validate_extraction_model(cls, value: str) -> str:
        if not value.strip():
            return ""
        from contextunity.core.model_reference import validate_model_reference

        return validate_model_reference(value, field_name="memory.auto_extract.extraction_model")

    @model_validator(mode="before")
    @classmethod
    def _reject_legacy_flat_fields(cls, data: object) -> object:
        return _reject_legacy_auto_extract_flat_fields(data)


# ── Graph override layer (all optional) ───────────────────────────


class AutoExtractGraphCompletionConfig(BaseModel, frozen=True):
    """Per-graph overrides for the graph-completion extract path."""

    model_config: ClassVar[ConfigDict] = ConfigDict(extra="forbid")

    enabled: bool | None = None
    hash_dedup: bool | None = None


class AutoExtractUserMessageConfig(BaseModel, frozen=True):
    """Per-graph overrides for the user-turn extract path."""

    model_config: ClassVar[ConfigDict] = ConfigDict(extra="forbid")

    enabled: bool | None = None
    cooldown_seconds: int | None = Field(default=None, ge=0)


class AutoExtractMemoryConfig(BaseModel, frozen=True):
    """Per-graph ``config.memory.auto_extract`` overrides (v1alpha8).

    Only fields set here override :class:`AutoExtractSettings` for that graph.
    """

    model_config: ClassVar[ConfigDict] = ConfigDict(extra="forbid")

    enabled: bool | None = None
    graph_completion: AutoExtractGraphCompletionConfig | None = None
    user_message: AutoExtractUserMessageConfig | None = None
    min_messages: int | None = Field(default=None, ge=1)
    max_facts_per_extraction: int | None = Field(default=None, ge=1, le=50)
    max_cost_usd: float | None = Field(default=None, gt=0)
    confidence_threshold: float | None = Field(default=None, ge=0.0, le=1.0)
    extraction_model: str | None = None

    @field_validator("extraction_model")
    @classmethod
    def _validate_extraction_model(cls, value: str | None) -> str | None:
        if value is None:
            return None
        from contextunity.core.model_reference import validate_model_reference

        return validate_model_reference(
            value, field_name="config.memory.auto_extract.extraction_model"
        )

    @model_validator(mode="before")
    @classmethod
    def _reject_legacy_flat_fields(cls, data: object) -> object:
        return _reject_legacy_auto_extract_flat_fields(data)


__all__ = [
    "AE_DEFAULT_COOLDOWN_SECONDS",
    "AE_DEFAULT_CONFIDENCE",
    "AE_DEFAULT_COORDINATION_LEASE_SECONDS",
    "AE_DEFAULT_ENABLED",
    "AE_DEFAULT_EXTRACTION_MODEL",
    "AE_DEFAULT_GRAPH_COMPLETION_ENABLED",
    "AE_DEFAULT_HASH_DEDUP",
    "AE_DEFAULT_MAX_COST_USD",
    "AE_DEFAULT_MAX_FACTS",
    "AE_DEFAULT_MIN_MESSAGES",
    "AE_DEFAULT_USER_MESSAGE_ENABLED",
    "AutoExtractGraphCompletionConfig",
    "AutoExtractGraphCompletionSettings",
    "AutoExtractMemoryConfig",
    "AutoExtractSettings",
    "AutoExtractUserMessageConfig",
    "AutoExtractUserMessageSettings",
]
