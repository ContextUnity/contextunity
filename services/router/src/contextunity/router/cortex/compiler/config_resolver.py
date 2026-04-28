"""Config Resolution Engine for the Graph Compiler.

Implements 3-level config hierarchy:
    Per-node config → Graph-wide config → Router defaults

Each node executor receives a fully-resolved config dict, eliminating
the need for verbose per-node definitions in manifests.
"""

from __future__ import annotations

import logging
from typing import Any

logger = logging.getLogger(__name__)


def resolve_node_config(
    node_spec: dict[str, Any],
    graph_config: dict[str, Any],
    router_defaults: dict[str, Any],
) -> dict[str, Any]:
    """Merge config from 3 levels: per-node → graph-wide → Router defaults.

    Priority (highest first):
        1. node_spec["config"] — per-node settings
        2. graph_config["config"] — graph-wide defaults
        3. router_defaults — Router-level defaults from RouterConfig

    Returns:
        Merged config dict. Per-node keys take absolute priority.
    """
    base = dict(router_defaults)

    # Layer 2: graph-wide config overrides router defaults.
    # Callers pass the full graph dict; the actual config lives under the
    # "config" key (both v1alpha4 and v1alpha5).
    graph_level = (graph_config or {}).get("config", {}) or {}
    base.update(graph_level)

    # Layer 1: per-node config overrides everything
    node_level = node_spec.get("config", {}) or {}
    base.update(node_level)

    return base


def resolve_model(
    node_spec: dict[str, Any],
    graph_config: dict[str, Any],
    router_defaults: dict[str, Any],
) -> str:
    """Resolve model with fallback chain.

    Priority:
        1. node_spec["model"]
        2. graph_config["config"]["default_model"]
        3. router_defaults["default_model"]
        4. "" (empty — caller decides how to handle)
    """
    # 1. Node-level model
    model = node_spec.get("model")
    if model:
        return model

    # 2. Graph-wide default_model
    graph_level = (graph_config or {}).get("config", {}) or {}
    model = graph_level.get("default_model")
    if model:
        return model

    # 3. Router default
    model = router_defaults.get("default_model")
    if model:
        return model

    return ""


def resolve_model_secret_ref(
    node_spec: dict[str, Any],
    graph_config: dict[str, Any],
    router_defaults: dict[str, Any],
) -> str | None:
    """Resolve model secret reference with fallback chain.

    Priority:
        1. node_spec["model_secret_ref"]
        2. graph_config["config"]["default_model_secret_ref"]
        3. router_defaults["default_model_secret_ref"]
        4. None
    """
    ref = node_spec.get("model_secret_ref")
    if ref:
        return ref

    graph_level = (graph_config or {}).get("config", {}) or {}
    ref = graph_level.get("default_model_secret_ref")
    if ref:
        return ref

    ref = router_defaults.get("default_model_secret_ref")
    if ref:
        return ref

    return None


def get_router_defaults() -> dict[str, Any]:
    """Extract Router-level defaults from RouterConfig.

    Returns a flat dict of default config values that serve as the
    lowest-priority fallback in the 3-level hierarchy.
    """
    defaults: dict[str, Any] = {}
    try:
        from contextunity.router.core.config.models import RouterConfig

        config = RouterConfig()
        # Extract known default fields if they exist on the config
        for attr in ("default_model", "default_model_secret_ref"):
            val = getattr(config, attr, None)
            if val:
                defaults[attr] = val
    except (ImportError, AttributeError):
        logger.debug("RouterConfig not available — using empty defaults")

    return defaults


__all__ = [
    "resolve_node_config",
    "resolve_model",
    "resolve_model_secret_ref",
    "get_router_defaults",
]
