"""Main configuration class that combines all config modules."""

from pathlib import Path
from typing import ClassVar, Literal

from contextunity.core.cell_edges import (
    CELL_EDGE_MAX_ENTRYPOINTS,
    CELL_EDGE_MAX_TRAVERSAL_RESULTS,
    CellRelation,
)
from contextunity.core.cell_source import (
    CELL_SOURCE_MAX_RECORD_BYTES,
    CELL_SOURCE_MAX_RECORDS,
    CELL_SOURCE_MAX_REVISION_BYTES,
)
from contextunity.core.config import ServiceConfig, ServiceConfigRegistry
from contextunity.core.config.env import read_credential
from contextunity.core.config.loader import load_config_file, read_service_file
from contextunity.core.exceptions import ConfigurationError
from contextunity.core.sdk.execution_trace_artifacts import ProtectedModelIOSettings
from contextunity.core.types import ConfigMapping, is_json_dict
from pydantic import BaseModel, ConfigDict, Field, TypeAdapter, model_validator

from .engram_view import validate_engram_view_gate_sources
from .models import ModelsConfig
from .providers import (
    EmbeddingProviderConfig,
    PostgresConfig,
)


class SynapsesConfig(BaseModel):
    """BrainSynapse rollout flags.

    Both default ``False`` until their respective test chains pass; rollback
    is flag-off — existing ``synapses`` rows stay readable either way.
    """

    model_config: ClassVar[ConfigDict] = ConfigDict(extra="forbid")

    enabled: bool = False
    decay_enabled: bool = False
    outcome_resolver_enabled: bool = False
    outcome_policy_version: str = Field(
        default="contextunity.outcome-resolution/v1",
        pattern=r"contextunity\.outcome-resolution/v[1-9][0-9]*",
    )


class UdbConfig(BaseModel):
    """Operator-owned UniversalDebugBus rollout and bounded query settings."""

    model_config: ClassVar[ConfigDict] = ConfigDict(extra="forbid")

    enabled: bool = False
    max_query_limit: int = Field(default=100, ge=1, le=100)


class EmbeddingEnrichmentConfig(BaseModel):
    """Bounded, operator-controlled asynchronous embedding settings."""

    model_config: ClassVar[ConfigDict] = ConfigDict(extra="forbid")

    enabled: bool = False
    max_input_chars: int = Field(default=12000, ge=1, le=1_000_000)
    max_pending_per_tenant: int = Field(default=10_000, ge=1, le=1_000_000)
    lease_seconds: int = Field(default=300, ge=5, le=86_400)


class BrainReadBulkheadConfig(BaseModel):
    """Independent service-side bounds for canonical memory retrieval RPCs."""

    model_config: ClassVar[ConfigDict] = ConfigDict(extra="forbid", frozen=True)

    enabled: bool = True
    global_limit: int = Field(default=64, ge=1, le=10_000)
    per_tenant_limit: int = Field(default=16, ge=1, le=4096)
    deadline_ms: int = Field(default=5_000, ge=1, le=120_000)
    max_queue: int = Field(default=128, ge=0, le=20_000)
    per_tenant_queue_limit: int = Field(default=32, ge=0, le=2_000)

    @model_validator(mode="after")
    def _queue_bounds(self) -> "BrainReadBulkheadConfig":
        if self.per_tenant_queue_limit > self.max_queue:
            raise ValueError("Brain read per-tenant queue cannot exceed global queue")
        return self


class SearchCellsConfig(BaseModel):
    """Brain-owned gate and descendant-depth cap for canonical SearchCells."""

    model_config: ClassVar[ConfigDict] = ConfigDict(extra="forbid", frozen=True)

    enabled: bool = True
    max_descendant_depth: int = Field(default=8, ge=1, le=64)


