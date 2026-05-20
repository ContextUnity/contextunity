"""Config factory — builds SharedConfig and ServiceConfig from env + YAML files.
Provides ``get_core_config`` (cached singleton), ``load_service_config``
(env + YAML/TOML merge), and ``ServiceConfigRegistry`` (per-service singletons).
"""

from __future__ import annotations

import os
from pathlib import Path
from typing import Any, Callable, Generic, Mapping, TypeVar

from pydantic import BaseModel

from .env import _read_credential
from .loader import _load_config_file, _read_service_file
from .models import SharedConfig

_T = TypeVar("_T", bound=BaseModel)


def _shared_env_kwargs() -> dict[str, Any]:
    """Collect SharedConfig-level fields from the current environment variables.

    Reads security credentials (falling back to environment variables) and parses
    standard configuration mappings such as log levels, gRPC parameters, Temporal endpoints,
    and platform modes.

    Returns:
        dict[str, Any]: A dictionary of configuration keyword arguments mapping to
        Pydantic config fields.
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
        "REDIS_ENABLED": "redis.enabled",
        "REDIS_URL": "redis.url",
        "SERVICE_NAME": "service_name",
        "SERVICE_VERSION": "service_version",
        "CU_PLATFORM": "cu_platform",
        "GRPC_TLS_ENABLED": "tls_enabled",
        "GRPC_TLS_CA_CERT": "tls_ca_cert",
        "GRPC_TLS_CLIENT_CERT": "tls_client_cert",
        "GRPC_TLS_CLIENT_KEY": "tls_client_key",
        "GRPC_TLS_SERVER_CERT": "tls_server_cert",
        "GRPC_TLS_SERVER_KEY": "tls_server_key",
        "GRPC_TLS_REQUIRE_CLIENT_AUTH": "tls_require_client_auth",
        # Service endpoint overrides
        "CU_ROUTER_GRPC_URL": "router_url",
        "CU_BRAIN_GRPC_URL": "brain_url",
        "CU_SHIELD_GRPC_URL": "shield_url",
        "CU_WORKER_GRPC_URL": "worker_url",
        "TEMPORAL_HOST": "temporal_host",
        "CU_MANIFEST_PATH": "manifest_path",
        "CU_LOCAL_MODE": "local_mode",
    }

    for env_key, field_name in env_map.items():
        if env_key in os.environ:
            if "." in field_name:
                parts = field_name.split(".")
                current = kwargs
                for part in parts[:-1]:
                    if part not in current:
                        current[part] = {}
                    current = current[part]
                current[parts[-1]] = os.environ[env_key]
            else:
                kwargs[field_name] = os.environ[env_key]

    return kwargs


def _deep_merge(base: dict[str, Any], overlay: Mapping[str, Any]) -> dict[str, Any]:
    """Recursively merge values from an overlay mapping into a base dictionary.

    Args:
        base: The target base dictionary to update in-place.
        overlay: The source mapping to merge from.

    Returns:
        dict[str, Any]: The merged base dictionary.
    """
    for key, value in overlay.items():
        if isinstance(value, Mapping) and isinstance(base.get(key), dict):
            _deep_merge(base[key], value)
        else:
            base[key] = value
    return base


def _set_path(target: dict[str, Any], field_path: str, value: Any) -> None:
    """Set a value in a nested dictionary using a dot-separated field path.

    Creates intermediate sub-dictionaries if they do not exist.

    Args:
        target: The target dictionary to update in-place.
        field_path: The dot-separated path (e.g., "redis.url").
        value: The value to set at the path endpoint.
    """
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
    """Apply nested or dotted overrides to a target dictionary in-place.

    Ensures that sibling keys in nested structures are preserved rather than replaced.

    Args:
        target: The target configuration dictionary.
        overrides: Mapping of overrides to apply, which can contain dotted keys.
    """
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
    fallback_dirs: list[Path] | None = None,
) -> _T:
    """Create and validate a service configuration by merging file defaults and environment variables.

    Applies the following resolution hierarchy (from lowest to highest precedence):
      1. Config file (YAML/TOML) loaded from `config_path` or discovered in `fallback_dirs`.
      2. Core environment variables (SharedConfig parameters).
      3. Standard service environment variables (e.g., `<SERVICE>_HOST`, `<SERVICE>_PORT`).
      4. Explicit service env mappings (e.g., mapping custom env variables to dotted paths).
      5. Explicit programmatic override dictionaries (`extra_env`).

    Loads a local `.env` file first if the `python-dotenv` package is installed.

    Args:
        cls: The ServiceConfig or SharedConfig class type to construct.
        service_name: The identifier of the service (e.g., "brain").
        extra_env: Optional dictionary of direct overrides to apply programmatically.
        env_mappings: Optional dictionary mapping environment variable names to config keys.
        config_path: Optional explicit file path to load configuration from.
        fallback_dirs: Optional list of directory paths to search for configuration files.

    Returns:
        _T: The instantiated and validated configuration model.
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
    file_data = (
        _load_config_file(Path(config_path))
        if config_path
        else _read_service_file(service_name, fallback_dirs=fallback_dirs)
    )
    if file_data:
        _deep_merge(kwargs, file_data)

    # 2. Env base (SharedConfig fields - explicit only)
    _deep_merge(kwargs, _shared_env_kwargs())

    # 3. Standard ServiceConfig fields (host/port) — auto-mapped per service.
    #    E.g. service_name="brain" → BRAIN_HOST, BRAIN_PORT
    from .models import ServiceConfig

    if issubclass(cls, ServiceConfig):
        prefix = service_name.upper()
        if v := os.environ.get(f"{prefix}_HOST"):
            kwargs["host"] = v
        if v := os.environ.get(f"{prefix}_PORT"):
            kwargs["port"] = v

    # 4. Service-specific env mappings (explicit only)
    if env_mappings:
        for env_key, field_path in env_mappings.items():
            if env_key in os.environ:
                _set_path(kwargs, field_path, os.environ[env_key])

    # 5. Service-specific explicit env overrides (from factory hook)
    if extra_env:
        _apply_overrides(kwargs, extra_env)

    # 5. Validate and return (Pydantic performs type coercion and fail-closed validation)
    return cls.model_validate(kwargs)


