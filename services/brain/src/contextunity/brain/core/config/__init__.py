"""Modular configuration system for contextunity.brain."""

from contextunity.core.config import (
    get_bool_env,
    get_env,
)

from .main import (
    BrainConfig,
    ConsolidationConfig,
    EmbeddingEnrichmentConfig,
    GraphEnrichmentConfig,
    SourceLifecycleConfig,
    get_core_config,
    load_config,
    reset_core_config,
    set_core_config,
)
from .models import (
    ModelsConfig,
)
from .providers import (
    EmbeddingProviderConfig,
    EmbeddingProviderKind,
    PostgresConfig,
)

__all__ = [
    # Main classes
    "BrainConfig",
    "ConsolidationConfig",
    "EmbeddingEnrichmentConfig",
    "GraphEnrichmentConfig",
    "SourceLifecycleConfig",
    # Main functions
    "get_core_config",
    "load_config",
    "reset_core_config",
    "set_core_config",
    # Base utilities
    "get_env",
    "get_bool_env",
    # Model configs
    "ModelsConfig",
    # Provider configs
    "EmbeddingProviderConfig",
    "EmbeddingProviderKind",
    "PostgresConfig",
]
