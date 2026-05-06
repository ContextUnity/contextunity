"""Config factory — builds SharedConfig and ServiceConfig from env + files.

Provides ``load_shared_config_from_env`` (env-only), ``load_service_config``
(env + YAML/TOML merge), and ``get_core_config`` (cached singleton).
"""

from __future__ import annotations

import os
from typing import Any, TypeVar

from .env import _read_credential
from .loader import _read_service_file
from .models import ServiceConfig, SharedConfig, SharedSecurityConfig

_T = TypeVar("_T", bound=ServiceConfig)


def load_shared_config_from_env() -> SharedConfig:
    """Load shared configuration from environment variables.

    This is the ONLY place where os.getenv is allowed for shared settings.
    All other code MUST use the config object.

    Environment variables:
    - LOG_LEVEL: Logging level (DEBUG, INFO, WARNING, ERROR, CRITICAL)
    - LOG_JSON: Use JSON log format (true/false, default: false)
    - REDIS_URL: Redis connection URL
    - OTEL_ENABLED: Enable OpenTelemetry (true/false)
    - OTEL_ENDPOINT: OpenTelemetry collector endpoint
    - SERVICE_NAME: Service name for observability
    - SERVICE_VERSION: Service version
    - GRPC_REUSE_PORT: Enable SO_REUSEPORT (true/false)

    Returns:
        SharedConfig instance with values from environment or defaults.
    """
    # Security defaults (systemd-creds first, then env)
    security = SharedSecurityConfig(
        redis_secret_key=_read_credential("redis_secret_key", os.getenv("REDIS_SECRET_KEY", "")),
        project_secret=_read_credential("cu_project_secret", os.getenv("CU_PROJECT_SECRET", "")),
        shield_master_key=_read_credential("shield_master_key", os.getenv("SHIELD_MASTER_KEY", "")),
    )

    return SharedConfig(
        log_level=os.getenv("LOG_LEVEL", "INFO"),
        log_json=os.getenv("LOG_JSON", "false").lower() in ("true", "1", "yes"),
        grpc_reuse_port=os.getenv("GRPC_REUSE_PORT", "false").lower() in ("true", "1", "yes", "on"),
        redis_url=os.getenv("REDIS_URL"),
        otel_enabled=os.getenv("OTEL_ENABLED", "false").lower() in ("true", "1", "yes", "on"),
        otel_endpoint=os.getenv("OTEL_ENDPOINT"),
        service_name=os.getenv("SERVICE_NAME"),
        service_version=os.getenv("SERVICE_VERSION"),
        cu_platform=os.getenv("CU_PLATFORM"),
        langfuse_enabled=os.getenv("LANGFUSE_ENABLED", "false").lower() in ("true", "1", "yes", "on"),
        langfuse_project_id=os.getenv("LANGFUSE_PROJECT_ID"),
        langfuse_host=os.getenv("LANGFUSE_HOST", "https://cloud.langfuse.com"),
        tls_enabled=os.getenv("GRPC_TLS_ENABLED", "false").lower() in ("true", "1", "yes", "on"),
        tls_ca_cert=os.getenv("GRPC_TLS_CA_CERT"),
        tls_client_cert=os.getenv("GRPC_TLS_CLIENT_CERT"),
        tls_client_key=os.getenv("GRPC_TLS_CLIENT_KEY"),
        tls_server_cert=os.getenv("GRPC_TLS_SERVER_CERT"),
        tls_server_key=os.getenv("GRPC_TLS_SERVER_KEY"),
        tls_require_client_auth=os.getenv("GRPC_TLS_REQUIRE_CLIENT_AUTH", "true").lower() not in ("false", "0", "no"),
        grpc_host=os.getenv("GRPC_HOST", "localhost"),
        router_url=os.getenv("CU_ROUTER_GRPC_URL", "localhost:50050"),
        brain_url=os.getenv("CU_BRAIN_GRPC_URL", "localhost:50051"),
        shield_url=os.getenv("CU_SHIELD_GRPC_URL", "localhost:50054"),
        zero_url=os.getenv("CU_ZERO_GRPC_URL", "localhost:50055"),
        worker_url=os.getenv("CU_WORKER_GRPC_URL", "localhost:50052"),
        brain_mode=os.getenv("CU_BRAIN_MODE", "grpc"),
        temporal_host=os.getenv("TEMPORAL_HOST", "localhost:7233"),
        manifest_path=os.getenv("CU_MANIFEST_PATH", ""),
        security=security,
    )