# ── Singleton cached config ─────────────────────────────────────────

_core_config: SharedConfig | None = None


def get_core_config() -> SharedConfig:
    """Get or instantiate the global cached SharedConfig singleton.

    Loads the core configurations on the first call and stores it globally.

    Returns:
        SharedConfig: The active global configuration object.
    """
    global _core_config
    if _core_config is None:
        _core_config = load_service_config(SharedConfig, service_name="core")
    return _core_config


def reset_core_config() -> None:
    """Reset the cached singleton so the next ``get_core_config()`` re-reads env.

    For tests only — invalidates the cached config so environment changes
    made by ``monkeypatch.setenv`` take effect.
    """
    global _core_config
    _core_config = None


# ── Service Config Registry ─────────────────────────────────────────


class ServiceConfigRegistry(Generic[_T]):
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

    _factory: Callable[[], _T]
    _instance: _T | None

    def __init__(self, factory: Callable[[], _T]) -> None:
        """Initialize the registry with a config creation factory callable.

        Args:
            factory: A callable that instantiates and returns the config model.
        """
        self._factory = factory
        self._instance = None

    def get(self) -> _T:
        """Retrieve the cached config instance, initializing it using the factory on the first call.

        Returns:
            _T: The cached configuration instance.
        """
        if self._instance is None:
            self._instance = self._factory()
        return self._instance

    def set(self, config: _T) -> None:
        """Manually override the cached configuration instance.

        Primarily intended for setting mock configurations during testing.

        Args:
            config: The new configuration instance to cache.
        """
        self._instance = config

    def reset(self) -> None:
        """Clear the cached singleton so the next ``get()`` re-creates it.

        For tests only — invalidates the cached config so environment changes
        made by ``monkeypatch.setenv`` take effect.
        """
        self._instance = None
