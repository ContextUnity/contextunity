"""Shared AutoExtract config models (router.yml L0 + graph config.memory L2).

Defaults live **once** here. Two public shapes:

- :class:`AutoExtractSettings` — full router.yml values (non-optional defaults).
- :class:`AutoExtractMemoryConfig` — graph override layer (all fields optional).

Legacy flat-field migration is shared so both layers stay in lockstep.
"""

from __future__ import annotations

from typing import ClassVar

from contextunity.core.types import is_object_dict
from pydantic import BaseModel, ConfigDict, Field, model_validator

# ── Single source of default values (no silent drift between L0 / L2) ──

AE_DEFAULT_ENABLED: bool = False
AE_DEFAULT_MIN_MESSAGES: int = 4
AE_DEFAULT_MAX_FACTS: int = 5
AE_DEFAULT_MAX_COST_USD: float = 0.001
AE_DEFAULT_CONFIDENCE: float = 0.65
AE_DEFAULT_EXTRACTION_MODEL: str = "cheap-fast"
AE_DEFAULT_GRAPH_COMPLETION_ENABLED: bool = True
AE_DEFAULT_HASH_DEDUP: bool = True
AE_DEFAULT_USER_MESSAGE_ENABLED: bool = False
AE_DEFAULT_COOLDOWN_SECONDS: int = 0


def migrate_legacy_auto_extract_flat_fields(data: object) -> object:
    """Rewrite legacy flat ``strategy`` / ``hash_dedup`` / ``cooldown_seconds``."""
    if not is_object_dict(data):
        return data
    legacy_strategy = data.pop("strategy", None)
    legacy_hash_dedup = data.pop("hash_dedup", None)
    legacy_cooldown = data.pop("cooldown_seconds", None)
    if legacy_strategy is None and legacy_hash_dedup is None and legacy_cooldown is None:
        return data

    graph_raw = data.get("graph_completion", {})
    user_raw = data.get("user_message", {})
    graph: dict[str, object] = dict(graph_raw) if is_object_dict(graph_raw) else {}
    user: dict[str, object] = dict(user_raw) if is_object_dict(user_raw) else {}

    if legacy_strategy in ("graph_completion", "both"):
        graph.setdefault("enabled", True)
    elif legacy_strategy == "user_message":
        graph.setdefault("enabled", False)
    if legacy_strategy in ("user_message", "both"):
        user.setdefault("enabled", True)

    if legacy_hash_dedup is not None and "hash_dedup" not in graph:
        graph["hash_dedup"] = legacy_hash_dedup
    if legacy_cooldown is not None and "cooldown_seconds" not in user:
        user["cooldown_seconds"] = legacy_cooldown

    data["graph_completion"] = graph
    data["user_message"] = user
    return data


# ── Nested trigger blocks (L0 defaults) ───────────────────────────


class AutoExtractGraphCompletionSettings(BaseModel):
    """Extract scheduling after ``brain_memory_write`` (graph completion)."""

    model_config: ClassVar[ConfigDict] = ConfigDict(extra="ignore")

    enabled: bool = AE_DEFAULT_GRAPH_COMPLETION_ENABLED
    hash_dedup: bool = Field(
        default=AE_DEFAULT_HASH_DEDUP,
        description="Skip when conversation_hash was already extracted successfully (no timer).",
    )


class AutoExtractUserMessageSettings(BaseModel):
    """Extract scheduling after each user turn on an LLM node."""

    model_config: ClassVar[ConfigDict] = ConfigDict(extra="ignore")

    enabled: bool = AE_DEFAULT_USER_MESSAGE_ENABLED
    cooldown_seconds: int = Field(
        default=AE_DEFAULT_COOLDOWN_SECONDS,
        ge=0,
        description="Per-user rate limit after a successful extract. 0 disables the timer.",
    )


class AutoExtractSettings(BaseModel):
    """Fire-and-forget conversation extraction rollout gate (router.yml)."""

    model_config: ClassVar[ConfigDict] = ConfigDict(extra="ignore")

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
    models_catalog_path: str | None = None

    @model_validator(mode="before")
    @classmethod
    def _migrate_legacy_flat_fields(cls, data: object) -> object:
        return migrate_legacy_auto_extract_flat_fields(data)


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

    @model_validator(mode="before")
    @classmethod
    def _migrate_legacy_flat_fields(cls, data: object) -> object:
        return migrate_legacy_auto_extract_flat_fields(data)


__all__ = [
    "AE_DEFAULT_COOLDOWN_SECONDS",
    "AE_DEFAULT_CONFIDENCE",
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
    "migrate_legacy_auto_extract_flat_fields",
]
