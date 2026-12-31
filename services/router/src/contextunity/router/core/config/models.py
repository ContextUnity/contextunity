"""Model and LLM configuration — Pydantic schemas for provider selection, fallback chains, and response formats."""

from __future__ import annotations

from pathlib import Path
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
from contextunity.router.core.config.engram_consolidation import EngramConsolidationSettings
from contextunity.router.core.config.fault_spool import FaultSpoolConfig

ModelSelectionStrategy = Literal["fallback", "parallel", "cost-priority"]


class ModelSelector(BaseModel):
    """Model selection + fallback for a single RAG component."""

    model_config: ClassVar[ConfigDict] = ConfigDict(extra="ignore")

    model: str
    fallback: list[str] = Field(default_factory=list)
    strategy: ModelSelectionStrategy = "fallback"


CliSubscriptionProvider = Literal["claude", "codex", "gemini"]


class CliSubscriptionsSettings(BaseModel):
    """C0 operator-local CLI subscription transport (``router.yml`` only, default off)."""

    model_config: ClassVar[ConfigDict] = ConfigDict(extra="forbid", frozen=True)

    enabled: bool = False
    providers: frozenset[CliSubscriptionProvider] = frozenset({"claude", "codex", "gemini"})
    timeout_sec: float = Field(default=300.0, gt=0, le=3600)


class ModelsConfig(BaseModel):
    """Default model and embedding selection with optional fallback chain."""

    # Accept both `default_llm` and canonical `default` from TOML/env.
    model_config: ClassVar[ConfigDict] = ConfigDict(extra="ignore", populate_by_name=True)

    default_llm: str = Field(default="openai/gpt-5.6-luna", alias="default")
    default_embeddings: str = "hf/sentence-transformers"

    # Fallback LLM chain - used when default_llm fails (e.g., quota exceeded)
    # Set via CU_ROUTER_FALLBACK_LLMS="anthropic/claude-sonnet-4,google/gemini-2.5-flash"
    fallback_llms: list[str] = Field(default_factory=list)
    allow_global_fallback: bool = False
    cli_subscriptions: CliSubscriptionsSettings = Field(default_factory=CliSubscriptionsSettings)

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


class GraphFirstRetrievalSettings(BaseModel):
    """C0 hard bounds for the default-off graph-first retrieval cascade."""

    model_config: ClassVar[ConfigDict] = ConfigDict(extra="forbid", frozen=True)

    enabled: bool = False
    max_cells: int = Field(default=50, ge=1, le=100)
    max_engrams: int = Field(default=5, ge=1, le=50)
    max_graph_hops: int = Field(default=3, ge=1, le=5)
    vector_fallback_limit: int = Field(default=20, ge=0, le=100)
    rrf_enabled: bool = False
    rrf_k: int = Field(default=60, ge=1, le=1_000)


class BrainReadBulkheadSettings(BaseModel):
    model_config: ClassVar[ConfigDict] = ConfigDict(extra="forbid", frozen=True)

    enabled: bool = False
    global_limit: int = Field(default=32, ge=1, le=4096)
    per_tenant_limit: int = Field(default=8, ge=1, le=1024)
    deadline_ms: int = Field(default=2_000, ge=1, le=120_000)
    max_queue: int = Field(default=64, ge=0, le=10_000)
    per_tenant_queue_limit: int = Field(default=16, ge=0, le=1_000)

    @model_validator(mode="after")
    def _queue_bounds(self) -> BrainReadBulkheadSettings:
        if self.per_tenant_queue_limit > self.max_queue:
            raise ValueError("Brain-read per-tenant queue cannot exceed global queue")
        return self


class BrainReadCoalescingSettings(BaseModel):
    model_config: ClassVar[ConfigDict] = ConfigDict(extra="forbid", frozen=True)

    enabled: bool = False
    max_inflight: int = Field(default=256, ge=1, le=100_000)
    per_tenant_max_inflight: int = Field(default=64, ge=1, le=10_000)

    @model_validator(mode="before")
    @classmethod
    def _resolve_omitted_tenant_bound(cls, data: object) -> object:
        if not is_object_dict(data) or "per_tenant_max_inflight" in data:
            return data
        global_limit = data.get("max_inflight")
        if isinstance(global_limit, int) and not isinstance(global_limit, bool):
            data["per_tenant_max_inflight"] = min(64, global_limit)
        return data

    @model_validator(mode="after")
    def _tenant_bound(self) -> BrainReadCoalescingSettings:
        if self.per_tenant_max_inflight > self.max_inflight:
            raise ValueError("Brain-read per-tenant inflight limit cannot exceed global limit")
        return self


