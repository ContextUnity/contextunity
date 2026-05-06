"""Configuration models — Pydantic schemas for ContextUnity config.

Contains:
- LogLevel enum
- SharedSecurityConfig — secrets container (Tier 1)
- SharedConfig — platform-wide config (SDK consumers)
- ServiceConfig — base for service-specific configs (extra = "ignore")
"""

from __future__ import annotations

from enum import Enum
from typing import Optional

from pydantic import BaseModel, Field, field_validator


class LogLevel(str, Enum):
    """Standard log levels for all services."""

    DEBUG = "DEBUG"
    INFO = "INFO"
    WARNING = "WARNING"
    ERROR = "ERROR"
    CRITICAL = "CRITICAL"


class SharedSecurityConfig(BaseModel):
    """Security configuration for all ContextUnity services.

    Services extend with service-specific security fields if needed.

    Token signing is ALWAYS active::

        Open Source  → HmacBackend (CU_PROJECT_SECRET, stdlib only)
        Enterprise   → SessionTokenBackend (Shield-signed, Ed25519)
    """

    model_config = {"extra": "ignore"}

    # Access policies (defaults, services can override)
    read_permission: str = Field(
        default="data:read",
        description="Default read permission string",
    )
    write_permission: str = Field(
        default="data:write",
        description="Default write permission string",
    )
    redis_secret_key: str = Field(
        default="",
        description="Key used to encrypt project keys in Redis encrypt-then-MAC",
    )
    project_secret: str = Field(
        default="",
        description="Project HMAC secret for open-source token signing",
    )
    shield_master_key: str = Field(
        default="",
        description="Shield master key for admin CLI operations (encrypt/decrypt shield.db, mint admin tokens)",
    )


class SharedConfig(BaseModel):
    """Shared configuration contract for all ContextUnity services.

    This model unifies common settings that are used across multiple services.
    Services should extend this model with their own specific settings.

    RULE: All settings MUST come through this config chain.
    Direct os.environ/os.getenv is FORBIDDEN.
    """

    # Logging
    log_level: LogLevel = Field(
        default=LogLevel.INFO,
        description="Logging level for the service",
    )
    log_json: bool = Field(
        default=False,
        description="Use JSON log format (default: plain text)",
    )

    # gRPC options
    grpc_reuse_port: bool = Field(
        default=False,
        description="Enable SO_REUSEPORT for gRPC server (default False for dev, True for prod)",
    )

    # Redis (for shared memory, caching, etc.)
    redis_url: Optional[str] = Field(
        default=None,
        description="Redis connection URL (e.g., redis://localhost:6379/0)",
    )

    # Observability
    otel_enabled: bool = Field(
        default=False,
        description="Enable OpenTelemetry tracing",
    )
    otel_endpoint: Optional[str] = Field(
        default=None,
        description="OpenTelemetry collector endpoint",
    )

    service_name: Optional[str] = Field(
        default=None,
        description="Service name for observability (e.g., 'contextunity.brain', 'contextunity.router')",
    )
    service_version: Optional[str] = Field(
        default=None,
        description="Service version for observability",
    )
    cu_platform: Optional[str] = Field(
        default=None,
        description="ContextUnity platform identifier",
    )
    langfuse_enabled: bool = Field(
        default=False,
        description="Enable Langfuse OpenTelemetry tracing",
    )
    langfuse_project_id: Optional[str] = Field(
        default=None,
        description="Langfuse project ID",
    )
    langfuse_host: Optional[str] = Field(
        default="https://cloud.langfuse.com",
        description="Langfuse host URL",
    )

    # TLS configurations
    tls_enabled: bool = Field(default=False, description="Enable TLS for gRPC channels")
    tls_ca_cert: Optional[str] = Field(default=None)
    tls_client_cert: Optional[str] = Field(default=None)
    tls_client_key: Optional[str] = Field(default=None)
    tls_server_cert: Optional[str] = Field(default=None)
    tls_server_key: Optional[str] = Field(default=None)
    tls_require_client_auth: bool = Field(default=True)

    # Service discovery (Redis registration)
    grpc_host: str = Field(
        default="localhost",
        description="Advertised gRPC host for service discovery",
    )

    # Service endpoints (resolved via env → Redis discovery → defaults)
    router_url: str = Field(default="localhost:50050", description="contextunity.router gRPC endpoint")
    brain_url: str = Field(default="localhost:50051", description="contextunity.brain gRPC endpoint")
    shield_url: str = Field(default="localhost:50054", description="contextunity.shield gRPC endpoint")
    zero_url: str = Field(default="localhost:50055", description="contextunity.zero gRPC endpoint")
    worker_url: str = Field(default="localhost:50052", description="contextunity.worker gRPC endpoint")
    brain_mode: str = Field(default="grpc", description="contextunity.brain execution mode")
    temporal_host: str = Field(default="localhost:7233", description="Temporal server endpoint")

    # Bootstrap / Environment state
    manifest_path: str = Field(default="", description="Path to contextunity.project.yaml")

    # Security — unified config, replaces per-service SecurityConfig
    security: SharedSecurityConfig = Field(
        default_factory=SharedSecurityConfig,
        description="Unified security configuration",
    )

    @field_validator("redis_url")
    @classmethod
    def validate_redis_url(cls, v: Optional[str]) -> Optional[str]:
        """Validate Redis URL format."""
        if v is None:
            return v
        if not v.startswith(("redis://", "rediss://", "unix://")):
            raise ValueError("Redis URL must start with redis://, rediss://, or unix://")
        return v

    @field_validator("log_level", mode="before")
    @classmethod
    def validate_log_level(cls, v: str | LogLevel) -> LogLevel:
        """Convert string to LogLevel enum."""
        if isinstance(v, LogLevel):
            return v
        if isinstance(v, str):
            try:
                return LogLevel[v.upper()]
            except KeyError:
                raise ValueError(f"Invalid log level: {v}. Must be one of {[e.value for e in LogLevel]}")
        raise ValueError(f"Log level must be string or LogLevel enum, got {type(v)}")

    model_config = {
        "use_enum_values": True,
        "extra": "forbid",  # Prevent accidental extra fields
    }


class ServiceConfig(SharedConfig):
    """Base configuration for ContextUnity services.

    Extends SharedConfig with ``extra = "ignore"`` so services can
    freely add their own fields via subclassing.

    All services (Shield, Zero, Worker, Workshop, etc.) SHOULD inherit
    from this class rather than from SharedConfig directly.
    """

    model_config = {
        "use_enum_values": True,
        "extra": "ignore",
    }
