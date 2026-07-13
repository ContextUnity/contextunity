"""Model and LLM configuration — Pydantic schemas for provider selection, fallback chains, and response formats."""

from __future__ import annotations

from typing import ClassVar, Literal

from contextunity.core.model_reference import validate_model_reference
from contextunity.core.types import is_object_dict
from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator

from contextunity.router.core.config.auto_extract import (
    AutoExtractGraphCompletionSettings as AutoExtractGraphCompletionSettings,
)
from contextunity.router.core.config.auto_extract import (
    AutoExtractSettings as AutoExtractSettings,
)
from contextunity.router.core.config.auto_extract import (
    AutoExtractUserMessageSettings as AutoExtractUserMessageSettings,
)

ModelSelectionStrategy = Literal["fallback", "parallel", "cost-priority"]


class ModelSelector(BaseModel):
    """Model selection + fallback for a single RAG component."""

    model_config: ClassVar[ConfigDict] = ConfigDict(extra="ignore")

    model: str
    fallback: list[str] = Field(default_factory=list)
    strategy: ModelSelectionStrategy = "fallback"


class ModelsConfig(BaseModel):
    """Default model and embedding selection with optional fallback chain."""

    # Accept both `default_llm` and canonical `default` from TOML/env.
    model_config: ClassVar[ConfigDict] = ConfigDict(extra="ignore", populate_by_name=True)

    default_llm: str = Field(default="openai/gpt-5-mini", alias="default")
    default_embeddings: str = "hf/sentence-transformers"

    # Fallback LLM chain - used when default_llm fails (e.g., quota exceeded)
    # Set via CU_ROUTER_FALLBACK_LLMS="anthropic/claude-sonnet-4,google/gemini-2.5-flash"
    fallback_llms: list[str] = Field(default_factory=list)
    allow_global_fallback: bool = False

    @field_validator("default_llm", "default_embeddings", mode="after")
    @classmethod
    def validate_default_model(cls, value: str) -> str:
        """Reject logical aliases before the model registry is called."""
        return validate_model_reference(value, field_name="models default")

    @field_validator("fallback_llms", mode="after")
    @classmethod
    def validate_fallback_models(cls, value: list[str]) -> list[str]:
        """Validate every global fallback as an executable model reference."""
        return [validate_model_reference(item, field_name="models fallback") for item in value]


class LLMConfig(BaseModel):
    """Provider-agnostic LLM request controls.

    These settings are shared across all LLM providers.
    Model selection is controlled by `models.default_llm`.
    """

    model_config: ClassVar[ConfigDict] = ConfigDict(extra="ignore")

    temperature: float = 0.2
    max_output_tokens: int = 1024
    timeout_sec: float = 60.0
    max_retries: int = 2
    merge_system_prompt: bool = False


class PrivacyConfig(BaseModel):
    """Router-local privacy controls (PII session, encryption TTL)."""

    model_config: ClassVar[ConfigDict] = ConfigDict(extra="ignore", frozen=True)

    # Ephemeral AES key rotation for in-process PII mapping store (seconds).
    pii_encryption_ttl_seconds: int = Field(default=60, ge=10, le=86400)
    # Local dev only — never enable in production.
    allow_plaintext_pii: bool = Field(default=False)


class SynapseLookupSettings(BaseModel):
    """Rollout gate for BrainSynapse query injection."""

    model_config: ClassVar[ConfigDict] = ConfigDict(extra="ignore")

    enabled: bool = False


class MemoryConfig(BaseModel):
    """Router-side memory rollout gates."""

    model_config: ClassVar[ConfigDict] = ConfigDict(extra="ignore", populate_by_name=True)

    synapse_lookup: SynapseLookupSettings = Field(default_factory=SynapseLookupSettings)
    synapse_post_node_recording_enabled: bool = False
    dlq0_path: str = ".contextunity/router-dlq0.jsonl"
    auto_extract: AutoExtractSettings = Field(default_factory=AutoExtractSettings)

    @model_validator(mode="before")
    @classmethod
    def _migrate_legacy_synapse_lookup(cls, data: object) -> object:
        if not is_object_dict(data):
            return data
        if "synapse_lookup_enabled" in data and "synapse_lookup" not in data:
            data["synapse_lookup"] = {"enabled": data.pop("synapse_lookup_enabled")}
        return data


class ConductorSettings(BaseModel):
    """L0 RouterConductor gates (``router.yml`` ``conductor.*``) — Phase 3 M05.

    Defaults off. Project-level pins remain under manifest ``router.config.policy``.
    ``models_catalog_path`` is operator-only (L0); L1 project manifests cannot override it.
    Token estimate defaults match ``conductor.catalog.DEFAULT_*_TOKENS_ESTIMATE``.
    """

    model_config: ClassVar[ConfigDict] = ConfigDict(extra="ignore")

    cost_aware_enabled: bool = False
    models_catalog_path: str | None = None
    quality_threshold: float = Field(default=0.7, ge=0.0, le=1.0)
    max_cost_usd: float | None = Field(default=None, gt=0)
    default_safe_model: str | None = None
    # Must match conductor.catalog.DEFAULT_*_TOKENS_ESTIMATE (no import: avoid cycle).
    input_tokens_estimate: int = Field(default=500, ge=1)
    output_tokens_estimate: int = Field(default=200, ge=1)

    @field_validator("default_safe_model", mode="after")
    @classmethod
    def validate_safe_model(cls, value: str | None) -> str | None:
        """Reject aliases that cannot map to a catalog/provider model."""
        if value is None:
            return None
        return validate_model_reference(value, field_name="conductor.default_safe_model")


class RouterSection(BaseModel):
    """Router service instance configuration (tenants, feature flags, graph)."""

    model_config: ClassVar[ConfigDict] = ConfigDict(extra="ignore")

    instance_name: str = "default"
    tenants: list[str] = Field(default_factory=list)

    gcs_default_bucket: str = ""
    brain_index_tools: bool = False

    graph: str | None = None
    override_path: str | None = None