class SourceLifecycleConfig(BaseModel):
    """C0 bounds and purge gate for the canonical source aggregate.

    The Core wire bounds remain absolute parser limits. Operators may narrow
    and later re-raise these values up to that deployment safety ceiling;
    callers, projects, and graph requests never receive a widening override.
    """

    model_config: ClassVar[ConfigDict] = ConfigDict(extra="forbid", frozen=True)

    max_records: int = Field(default=CELL_SOURCE_MAX_RECORDS, ge=1, le=CELL_SOURCE_MAX_RECORDS)
    max_record_bytes: int = Field(
        default=CELL_SOURCE_MAX_RECORD_BYTES,
        ge=1,
        le=CELL_SOURCE_MAX_RECORD_BYTES,
    )
    max_revision_bytes: int = Field(
        default=CELL_SOURCE_MAX_REVISION_BYTES,
        ge=1,
        le=CELL_SOURCE_MAX_REVISION_BYTES,
    )
    purge_enabled: bool = False
    max_dependency_rows: int = Field(default=50_000, ge=1, le=50_000)


class CellEdgesConfig(BaseModel):
    """Operator-owned gate and bounded policy for revisioned CellEdges."""

    model_config: ClassVar[ConfigDict] = ConfigDict(extra="forbid", frozen=True)

    enabled: bool = False
    allowed_relations: tuple[CellRelation, ...] = tuple(CellRelation)
    max_batch_size: int = Field(default=100, ge=1, le=1_000)
    max_hops: int = Field(default=5, ge=1, le=5)
    max_entrypoints: int = Field(
        default=CELL_EDGE_MAX_ENTRYPOINTS,
        ge=1,
        le=CELL_EDGE_MAX_ENTRYPOINTS,
    )
    max_results: int = Field(
        default=CELL_EDGE_MAX_TRAVERSAL_RESULTS,
        ge=1,
        le=CELL_EDGE_MAX_TRAVERSAL_RESULTS,
    )
    max_evidence_refs: int = Field(default=64, ge=1, le=64)

    @model_validator(mode="after")
    def validate_relation_allowlist(self) -> "CellEdgesConfig":
        if len(set(self.allowed_relations)) != len(self.allowed_relations):
            raise ValueError("cell_edges.allowed_relations must not contain duplicates")
        return self


class EngramsConfig(BaseModel):
    """Operator gate and versioned policy for curated Markdown Engrams."""

    model_config: ClassVar[ConfigDict] = ConfigDict(extra="forbid", frozen=True)

    enabled: bool = False
    policy_version: Literal["contextunity.engram-curation/v1"] = "contextunity.engram-curation/v1"


class EngramViewConfig(BaseModel):
    """C0 policy for disposable, validated Engram View projections."""

    model_config: ClassVar[ConfigDict] = ConfigDict(extra="forbid", frozen=True)

    enabled: bool = False
    structured_codec_enabled: bool = False
    codec: Literal["toon"] | None = None
    max_index_bytes: int = Field(default=65_536, ge=1, le=65_536)
    max_sections: int = Field(default=16, ge=1, le=16)
    minimum_savings_percent: int = Field(default=18, ge=1, le=90)
    max_fidelity_delta: int = Field(default=0, ge=0, le=0)

    @model_validator(mode="after")
    def require_codec_authority(self) -> "EngramViewConfig":
        if self.structured_codec_enabled and self.codec != "toon":
            raise ValueError("engram_view.codec must be toon when the structured codec is enabled")
        if not self.structured_codec_enabled and self.codec is not None:
            raise ValueError("engram_view.codec requires the structured codec gate")
        return self


class ConsolidationConfig(BaseModel):
    """C0 admission gate for Brain-owned resumable consolidation runs."""

    model_config: ClassVar[ConfigDict] = ConfigDict(extra="forbid", frozen=True)

    enabled: bool = False


_ENGRAMS_ENV_KEY = "BRAIN_ENGRAMS_ENABLED"
_ENGRAMS_CREDENTIAL_NAME = _ENGRAMS_ENV_KEY.lower()
_BOOL_ADAPTER = TypeAdapter(bool)


def _read_brain_config_data(config_path: str | None) -> ConfigMapping:
    """Read the Brain config through the factory's existing file resolution."""
    if config_path:
        return load_config_file(Path(config_path))
    return read_service_file("brain")


def _read_yaml_engram_gate(config_path: str | None) -> bool | None:
    """Return the explicit YAML Engram gate, preserving absent as unset."""
    file_data = _read_brain_config_data(config_path)
    if "engrams" not in file_data:
        return None

    engrams = file_data["engrams"]
    if not is_json_dict(engrams):
        raise ConfigurationError(
            "brain engrams configuration must be a mapping",
            code="CONFIGURATION_ERROR",
        )
    if "enabled" not in engrams:
        return None
    return _BOOL_ADAPTER.validate_python(engrams["enabled"])


