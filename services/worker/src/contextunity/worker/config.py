"""
Configuration for contextunity.worker.

Single entry: config loaded via load_service_config (env + YAML).
All service code must use get_config(); do not use os.getenv for worker settings.
"""

from typing import Optional

from contextunity.core import get_contextunit_logger
from contextunity.core.config import ServiceConfig, get_env, load_service_config
from pydantic import Field


class WorkerConfig(ServiceConfig):
    """Configuration for contextunity.worker.

    Inherits from ServiceConfig (→ SharedConfig):
    - temporal_host (from SharedConfig, env: TEMPORAL_HOST)
    - brain_url (from SharedConfig, env: CU_BRAIN_GRPC_URL)

    Worker-specific fields defined here.
    """

    # Temporal
    temporal_namespace: str = Field(
        default="default",
        description="Temporal namespace",
    )

    # Worker service
    worker_port: int = Field(
        default=50052,
        description="Worker gRPC port",
    )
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

    @property
    def brain_endpoint(self) -> str:
        """Alias for brain_url — backward compat for worker service code."""
        return self.brain_url


# Singleton
_config: Optional[WorkerConfig] = None


def get_config() -> WorkerConfig:
    """Get or create the global config instance (single entry for config/env)."""
    global _config
    if _config is None:
        extra = {}
        # Worker-specific env reads (not handled by SharedConfig)
        if v := get_env("WORKER_PORT"):
            try:
                extra["worker_port"] = int(v)
            except ValueError:
                pass
        if v := get_env("WORKER_INSTANCE_NAME"):
            extra["worker_instance_name"] = v
        if v := get_env("WORKER_TENANTS"):
            extra["worker_tenants"] = v
        if v := get_env("WORKER_MODULES"):
            extra["worker_modules"] = v
        if v := get_env("WORKER_ENGINE"):
            extra["worker_engine"] = v

        _config = load_service_config(WorkerConfig, "worker", extra_env=extra)
        _resolve_endpoints(_config)
    return _config


def _resolve_endpoints(cfg: WorkerConfig) -> None:
    """Resolve service endpoints once at startup (env → Redis → defaults)."""

    from contextunity.core.discovery import resolve_service_endpoint

    logger = get_contextunit_logger(__name__)

    cfg.brain_url = resolve_service_endpoint(
        "brain",
        configured_host=cfg.brain_url,
        default_host="localhost:50051",
    )

    logger.info("Worker service endpoints resolved: brain=%s", cfg.brain_url)


__all__ = ["WorkerConfig", "get_config"]