class BrainReadDegradationSettings(BaseModel):
    model_config: ClassVar[ConfigDict] = ConfigDict(extra="forbid", frozen=True)

    enabled: bool = False
    pressure_threshold: float = Field(default=0.75, gt=0.0, le=1.0)
    high_pressure_threshold: float = Field(default=0.90, gt=0.0, le=1.0)
    max_steps: int = Field(default=2, ge=0, le=3)

    @model_validator(mode="after")
    def _threshold_order(self) -> BrainReadDegradationSettings:
        if self.high_pressure_threshold < self.pressure_threshold:
            raise ValueError("Brain-read high pressure threshold must be >= threshold")
        return self


class BrainReadsSettings(BaseModel):
    model_config: ClassVar[ConfigDict] = ConfigDict(extra="forbid", frozen=True)

    bulkhead: BrainReadBulkheadSettings = Field(default_factory=BrainReadBulkheadSettings)
    coalescing: BrainReadCoalescingSettings = Field(default_factory=BrainReadCoalescingSettings)
    degradation: BrainReadDegradationSettings = Field(default_factory=BrainReadDegradationSettings)


class UdbProducerSettings(BaseModel):
    """Operator-only Router UDB delivery, retry and local spool controls."""

    model_config: ClassVar[ConfigDict] = ConfigDict(extra="forbid")

    enabled: bool = False
    comparable_retry_enabled: bool = False
    fault_spool_enabled: bool = False
    fault_spool: FaultSpoolConfig = Field(
        default_factory=lambda: FaultSpoolConfig(root=Path(".contextunity/fault-spool"))
    )
    fault_spool_legacy_import_path: Path | None = None

    @field_validator("fault_spool_legacy_import_path")
    @classmethod
    def _validate_legacy_import_path(cls, value: Path | None) -> Path | None:
        """Allow C0 absolute files or only the project-local DLQ namespace."""
        if value is None:
            return None
        raw = str(value)
        if "\x00" in raw:
            raise ValueError("fault spool legacy import path must not contain NUL")
        parts = tuple(part for part in raw.replace("\\", "/").split("/") if part not in {"", "."})
        if ".." in parts:
            raise ValueError("fault spool legacy import path must not contain parent traversal")
        if value.is_absolute():
            return value
        if parts[:1] != (".contextunity",):
            raise ValueError(
                "relative fault spool legacy import path must stay under .contextunity"
            )
        return value

    @model_validator(mode="after")
    def _require_durable_fallback_for_udb(self) -> "UdbProducerSettings":
        """Never reopen the unrestricted mutable JSONL fallback when UDB is live."""
        if self.enabled and not self.fault_spool_enabled:
            raise ValueError("enabled Router UDB requires the local FaultSpool")
        if self.comparable_retry_enabled and not self.enabled:
            raise ValueError("comparable UDB retry requires Router UDB")
        if self.fault_spool_legacy_import_path is not None and not (
            self.enabled and self.fault_spool_enabled
        ):
            raise ValueError("legacy FaultSpool import requires enabled Router UDB and FaultSpool")
        return self


class MemoryConfig(BaseModel):
    """Router-side memory rollout gates."""

    model_config: ClassVar[ConfigDict] = ConfigDict(extra="ignore", populate_by_name=True)

    synapse_lookup: SynapseLookupSettings = Field(default_factory=SynapseLookupSettings)
    graph_first_retrieval: GraphFirstRetrievalSettings = Field(
        default_factory=GraphFirstRetrievalSettings
    )
    synapse_post_node_recording_enabled: bool = False
    dlq0_path: str = ".contextunity/router-dlq0.jsonl"
    udb: UdbProducerSettings = Field(default_factory=UdbProducerSettings)
    auto_extract: AutoExtractSettings = Field(default_factory=AutoExtractSettings)
    brain_reads: BrainReadsSettings = Field(default_factory=BrainReadsSettings)
    engram_consolidation: EngramConsolidationSettings = Field(
        default_factory=EngramConsolidationSettings
    )

    @model_validator(mode="before")
    @classmethod
    def _migrate_legacy_synapse_lookup(cls, data: object) -> object:
        if not is_object_dict(data):
            return data
        if "synapse_lookup_enabled" in data and "synapse_lookup" not in data:
            data["synapse_lookup"] = {"enabled": data.pop("synapse_lookup_enabled")}
        return data

    @model_validator(mode="after")
    def _brain_read_control_requires_udb(self) -> MemoryConfig:
        controls = self.brain_reads
        if (
            controls.bulkhead.enabled or controls.coalescing.enabled or controls.degradation.enabled
        ) and not self.udb.enabled:
            raise ValueError("enabled Brain-read controls require Router UDB + FaultSpool")
        return self


class ConductorSettings(BaseModel):
    """C0 RouterConductor gates (``router.yml`` ``conductor.*``) — Phase 3 M05.

    Defaults off. Project-level pins remain under manifest ``router.config.policy``.
    ``models_catalog_path`` is operator-only (C0); C1 project manifests cannot override it.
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