def _read_env_engram_gate() -> bool | None:
    """Return the factory-resolved credential or environment Engram gate."""
    value = read_credential(_ENGRAMS_CREDENTIAL_NAME)
    return _BOOL_ADAPTER.validate_python(value) if value else None


def _validate_engram_gate_sources(config_path: str | None) -> None:
    """Reject contradictory C0 Engram sources before generic config merging."""
    yaml_enabled = _read_yaml_engram_gate(config_path)
    env_enabled = _read_env_engram_gate()
    if yaml_enabled is not None and env_enabled is not None and yaml_enabled != env_enabled:
        raise ConfigurationError(
            "brain engrams.enabled conflicts with BRAIN_ENGRAMS_ENABLED",
            code="CONFIGURATION_ERROR",
        )


class GraphEnrichmentConfig(BaseModel):
    """C0 operator policy for private revision-bound graph enrichment only."""

    model_config: ClassVar[ConfigDict] = ConfigDict(extra="forbid", frozen=True)

    enabled: bool = False
    extractor_id: Literal["document_graph/v1"] = "document_graph/v1"
    max_nodes: int = Field(default=256, ge=1, le=256)
    max_edges: int = Field(default=1_024, ge=1, le=1_024)
    max_batch_bytes: int = Field(default=1_048_576, ge=1, le=1_048_576)
    lease_ttl_seconds: int = Field(default=300, ge=1, le=300)
    max_concurrency: int = Field(default=4, ge=1, le=4)
    retry_limit: int = Field(default=3, ge=0, le=3)


class BrainConfig(ServiceConfig):
    """Main configuration class for contextunity.brain."""

    model_config: ClassVar[ConfigDict] = ConfigDict(use_enum_values=True, extra="forbid")

    # Core settings
    debug: bool = False

    # Server / service settings
    port: int = 50051
    instance_name: str = "shared"
    schema_name: str = "brain"
    tenants: list[str] = Field(default_factory=list)
    project_path: str = ""
    sqlite_path: str = "~/.contextunity/brain_local.sqlite3"

    # Sub-configurations
    models: ModelsConfig = Field(default_factory=ModelsConfig)

    # Provider configurations
    postgres: PostgresConfig = Field(default_factory=PostgresConfig)
    embeddings: EmbeddingProviderConfig = Field(default_factory=EmbeddingProviderConfig)

    # Phase 2 BrainSynapse rollout flags
    synapses: SynapsesConfig = Field(default_factory=SynapsesConfig)
    udb: UdbConfig = Field(default_factory=UdbConfig)
    embedding_enrichment: EmbeddingEnrichmentConfig = Field(
        default_factory=EmbeddingEnrichmentConfig
    )
    trace_artifacts: ProtectedModelIOSettings = Field(default_factory=ProtectedModelIOSettings)
    read_bulkhead: BrainReadBulkheadConfig = Field(default_factory=BrainReadBulkheadConfig)
    search_cells: SearchCellsConfig = Field(default_factory=SearchCellsConfig)
    source_lifecycle: SourceLifecycleConfig = Field(default_factory=SourceLifecycleConfig)
    cell_edges: CellEdgesConfig = Field(default_factory=CellEdgesConfig)
    engrams: EngramsConfig = Field(default_factory=EngramsConfig)
    engram_view: EngramViewConfig = Field(default_factory=EngramViewConfig)
    consolidation: ConsolidationConfig = Field(default_factory=ConsolidationConfig)
    graph_enrichment: GraphEnrichmentConfig = Field(default_factory=GraphEnrichmentConfig)

    @model_validator(mode="after")
    def validate_embedding_dimension(self) -> "BrainConfig":
        """Keep the configured provider vector space compatible with storage."""
        if self.postgres.vector_dim != self.embeddings.dimension:
            raise ValueError(
                "postgres.vector_dim must equal embeddings.dimension "
                f"({self.postgres.vector_dim} != {self.embeddings.dimension})"
            )
        if self.embeddings.provider == "deterministic" and not self.debug:
            raise ValueError("deterministic embeddings are permitted only when brain.debug=true")
        return self


