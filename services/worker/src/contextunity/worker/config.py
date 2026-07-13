"""
Configuration for contextunity.worker.

Single entry: config loaded via load_service_config (env + YAML).
All service code must use get_config(); do not use os.getenv for worker settings.
"""

from typing import ClassVar, Literal

from contextunity.core import get_contextunit_logger
from contextunity.core.config import (
    ServiceConfig,
    ServiceConfigRegistry,
    load_service_config,
)
from contextunity.worker.core.tenant_gate import (
    is_reserved_worker_tenant,
    ordered_worker_tenants,
)
from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator


class EmbeddingEnrichmentConfig(BaseModel):
    """Bounded Worker sweep and terminal-failure settings."""

    model_config: ClassVar[ConfigDict] = ConfigDict(extra="forbid")

    enabled: bool = False
    batch_size: int = Field(default=10, ge=1, le=1000)
    max_attempts: int = Field(default=3, ge=1, le=10)
    initial_backoff_seconds: float = Field(default=1.0, gt=0, le=300)
    schedule_cron: str = Field(default="*/5 * * * *", min_length=1, max_length=128)
    dlq_path: str = Field(default=".contextunity/dlq/embedding_enrichment.jsonl", min_length=1)

    @field_validator("dlq_path")
    @classmethod
    def _validate_dlq_path(cls, value: str) -> str:
        """Keep the local DLQ below the operator-owned relative root."""
        path = value.replace("\\", "/")
        if path.startswith("/") or "\x00" in path:
            raise ValueError("embedding enrichment dlq_path must be relative")
        parts = tuple(part for part in path.split("/") if part)
        if ".." in parts or parts[:2] != (".contextunity", "dlq"):
            raise ValueError("embedding enrichment dlq_path must stay under .contextunity/dlq")
        return value


class WorkerConfig(ServiceConfig):
    """Configuration for contextunity.worker.

    Inherits from ServiceConfig (→ SharedConfig):
    - temporal_host (from SharedConfig, env: TEMPORAL_HOST)
    - brain_url (from SharedConfig, env: CU_BRAIN_GRPC_URL)

    Worker-specific fields defined here.
    """

    model_config: ClassVar[ConfigDict] = ConfigDict(use_enum_values=True, extra="forbid")

    # Temporal
    temporal_namespace: str = Field(
        default="default",
        description="Temporal namespace",
    )

    # Worker service
    port: int = 50052
    worker_instance_name: str = Field(
        default="default",
    )
    worker_tenants: str = Field(
        default="",
    )
    worker_modules: str = Field(
        default="",
    )
    worker_engine: str = Field(
        default="temporal",
        description="Execution engine: 'temporal' (default) or 'huey' (local)",
    )
    memory_synthesis_enabled: bool = Field(
        default=False,
        description="Enable MemorySynthesisWorkflow runtime path.",
    )
    memory_synthesis_trigger_mode: Literal["scheduled", "threshold", "admin"] = Field(
        default="admin",
        description="Allowed trigger mode for MemorySynthesisWorkflow.",
    )
    memory_synthesis_older_than_days: int = Field(
        default=30,
        ge=1,
        le=3650,
        description="Minimum episode age for synthesis batches.",
    )
    memory_synthesis_batch_size: int = Field(
        default=100,
        ge=1,
        le=1000,
        description="Maximum episodes per synthesis batch.",
    )
    memory_synthesis_schedule_cron: str = Field(
        default="0 * * * *",
        min_length=1,
        max_length=128,
        description="Temporal polling schedule for scheduled/threshold synthesis modes.",
    )
    memory_synthesis_threshold_episodes: int = Field(
        default=1000,
        ge=1,
        le=1_000_000,
        description="Minimum tenant episode backlog required in threshold mode.",
    )
    memory_synthesis_dlq_path: str = Field(
        default=".contextunity/dlq/memory_synthesis.jsonl",
        description="Local DLQ-0 path for synthesis failure envelopes.",
    )
    memory_synthesis_enqueue_concurrency: int = Field(
        default=4,
        ge=1,
        le=64,
        description="Maximum concurrent durable embedding enqueue calls per synthesis run.",
    )
    embedding_enrichment: EmbeddingEnrichmentConfig = Field(default_factory=EmbeddingEnrichmentConfig)

    @property
    def brain_endpoint(self) -> str:
        """Alias for brain_url — backward compat for worker service code."""
        return self.brain_url

    @property
    def tenant_ids(self) -> tuple[str, ...]:
        """Return normalized configured Worker tenant scopes."""
        return tuple(ordered_worker_tenants(self.worker_tenants))

    @model_validator(mode="after")
    def validate_memory_runtime_gates(self) -> "WorkerConfig":
        """Fail before scheduling when memory jobs cannot satisfy their contracts."""
        tenants = self.tenant_ids
        if self.embedding_enrichment.enabled:
            if not tenants:
                raise ValueError("WORKER_TENANTS is required when embedding enrichment is enabled")
            if any(is_reserved_worker_tenant(tenant, allow_documentation=True) for tenant in tenants):
                raise ValueError("reserved tenants are not allowed in WORKER_TENANTS")
        if self.memory_synthesis_enabled:
            if not self.embedding_enrichment.enabled:
                raise ValueError("Memory Synthesis requires embedding_enrichment.enabled=true")
            if not tenants:
                raise ValueError("WORKER_TENANTS is required when Memory Synthesis is enabled")
            if not any(not tenant.startswith("_") for tenant in tenants):
                raise ValueError("Memory Synthesis requires at least one project tenant")
        return self


