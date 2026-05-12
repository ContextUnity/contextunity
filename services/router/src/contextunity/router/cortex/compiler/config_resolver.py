"""Config Resolution Engine for the Graph Compiler.

Implements 3-level config hierarchy:
    Per-node config → Graph-wide config → Router defaults

Each node executor receives a fully-resolved config dict, eliminating
the need for verbose per-node definitions in manifests.
"""

from __future__ import annotations

import logging
from typing import TypeGuard

from contextunity.router.cortex.compiler.types import (
    CompilerNodeSpec,
    NodeConfig,
    ProjectManifest,
)

logger = logging.getLogger(__name__)


def _is_node_config(val: object) -> TypeGuard[NodeConfig]:
    return isinstance(val, dict)


def _merge_layer(base: NodeConfig, layer: NodeConfig) -> None:
    """Merge a config layer into *base*, deep-merging ``tool_config``."""
    tool_cfg = layer.get("tool_config")
    base_tool_cfg = base.get("tool_config")

    # Shallow-merge all keys first
    base.update(layer)

    # Deep-merge tool_config if both layers had it
    if isinstance(tool_cfg, dict) and isinstance(base_tool_cfg, dict):
        base["tool_config"] = {**base_tool_cfg, **tool_cfg}


def resolve_node_config(
    node_spec: CompilerNodeSpec,
    graph_config: ProjectManifest,
    router_defaults: NodeConfig,
) -> NodeConfig:
    """Merge config from 3 levels: per-node → graph-wide → Router defaults.

    Priority (highest first):
        1. node_spec["config"] — per-node settings
        2. graph_config["config"] — graph-wide defaults
        3. router_defaults — Router-level defaults from RouterConfig

    ``tool_config`` dicts are deep-merged across layers so that
    graph-wide tool defaults survive per-node overrides.

    Returns:
        Merged config dict. Per-node keys take absolute priority.
    """
    base: NodeConfig = {**router_defaults}

    # Layer 2: graph-wide config overrides router defaults.
    if _is_node_config(graph_config):
        _merge_layer(base, graph_config)

    # Layer 1: per-node config overrides everything
    node_level = node_spec.get("config")
    if _is_node_config(node_level):
        _merge_layer(base, node_level)

    return base


def resolve_model(
    node_spec: CompilerNodeSpec,
    graph_config: ProjectManifest,
    router_defaults: NodeConfig,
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
    graph_level = graph_config or {}
    model = graph_level.get("default_model")
    if model:
        return model

    # 3. Router default
    model = router_defaults.get("default_model")
    if model:
        return model

    return ""


def resolve_model_secret_ref(
    node_spec: CompilerNodeSpec,
    graph_config: ProjectManifest,
    router_defaults: NodeConfig,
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

    graph_level = graph_config or {}
    ref = graph_level.get("default_model_secret_ref")
    if ref:
        return ref

    ref = router_defaults.get("default_model_secret_ref")
    if ref:
        return ref

    return None


def get_router_defaults() -> NodeConfig:
    """Extract Router-level defaults from RouterSection.

    Returns a flat dict of default config values that serve as the
    lowest-priority fallback in the 3-level hierarchy.
    """
    defaults: NodeConfig = {}
    try:
        from contextunity.router.core.config.models import RouterSection

        config = RouterSection()
        # Extract known default fields if they exist on the config
        for attr in ("default_model", "default_model_secret_ref"):
            val = getattr(config, attr, None)
            if val:
                defaults[attr] = val
    except (ImportError, AttributeError):
        logger.debug("RouterSection not available — using empty defaults")

    return defaults


__all__ = [
    "resolve_node_config",
    "resolve_model",
    "resolve_model_secret_ref",
    "get_router_defaults",
]
