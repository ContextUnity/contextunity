"""Modular configuration system for contextunity.brain."""

from .base import (
    DEFAULT_READ_PERMISSION,
    DEFAULT_WRITE_PERMISSION,
    get_bool_env,
    get_env,
)
from .main import (
    Config,
    get_core_config,
    load_config,
    reset_core_config,
    set_core_config,
)
from .models import (
    ModelsConfig,
)

# ConfigPaths is already imported from .main above
from .providers import (
    LocalOpenAIConfig,
    OpenAIConfig,
    PostgresConfig,
)

# Re-export for backward compatibility
__all__ = [
    # Main classes
    "Config",
    # Main functions
    "get_core_config",
    "load_config",
    "reset_core_config",
    "set_core_config",
    # Base utilities
    "get_env",
    "get_bool_env",
    "DEFAULT_READ_PERMISSION",
    "DEFAULT_WRITE_PERMISSION",
    # Model configs
    "ModelsConfig",
    # Provider configs
    "OpenAIConfig",
    "LocalOpenAIConfig",
    "PostgresConfig",
]