def _resolve_endpoints(config: WorkerConfig) -> WorkerConfig:
    """Return a config copy with runtime service endpoints resolved."""

    from contextunity.core.discovery import resolve_service_endpoint

    logger = get_contextunit_logger(__name__)

    brain_url = resolve_service_endpoint(
        "brain",
        configured_host=config.brain_url,
        default_host="localhost:50051",
    )
    data = config.model_dump()
    data["brain_url"] = brain_url

    logger.info("Worker service endpoints resolved: brain=%s", brain_url)
    return WorkerConfig.model_validate(data)


def load_config(config_path: str | None = None) -> WorkerConfig:
    """Load worker config through the unified config loader."""
    env_mappings = {
        "WORKER_INSTANCE_NAME": "worker_instance_name",
        "WORKER_TENANTS": "worker_tenants",
        "WORKER_MODULES": "worker_modules",
        "WORKER_ENGINE": "worker_engine",
        "WORKER_MEMORY_SYNTHESIS_ENABLED": "memory_synthesis_enabled",
        "WORKER_MEMORY_SYNTHESIS_TRIGGER_MODE": "memory_synthesis_trigger_mode",
        "WORKER_MEMORY_SYNTHESIS_OLDER_THAN_DAYS": "memory_synthesis_older_than_days",
        "WORKER_MEMORY_SYNTHESIS_BATCH_SIZE": "memory_synthesis_batch_size",
        "WORKER_MEMORY_SYNTHESIS_SCHEDULE_CRON": "memory_synthesis_schedule_cron",
        "WORKER_MEMORY_SYNTHESIS_THRESHOLD_EPISODES": "memory_synthesis_threshold_episodes",
        "WORKER_MEMORY_SYNTHESIS_DLQ_PATH": "memory_synthesis_dlq_path",
        "WORKER_MEMORY_SYNTHESIS_ENQUEUE_CONCURRENCY": ("memory_synthesis_enqueue_concurrency"),
        "WORKER_EMBEDDING_ENRICHMENT_ENABLED": "embedding_enrichment.enabled",
        "WORKER_EMBEDDING_BATCH_SIZE": "embedding_enrichment.batch_size",
        "WORKER_EMBEDDING_MAX_ATTEMPTS": "embedding_enrichment.max_attempts",
        "WORKER_EMBEDDING_INITIAL_BACKOFF_SECONDS": "embedding_enrichment.initial_backoff_seconds",
        "WORKER_EMBEDDING_SCHEDULE_CRON": "embedding_enrichment.schedule_cron",
        "WORKER_EMBEDDING_DLQ_PATH": "embedding_enrichment.dlq_path",
        "TEMPORAL_NAMESPACE": "temporal_namespace",
    }

    cfg = load_service_config(
        WorkerConfig,
        "worker",
        env_mappings=env_mappings,
        config_path=config_path,
    )
    return _resolve_endpoints(cfg)


_registry = ServiceConfigRegistry(load_config)

get_config = _registry.get


def reset_config() -> None:
    """Reset Worker config and every config-derived authentication resource."""
    _registry.reset()

    from contextunity.worker.core.brain_token import reset_brain_signing_backend

    reset_brain_signing_backend()


__all__ = [
    "EmbeddingEnrichmentConfig",
    "WorkerConfig",
    "get_config",
    "load_config",
    "reset_config",
]
