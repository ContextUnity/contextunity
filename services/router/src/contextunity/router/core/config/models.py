"""Model and LLM configuration — Pydantic schemas for provider selection, fallback chains, and response formats."""

from __future__ import annotations

from typing import ClassVar, Literal

from contextunity.core.types import is_object_dict
from pydantic import BaseModel, ConfigDict, Field, model_validator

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


class AutoExtractGraphCompletionSettings(BaseModel):
    """Extract scheduling after ``brain_memory_write`` (graph completion)."""

    model_config: ClassVar[ConfigDict] = ConfigDict(extra="ignore")

    enabled: bool = True
    hash_dedup: bool = Field(
        default=True,
        description="Skip when conversation_hash was already extracted successfully (no timer).",
    )


class AutoExtractUserMessageSettings(BaseModel):
    """Extract scheduling after each user turn on an LLM node."""

    model_config: ClassVar[ConfigDict] = ConfigDict(extra="ignore")

    enabled: bool = False
    cooldown_seconds: int = Field(
        default=0,
        ge=0,
        description="Per-user rate limit after a successful extract. 0 disables the timer.",
    )


class AutoExtractSettings(BaseModel):
    """Fire-and-forget conversation extraction rollout gate (Phase 3 M02)."""

    model_config: ClassVar[ConfigDict] = ConfigDict(extra="ignore")

    enabled: bool = False
    graph_completion: AutoExtractGraphCompletionSettings = Field(
        default_factory=AutoExtractGraphCompletionSettings
    )
    user_message: AutoExtractUserMessageSettings = Field(
        default_factory=AutoExtractUserMessageSettings
    )
    min_messages: int = Field(default=4, ge=1)
    max_facts_per_extraction: int = Field(default=5, ge=1, le=50)
    max_cost_usd: float = Field(default=0.001, gt=0)
    confidence_threshold: float = Field(default=0.65, ge=0.0, le=1.0)
    extraction_model: str = "cheap-fast"
    models_catalog_path: str | None = None

    @model_validator(mode="before")
    @classmethod
    def _migrate_legacy_flat_fields(cls, data: object) -> object:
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


class RouterSection(BaseModel):
    """Router service instance configuration (tenants, feature flags, graph)."""

    model_config: ClassVar[ConfigDict] = ConfigDict(extra="ignore")

    instance_name: str = "default"
    tenants: list[str] = Field(default_factory=list)

    gcs_default_bucket: str = ""
    brain_index_tools: bool = False

    graph: str | None = None
    override_path: str | None = None
