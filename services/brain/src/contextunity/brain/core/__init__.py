"""Core configuration and shared primitives for :mod:`contextunity.brain`."""

from __future__ import annotations

import importlib
import types

from contextunity.core import ContextToken, ContextUnit, TokenBuilder
from contextunity.core.config import set_env_default

from contextunity.brain.core.config import (
    BrainConfig,
    get_bool_env,
    get_core_config,
    get_env,
    load_config,
    reset_core_config,
    set_core_config,
)

__all__ = [
    "BrainConfig",
    "ContextToken",
    "ContextUnit",
    "TokenBuilder",
    "get_bool_env",
    "get_core_config",
    "get_env",
    "load_config",
    "reset_core_config",
    "set_core_config",
    "set_env_default",
]


def __getattr__(name: str) -> types.ModuleType:
    """Lazily expose retained core submodules without importing them eagerly."""
    if name in {"config", "env", "exceptions", "types"}:
        return importlib.import_module(f"contextunity.brain.core.{name}")
    raise AttributeError(name)
