"""Shared configuration contract for ContextUnity services.

Re-exports all public symbols so existing ``from contextunity.core.config import …``
statements continue to work unchanged.

Module structure::

    config/
    ├── __init__.py   ← you are here (re-exports)
    ├── models.py     ← LogLevel, SharedSecurityConfig, SharedConfig, ServiceConfig
    ├── env.py        ← get_env, get_bool_env, set_env_default, _read_credential
    ├── loader.py     ← _read_service_file, _load_config_file (YAML + TOML)
    └── factory.py    ← load_shared_config_from_env, load_service_config, get_core_config
"""

from .env import _read_credential, get_bool_env, get_env, set_env_default
from .factory import (
    ServiceConfigRegistry,
    _shared_env_kwargs,
    get_core_config,
    load_service_config,
    load_shared_config_from_env,
    reset_core_config,
)
from .loader import (
    _SYSTEM_CONFIG_DIR,
    _load_config_file,
    _load_yaml,
    _read_service_file,
    _read_service_yaml,
)
from .models import LogLevel, ServiceConfig, SharedConfig, SharedSecurityConfig

__all__ = [
    # Models
    "SharedConfig",
    "SharedSecurityConfig",
    "ServiceConfig",
    "LogLevel",
    # Factory
    "load_shared_config_from_env",
    "load_service_config",
    "get_core_config",
    "reset_core_config",
    "ServiceConfigRegistry",
    "_shared_env_kwargs",
    # Env helpers
    "get_env",
    "get_bool_env",
    "set_env_default",
    "_read_credential",
    # Loader
    "_read_service_file",
    "_read_service_yaml",  # legacy alias
    "_load_config_file",
    "_load_yaml",  # legacy alias
    "_SYSTEM_CONFIG_DIR",
]