def _shared_env_kwargs() -> dict[str, Any]:
    """Collect SharedConfig-level fields from environment.

    Used by :func:`load_service_config` to seed the inherited SharedConfig
    fields, while keeping systemd-creds → env → default priority.
    """
    security = SharedSecurityConfig(
        redis_secret_key=_read_credential("redis_secret_key", os.getenv("REDIS_SECRET_KEY", "")),
        project_secret=_read_credential("cu_project_secret", os.getenv("CU_PROJECT_SECRET", "")),
        shield_master_key=_read_credential("shield_master_key", os.getenv("SHIELD_MASTER_KEY", "")),
    )

    return {
        "log_level": os.getenv("LOG_LEVEL", "INFO"),
        "log_json": os.getenv("LOG_JSON", "false").lower() in ("true", "1", "yes"),
        "grpc_reuse_port": os.getenv("GRPC_REUSE_PORT", "false").lower() in ("true", "1", "yes", "on"),
        "redis_url": os.getenv("REDIS_URL"),
        "otel_enabled": os.getenv("OTEL_ENABLED", "false").lower() in ("true", "1", "yes", "on"),
        "otel_endpoint": os.getenv("OTEL_ENDPOINT"),
        "service_name": os.getenv("SERVICE_NAME"),
        "service_version": os.getenv("SERVICE_VERSION"),
        "cu_platform": os.getenv("CU_PLATFORM"),
        "langfuse_enabled": os.getenv("LANGFUSE_ENABLED", "false").lower() in ("true", "1", "yes", "on"),
        "langfuse_project_id": os.getenv("LANGFUSE_PROJECT_ID"),
        "langfuse_host": os.getenv("LANGFUSE_HOST", "https://cloud.langfuse.com"),
        "tls_enabled": os.getenv("GRPC_TLS_ENABLED", "false").lower() in ("true", "1", "yes", "on"),
        "tls_ca_cert": os.getenv("GRPC_TLS_CA_CERT"),
        "tls_client_cert": os.getenv("GRPC_TLS_CLIENT_CERT"),
        "tls_client_key": os.getenv("GRPC_TLS_CLIENT_KEY"),
        "tls_server_cert": os.getenv("GRPC_TLS_SERVER_CERT"),
        "tls_server_key": os.getenv("GRPC_TLS_SERVER_KEY"),
        "tls_require_client_auth": os.getenv("GRPC_TLS_REQUIRE_CLIENT_AUTH", "true").lower()
        not in ("false", "0", "no"),
        "grpc_host": os.getenv("GRPC_HOST", "localhost"),
        "router_url": os.getenv("CU_ROUTER_GRPC_URL", "localhost:50050"),
        "brain_url": os.getenv("CU_BRAIN_GRPC_URL", "localhost:50051"),
        "shield_url": os.getenv("CU_SHIELD_GRPC_URL", "localhost:50054"),
        "zero_url": os.getenv("CU_ZERO_GRPC_URL", "localhost:50055"),
        "worker_url": os.getenv("CU_WORKER_GRPC_URL", "localhost:50052"),
        "brain_mode": os.getenv("CU_BRAIN_MODE", "grpc"),
        "temporal_host": os.getenv("TEMPORAL_HOST", "localhost:7233"),
        "manifest_path": os.getenv("CU_MANIFEST_PATH", ""),
        "security": security,
    }


def load_service_config(
    cls: type[_T],
    service_name: str,
    *,
    extra_env: dict[str, Any] | None = None,
) -> _T:
    """Create a service config by merging env + config file.

    **Settings** priority (highest wins)::

        config file (YAML / TOML)
        └── .env / environment variables
            └── class defaults

    **Secrets** are loaded separately (not from config files)::

        systemd-creds  (_read_credential)
        └── environment variable
            └── empty string

    Args:
        cls: A :class:`ServiceConfig` subclass.
        service_name: Lowercase service identifier (e.g. ``"brain"``).
            Used to locate ``{service_name}.yml`` across the resolution chain.
        extra_env: Additional service-specific env overrides to merge
            **before** config file (i.e. file wins over these).

    Returns:
        Fully validated config instance.
    """
    # 1. Env base (SharedConfig fields)
    kwargs = _shared_env_kwargs()

    # 2. Service-specific env overrides
    if extra_env:
        kwargs.update(extra_env)

    # 3. Config file overlay — YAML or TOML (takes priority over env)
    file_data = _read_service_file(service_name)
    if file_data:
        kwargs.update(file_data)

    # 4. Validate and return
    return cls.model_validate(kwargs)


# ── Singleton cached config ─────────────────────────────────────────

_core_config: SharedConfig | None = None


def get_core_config() -> SharedConfig:
    """Get or create the singleton SharedConfig.

    Loads from environment on first call, caches for subsequent calls.
    SDK clients (RouterClient, BrainClient) use this to resolve endpoints.
    """
    global _core_config
    if _core_config is None:
        _core_config = load_shared_config_from_env()
    return _core_config


def reset_core_config() -> None:
    """Reset the cached singleton so the next ``get_core_config()`` re-reads env.

    For tests only — invalidates the cached config so environment changes
    made by ``monkeypatch.setenv`` take effect.
    """
    global _core_config
    _core_config = None
