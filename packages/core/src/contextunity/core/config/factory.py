"""Config factory — builds SharedConfig and ServiceConfig from env + files.

Provides ``load_shared_config_from_env`` (env-only), ``load_service_config``
(env + YAML/TOML merge), and ``get_core_config`` (cached singleton).
"""

from __future__ import annotations

import os
from pathlib import Path
from typing import Any, Callable, Mapping, TypeVar

from .env import _read_credential
from .loader import _load_config_file, _read_service_file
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

    Only includes fields that are explicitly set in the environment,
    allowing the config file to provide defaults (file < env precedence).
    """
    kwargs: dict[str, Any] = {}

    # 1. Security (systemd-creds / env overrides)
    # We always load security to ensure systemd-creds apply even if env is empty
    security = {
        "redis_secret_key": _read_credential("redis_secret_key", os.getenv("REDIS_SECRET_KEY", "")),
        "project_secret": _read_credential("cu_project_secret", os.getenv("CU_PROJECT_SECRET", "")),
        "shield_master_key": _read_credential("shield_master_key", os.getenv("SHIELD_MASTER_KEY", "")),
    }
    kwargs["security"] = security

    # 2. Map env vars to SharedConfig fields
    env_map = {
        "LOG_LEVEL": "log_level",
        "LOG_JSON": "log_json",
        "GRPC_REUSE_PORT": "grpc_reuse_port",
        "REDIS_URL": "redis_url",
        "OTEL_ENABLED": "otel_enabled",
        "OTEL_ENDPOINT": "otel_endpoint",
        "SERVICE_NAME": "service_name",
        "SERVICE_VERSION": "service_version",
        "CU_PLATFORM": "cu_platform",
        "LANGFUSE_ENABLED": "langfuse_enabled",
        "LANGFUSE_PROJECT_ID": "langfuse_project_id",
        "LANGFUSE_HOST": "langfuse_host",
        "GRPC_TLS_ENABLED": "tls_enabled",
        "GRPC_TLS_CA_CERT": "tls_ca_cert",
        "GRPC_TLS_CLIENT_CERT": "tls_client_cert",
        "GRPC_TLS_CLIENT_KEY": "tls_client_key",
        "GRPC_TLS_SERVER_CERT": "tls_server_cert",
        "GRPC_TLS_SERVER_KEY": "tls_server_key",
        "GRPC_TLS_REQUIRE_CLIENT_AUTH": "tls_require_client_auth",
        "GRPC_HOST": "grpc_host",
        "CU_ROUTER_GRPC_URL": "router_url",
        "CU_BRAIN_GRPC_URL": "brain_url",
        "CU_SHIELD_GRPC_URL": "shield_url",
        "CU_ZERO_GRPC_URL": "zero_url",
        "CU_WORKER_GRPC_URL": "worker_url",
        "CU_BRAIN_MODE": "brain_mode",
        "TEMPORAL_HOST": "temporal_host",
        "CU_MANIFEST_PATH": "manifest_path",
    }

    for env_key, field_name in env_map.items():
        if env_key in os.environ:
            kwargs[field_name] = os.environ[env_key]

    return kwargs


def _deep_merge(base: dict[str, Any], overlay: Mapping[str, Any]) -> dict[str, Any]:
    """Recursively merge overlay into base.

    Dict values are merged recursively; scalar/list values replace the target.
    ``base`` is mutated and returned for efficient loader assembly.
    """
    for key, value in overlay.items():
        if isinstance(value, Mapping) and isinstance(base.get(key), dict):
            _deep_merge(base[key], value)
        else:
            base[key] = value
    return base


def _set_path(target: dict[str, Any], field_path: str, value: Any) -> None:
    """Set a dotted config path on a nested dictionary."""
    parts = field_path.split(".")
    current = target
    for part in parts[:-1]:
        existing = current.get(part)
        if not isinstance(existing, dict):
            existing = {}
            current[part] = existing
        current = existing
    current[parts[-1]] = value


def _apply_overrides(target: dict[str, Any], overrides: Mapping[str, Any]) -> None:
    """Apply nested or dotted overrides without wiping sibling config keys."""
    for key, value in overrides.items():
        if "." in key:
            _set_path(target, key, value)
        elif isinstance(value, Mapping) and isinstance(target.get(key), dict):
            _deep_merge(target[key], value)
        else:
            target[key] = value


def load_service_config(
    cls: type[_T],
    service_name: str,
    *,
    extra_env: dict[str, Any] | None = None,
    env_mappings: dict[str, str] | None = None,
    config_path: str | Path | None = None,
) -> _T:
    """Create a service config by merging config file + env.

    **Settings** priority (highest wins)::

        environment variables / .env
        └── config file (YAML / TOML)
            └── class defaults

    **Secrets** are loaded separately (not from config files)::

        systemd-creds  (_read_credential)
        └── environment variable

    Args:
        cls: A :class:`ServiceConfig` subclass.
        service_name: Lowercase service identifier (e.g. ``"brain"``).
            Used to locate ``{service_name}.yml`` across the resolution chain.
        extra_env: Hardcoded/computed overrides to apply on top of config
            (highest priority). Supports nested dicts and dotted paths.
        env_mappings: Dictionary mapping env var names to config fields.
            Supports dot-notation for nested models (e.g., ``{"VERTEX_PROJECT_ID": "vertex.project_id"}``).
        config_path: Optional explicit config file path. Used by CLIs/tests that
            need a one-off file instead of service discovery.

    Returns:
        Fully validated config instance.
    """
    # Try to load deterministic `.env` if available before any env resolution
    try:
        from dotenv import load_dotenv

        env_file = Path.cwd() / ".env"
        if env_file.exists():
            load_dotenv(env_file, override=False)
    except ImportError:
        pass

    kwargs: dict[str, Any] = {}

    # 1. Config file overlay — YAML or TOML (base priority)
    file_data = _load_config_file(Path(config_path)) if config_path else _read_service_file(service_name)
    if file_data:
        _deep_merge(kwargs, file_data)

    # 2. Env base (SharedConfig fields - explicit only)
    _deep_merge(kwargs, _shared_env_kwargs())

    # 3. Service-specific env mappings (explicit only)
    if env_mappings:
        for env_key, field_path in env_mappings.items():
            if env_key in os.environ:
                _set_path(kwargs, field_path, os.environ[env_key])

    # 4. Service-specific explicit env overrides (from factory hook)
    if extra_env:
        _apply_overrides(kwargs, extra_env)

    # 5. Validate and return (Pydantic performs type coercion and fail-closed validation)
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


# ── Service Config Registry ─────────────────────────────────────────


class ServiceConfigRegistry:
    """Centralised singleton manager for ServiceConfig subclasses.

    Eliminates per-service ``_config / get_config / reset_config`` boilerplate.

    Usage in a service module::

        from contextunity.core.config import ServiceConfigRegistry, load_service_config

        def _build() -> MyConfig:
            env_mappings = {"MY_VAR": "my_var"}
            return load_service_config(MyConfig, "myservice", env_mappings=env_mappings)

        _registry = ServiceConfigRegistry(_build)

        # Public API
        get_config = _registry.get
        reset_config = _registry.reset

    Benefits:
    - Singleton lifecycle managed in one place.
    - ``reset()`` always works the same way (test isolation).
    - ``post_init`` hooks are supported via the factory callable.
    """

    def __init__(self, factory: Callable[[], _T]) -> None:
        self._factory = factory
        self._instance: _T | None = None

    def get(self) -> _T:
        """Return the cached config, creating it on first call."""
        if self._instance is None:
            self._instance = self._factory()
        return self._instance

    def set(self, config: _T) -> None:
        """Override the cached instance (useful for tests)."""
        self._instance = config

    def reset(self) -> None:
        """Clear the cached singleton so the next ``get()`` re-creates it.

        For tests only — invalidates the cached config so environment changes
        made by ``monkeypatch.setenv`` take effect.
        """
        self._instance = None
