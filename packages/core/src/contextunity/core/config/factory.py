"""Config factory — builds SharedConfig and ServiceConfig from YAML + env/creds.

Provides ``load_service_config`` (YAML + env/creds merge),
``get_core_config`` (cached singleton), and ``ServiceConfigRegistry``
(per-service singletons).

Resolution hierarchy (lowest → highest precedence):
  1. Config file (YAML/TOML)
  2. Env/creds mappings — unified via ``_read_credential``
     (systemd-creds → env var auto-fallback)
  3. Programmatic overrides (``extra_env``, for list parsing only)
"""

from __future__ import annotations

from pathlib import Path
from typing import Any, Callable, Generic, Mapping, TypeVar

from pydantic import BaseModel

from .env import _read_credential, get_env
from .loader import _load_config_file, _read_service_file
from .models import SharedConfig

_T = TypeVar("_T", bound=BaseModel)


# ── Shared env/creds mappings (apply to ALL services via SharedConfig) ──
#
# Keys = env var names (SCREAMING_SNAKE).
# Values = dotted config field paths.
#
# Resolution for each key goes through _read_credential(key.lower()):
#   1. systemd-creds:  $CREDENTIALS_DIRECTORY/{key_lower}
#   2. env var:        ${KEY}
# If neither exists, the Pydantic field default applies.

SHARED_ENV_MAPPINGS: dict[str, str] = {
    # Logging
    "LOG_LEVEL": "log_level",
    "LOG_JSON": "log_json",
    # gRPC
    "GRPC_REUSE_PORT": "grpc_reuse_port",
    # Redis
    "REDIS_ENABLED": "redis.enabled",
    "REDIS_URL": "redis.url",
    # Observability
    "SERVICE_NAME": "service_name",
    "SERVICE_VERSION": "service_version",
    "CU_PLATFORM": "cu_platform",
    # TLS
    "GRPC_TLS_ENABLED": "tls_enabled",
    "GRPC_TLS_CA_CERT": "tls_ca_cert",
    "GRPC_TLS_CLIENT_CERT": "tls_client_cert",
    "GRPC_TLS_CLIENT_KEY": "tls_client_key",
    "GRPC_TLS_SERVER_CERT": "tls_server_cert",
    "GRPC_TLS_SERVER_KEY": "tls_server_key",
    "GRPC_TLS_REQUIRE_CLIENT_AUTH": "tls_require_client_auth",
    # Service endpoints
    "CU_ROUTER_GRPC_URL": "router_url",
    "CU_BRAIN_GRPC_URL": "brain_url",
    "CU_SHIELD_GRPC_URL": "shield_url",
    "CU_WORKER_GRPC_URL": "worker_url",
    "TEMPORAL_HOST": "temporal_host",
    # Bootstrap
    "CU_MANIFEST_PATH": "manifest_path",
    "CU_LOCAL_MODE": "local_mode",
    # Security (systemd-creds on prod, env fallback on dev)
    "REDIS_SECRET_KEY": "security.redis_secret_key",
    "CU_PROJECT_SECRET": "security.project_secret",
}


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


def _resolve_mappings(
    kwargs: dict[str, Any],
    mappings: dict[str, str],
) -> None:
    """Resolve env/creds mappings via ``_read_credential``.

    For each mapping entry ``ENV_KEY → field.path``:
      1. Check ``$CREDENTIALS_DIRECTORY/env_key`` (systemd-creds, prod)
      2. Check ``$ENV_KEY`` (env var, dev fallback)
      3. Skip if neither exists — Pydantic default applies

    Args:
        kwargs: The config dict being built (mutated in-place).
        mappings: ``{ENV_VAR_NAME: "dotted.field.path"}`` dictionary.
    """
    for env_key, field_path in mappings.items():
        value = _read_credential(env_key.lower())
        if value:
            _set_path(kwargs, field_path, value)


def load_service_config(
    cls: type[_T],
    service_name: str,
    *,
    extra_env: dict[str, Any] | None = None,
    env_mappings: dict[str, str] | None = None,
    config_path: str | Path | None = None,
    fallback_dirs: list[Path] | None = None,
) -> _T:
    """Build a service config from YAML file + env/creds overrides.

    Resolution hierarchy (lowest → highest precedence):
      1. Config file (YAML/TOML) — source of truth for non-secret settings.
      2. Shared env/creds mappings (``SHARED_ENV_MAPPINGS``) — platform-wide
         settings resolved via ``_read_credential`` (systemd-creds → env).
      3. Per-service env/creds mappings (``env_mappings``) — service-specific
         settings resolved via the same ``_read_credential`` path.
      4. Programmatic overrides (``extra_env``) — for list parsing and
         edge cases only. Prefer YAML or env_mappings.

    Loads a local ``.env`` file first if ``python-dotenv`` is installed.

    Args:
        cls: The ServiceConfig or SharedConfig class type to construct.
        service_name: The identifier of the service (e.g., "brain").
        extra_env: Programmatic overrides (list parsing, edge cases).
        env_mappings: Per-service ``{ENV_VAR: "dotted.field.path"}`` mappings.
        config_path: Explicit file path to load configuration from.
        fallback_dirs: Directory paths to search for configuration files.

    Returns:
        _T: The instantiated and validated configuration model.
    """
    # Load .env if available (dev convenience, no-op on prod)
    try:
        from dotenv import load_dotenv

        env_file = Path.cwd() / ".env"
        if env_file.exists():
            load_dotenv(env_file, override=False)
    except ImportError:
        pass

    kwargs: dict[str, Any] = {}

    # 1. Config file (YAML/TOML) — base layer
    file_data = (
        _load_config_file(Path(config_path))
        if config_path
        else _read_service_file(service_name, fallback_dirs=fallback_dirs)
    )
    if file_data:
        _deep_merge(kwargs, file_data)

    # 2. Shared mappings — platform-wide (SharedConfig fields + security)
    _resolve_mappings(kwargs, SHARED_ENV_MAPPINGS)

    # 2b. HOST/PORT — auto-prefixed per service
    from .models import ServiceConfig

    if issubclass(cls, ServiceConfig):
        prefix = service_name.upper()
        for field, suffix in [("host", "HOST"), ("port", "PORT")]:
            value = get_env(f"{prefix}_{suffix}")
            if value:
                kwargs[field] = value

    # 3. Per-service mappings — service-specific fields
    if env_mappings:
        _resolve_mappings(kwargs, env_mappings)

    # 4. Programmatic overrides (list parsing, edge cases)
    if extra_env:
        _apply_overrides(kwargs, extra_env)

    result = cls.model_validate(kwargs)
    return result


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
        if self._instance is not None:
            return self._instance
        config = self._factory()
        self.set(config)
        return config

    def set(self, config: _T) -> None:
        """Manually override the cached configuration instance.

        Primarily intended for setting mock configurations during testing.

        Args:
            config: The new configuration instance to cache.
        """
        self._instance = config

        # Propagate this service config to the core global config so that
        # core modules (e.g. discovery) share this active configuration.
        global _core_config
        if isinstance(config, SharedConfig):
            _core_config = config

    def reset(self) -> None:
        """Clear the cached singleton so the next ``get()`` re-creates it.

        For tests only — invalidates the cached config so environment changes
        made by ``monkeypatch.setenv`` take effect.
        """
        global _core_config
        if _core_config is self._instance:
            _core_config = None
        self._instance = None