# ---- Global config management ----


def load_config(config_path: str | None = None) -> BrainConfig:
    """Load brain config through the unified config loader."""
    from contextunity.core.config import load_service_config

    env_mappings = {
        "POSTGRES_DSN": "postgres.dsn",
        "POSTGRES_POOL_MIN_SIZE": "postgres.pool_min_size",
        "POSTGRES_POOL_MAX_SIZE": "postgres.pool_max_size",
        "POSTGRES_RLS_ENABLED": "postgres.rls_enabled",
        "PGVECTOR_DIM": "postgres.vector_dim",
        # Brain-owned embedding provider. HTTP endpoints are complete
        # embeddings endpoints; provider-specific URL guessing is forbidden.
        "CU_BRAIN_EMBEDDING_PROVIDER": "embeddings.provider",
        "CU_BRAIN_EMBEDDING_PROFILE": "embeddings.space_id",
        "CU_BRAIN_EMBEDDING_MODEL": "embeddings.model",
        "CU_BRAIN_EMBEDDING_DIMENSION": "embeddings.dimension",
        "CU_BRAIN_EMBEDDING_ENDPOINT": "embeddings.endpoint",
        "CU_BRAIN_EMBEDDING_API_KEY": "embeddings.api_key",
        "CU_BRAIN_EMBEDDING_DEVICE": "embeddings.device",
        "CU_BRAIN_EMBEDDING_MODEL_CACHE_DIR": "embeddings.model_cache_dir",
        "CU_BRAIN_ONNX_INTRA_OP_THREADS": "embeddings.onnx_intra_op_threads",
        "CU_BRAIN_ONNX_CPU_MEM_ARENA": "embeddings.onnx_cpu_mem_arena",
        "CU_BRAIN_ONNX_MEM_PATTERN": "embeddings.onnx_mem_pattern",
        "CU_BRAIN_DEBUG": "debug",
        "BRAIN_INSTANCE_NAME": "instance_name",
        "BRAIN_SCHEMA": "schema_name",
        "CU_BRAIN_PROJECT_PATH": "project_path",
        "CU_BRAIN_GRAPH_ENRICHMENT_ENABLED": "graph_enrichment.enabled",
        "CU_BRAIN_GRAPH_ENRICHMENT_MAX_NODES": "graph_enrichment.max_nodes",
        "CU_BRAIN_GRAPH_ENRICHMENT_MAX_EDGES": "graph_enrichment.max_edges",
        "CU_BRAIN_GRAPH_ENRICHMENT_MAX_BATCH_BYTES": "graph_enrichment.max_batch_bytes",
        "CU_BRAIN_GRAPH_ENRICHMENT_LEASE_TTL_SECONDS": "graph_enrichment.lease_ttl_seconds",
        "CU_BRAIN_GRAPH_ENRICHMENT_MAX_CONCURRENCY": "graph_enrichment.max_concurrency",
        "CU_BRAIN_GRAPH_ENRICHMENT_RETRY_LIMIT": "graph_enrichment.retry_limit",
        "CU_BRAIN_SQLITE_PATH": "sqlite_path",
        "CU_BRAIN_SYNAPSES_ENABLED": "synapses.enabled",
        "CU_BRAIN_SYNAPSES_DECAY_ENABLED": "synapses.decay_enabled",
        "CU_BRAIN_OUTCOME_RESOLVER_ENABLED": "synapses.outcome_resolver_enabled",
        "CU_BRAIN_OUTCOME_POLICY_VERSION": "synapses.outcome_policy_version",
        "CU_BRAIN_UDB_ENABLED": "udb.enabled",
        "CU_BRAIN_UDB_MAX_QUERY_LIMIT": "udb.max_query_limit",
        "CU_BRAIN_EMBEDDING_ENRICHMENT_ENABLED": "embedding_enrichment.enabled",
        "CU_BRAIN_EMBEDDING_MAX_INPUT_CHARS": "embedding_enrichment.max_input_chars",
        "CU_BRAIN_EMBEDDING_MAX_PENDING": "embedding_enrichment.max_pending_per_tenant",
        "CU_BRAIN_EMBEDDING_LEASE_SECONDS": "embedding_enrichment.lease_seconds",
        "CU_BRAIN_READ_BULKHEAD_ENABLED": "read_bulkhead.enabled",
        "CU_BRAIN_READ_BULKHEAD_GLOBAL_LIMIT": "read_bulkhead.global_limit",
        "CU_BRAIN_READ_BULKHEAD_PER_TENANT_LIMIT": "read_bulkhead.per_tenant_limit",
        "CU_BRAIN_READ_BULKHEAD_DEADLINE_MS": "read_bulkhead.deadline_ms",
        "CU_BRAIN_READ_BULKHEAD_MAX_QUEUE": "read_bulkhead.max_queue",
        "CU_BRAIN_READ_BULKHEAD_PER_TENANT_QUEUE_LIMIT": ("read_bulkhead.per_tenant_queue_limit"),
        "CU_BRAIN_SEARCH_CELLS_ENABLED": "search_cells.enabled",
        "CU_BRAIN_SEARCH_CELLS_MAX_DESCENDANT_DEPTH": "search_cells.max_descendant_depth",
        "CU_BRAIN_SOURCE_LIFECYCLE_MAX_RECORDS": "source_lifecycle.max_records",
        "CU_BRAIN_SOURCE_LIFECYCLE_MAX_RECORD_BYTES": "source_lifecycle.max_record_bytes",
        "CU_BRAIN_SOURCE_LIFECYCLE_MAX_REVISION_BYTES": "source_lifecycle.max_revision_bytes",
        "CU_BRAIN_SOURCE_PURGE_ENABLED": "source_lifecycle.purge_enabled",
        "CU_BRAIN_SOURCE_PURGE_MAX_DEPENDENCY_ROWS": "source_lifecycle.max_dependency_rows",
        "BRAIN_CELL_EDGES_ENABLED": "cell_edges.enabled",
        "BRAIN_ENGRAMS_ENABLED": "engrams.enabled",
        "BRAIN_ENGRAM_VIEW_ENABLED": "engram_view.enabled",
        "BRAIN_ENGRAM_VIEW_STRUCTURED_CODEC_ENABLED": "engram_view.structured_codec_enabled",
        "BRAIN_ENGRAM_VIEW_CODEC": "engram_view.codec",
        "BRAIN_ENGRAM_VIEW_MAX_INDEX_BYTES": "engram_view.max_index_bytes",
        "BRAIN_ENGRAM_VIEW_MAX_SECTIONS": "engram_view.max_sections",
        "BRAIN_ENGRAM_VIEW_MINIMUM_SAVINGS_PERCENT": "engram_view.minimum_savings_percent",
        "BRAIN_ENGRAM_VIEW_MAX_FIDELITY_DELTA": "engram_view.max_fidelity_delta",
        "CU_BRAIN_CONSOLIDATION_ENABLED": "consolidation.enabled",
        "CU_BRAIN_CELL_EDGES_MAX_ENTRYPOINTS": "cell_edges.max_entrypoints",
    }

    config = load_service_config(
        BrainConfig, "brain", env_mappings=env_mappings, config_path=config_path
    )
    _validate_engram_gate_sources(config_path)
    validate_engram_view_gate_sources(config_path)
    raw_view = _read_brain_config_data(config_path).get("engram_view", {})
    if is_json_dict(raw_view):
        for field in (
            "max_index_bytes",
            "max_sections",
            "minimum_savings_percent",
            "max_fidelity_delta",
        ):
            if read_credential(f"brain_engram_view_{field}") and field in raw_view:
                yaml_value = getattr(
                    EngramViewConfig.model_validate({field: raw_view[field]}), field
                )
                if getattr(config.engram_view, field) != yaml_value:
                    raise ConfigurationError(
                        f"brain engram_view.{field} conflicts with BRAIN_ENGRAM_VIEW_{field.upper()}",
                        code="CONFIGURATION_ERROR",
                    )
    return config


_registry = ServiceConfigRegistry(load_config)

get_core_config = _registry.get


def _reset_config_runtime() -> None:
    from contextunity.brain.service.read_bulkhead import reset_brain_read_bulkhead

    reset_brain_read_bulkhead()


def set_core_config(config: BrainConfig) -> None:
    _registry.set(config)
    _reset_config_runtime()


def reset_core_config() -> None:
    _registry.reset()
    _reset_config_runtime()
