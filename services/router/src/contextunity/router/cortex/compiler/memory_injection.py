"""Memory Injection for the Graph Compiler (Brain Phase C).

Implements `pipeline: memory: true` — auto-injects memory_load and
memory_save platform nodes into compiled graphs.

Injection rewires edges:
    __start__ → first_node  →  __start__ → _memory_load → first_node
    last_node → __end__     →  last_node → _memory_save → __end__

PII scanning is handled internally by the brain_memory_write executor
(via Zero), not as a separate graph node.

Supports retrieval depth tiers (shallow/standard/deep/research)
and experience_lookup configuration for LLM nodes.
"""

from __future__ import annotations

import copy
from typing import Any, Literal

from contextunity.core.exceptions import ConfigurationError
from pydantic import BaseModel, Field

# ── Pydantic Config Models ───────────────────────────────────────

# Valid depth tier literals
DepthTier = Literal["shallow", "standard", "deep", "research"]


class ExperienceLookupConfig(BaseModel, frozen=True):
    """Validated config for experience lookup on LLM nodes."""

    model_config = {"extra": "forbid"}

    enabled: bool = False
    min_q: float = Field(default=0.7, ge=0.0, le=1.0)
    limit: int = Field(default=3, ge=1, le=100)


class GraphPipelineConfig(BaseModel):
    """Validated pipeline section of graph manifest."""

    model_config = {"extra": "forbid"}

    memory: bool = False
    memory_depth: DepthTier = "standard"


# ── Retrieval Depth Tiers ─────────────────────────────────────────

_DEPTH_TIERS: dict[str, dict[str, Any]] = {
    "shallow": {
        "include_facts": True,
        "include_episodes": False,
        "include_experiences": False,
        "facts_limit": 10,
    },
    "standard": {
        "include_facts": True,
        "include_episodes": True,
        "include_experiences": False,
        "facts_limit": 20,
        "episodes_limit": 5,
    },
    "deep": {
        "include_facts": True,
        "include_episodes": True,
        "include_experiences": True,
        "facts_limit": 50,
        "episodes_limit": 10,
        "experiences_limit": 10,
        "multi_query_expansion": True,
    },
    "research": {
        "include_facts": True,
        "include_episodes": True,
        "include_experiences": True,
        "facts_limit": 100,
        "episodes_limit": 50,
        "experiences_limit": 25,
        "multi_query_expansion": True,
        "full_history_scan": True,
    },
}


def get_retrieval_params(depth: str | None) -> dict[str, Any]:
    """Get retrieval parameters for a given depth tier.

    Args:
        depth: One of 'shallow', 'standard', 'deep', 'research'.
               None defaults to 'standard'.

    Returns:
        Dict of retrieval parameters for brain_memory_read.

    Raises:
        ConfigurationError: If depth is not a valid tier.
    """
    tier = depth or "standard"
    if tier not in _DEPTH_TIERS:
        raise ConfigurationError(
            message=(f"Invalid memory_depth '{tier}'. Valid tiers: {sorted(_DEPTH_TIERS.keys())}"),
        )
    return dict(_DEPTH_TIERS[tier])


# ── Experience Lookup Config ──────────────────────────────────────


def build_experience_lookup_config(config: dict[str, Any]) -> dict[str, Any]:
    """Build experience lookup parameters from node config.

    Uses ExperienceLookupConfig Pydantic model for validation.
    Raises ValidationError if values are out of bounds.

    Config keys:
        experience_lookup: bool (default: False)
        experience_min_q: float (default: 0.7, range: [0.0, 1.0])
        experience_limit: int (default: 3, range: [1, 100])

    Returns:
        Dict with 'enabled', 'min_q', 'limit'.
    """
    enabled = config.get("experience_lookup", False)
    if not enabled:
        return {"enabled": False}

    validated = ExperienceLookupConfig(
        enabled=True,
        min_q=config.get("experience_min_q", 0.7),
        limit=config.get("experience_limit", 3),
    )
    return validated.model_dump()


# ── Memory Node Injection ────────────────────────────────────────


def _make_memory_load_node(graph_config: dict[str, Any]) -> dict[str, Any]:
    """Create the _memory_load platform node spec."""
    pipeline = graph_config.get("pipeline", {})
    depth = pipeline.get("memory_depth")
    retrieval_params = get_retrieval_params(depth)

    node_config: dict[str, Any] = {
        "state_output_key": "memory",
    }
    if depth:
        node_config["search_depth"] = depth
    node_config.update(retrieval_params)

    return {
        "name": "_memory_load",
        "type": "platform",
        "tool_binding": "brain_memory_read",
        "config": node_config,
    }


def _make_memory_save_node() -> dict[str, Any]:
    """Create the _memory_save platform node spec.

    PII scanning is handled internally by the brain_memory_write
    executor via Zero — not exposed as a separate graph node.
    """
    return {
        "name": "_memory_save",
        "type": "platform",
        "tool_binding": "brain_memory_write",
        "config": {
            "state_input_key": "messages",
            "pii_scan": True,
        },
    }


def inject_memory_nodes(
    nodes: list[dict],
    edges: list[dict],
    graph_config: dict[str, Any],
) -> tuple[list[dict], list[dict]]:
    """Auto-inject memory nodes if pipeline.memory is true.

    Rewires edges:
        __start__ → first_node  →  __start__ → _memory_load → first_node
        last_node → __end__     →  last_node → _memory_save → __end__

    Args:
        nodes: Original node list (not modified in-place).
        edges: Original edge list (not modified in-place).
        graph_config: Graph-level config dict.

    Returns:
        (new_nodes, new_edges) — copies with injected memory nodes.
        If memory not enabled, returns originals unchanged.
    """
    pipeline = graph_config.get("pipeline", {})
    if not pipeline.get("memory"):
        return nodes, edges

    # Deep copy to avoid mutating originals
    new_nodes = copy.deepcopy(nodes)
    new_edges = copy.deepcopy(edges)

    # Create memory nodes
    load_node = _make_memory_load_node(graph_config)
    save_node = _make_memory_save_node()
    new_nodes.append(load_node)
    new_nodes.append(save_node)

    # Find and rewire __start__ → first_node edge
    for edge in new_edges:
        if edge.get("from") == "__start__" and edge.get("to"):
            first_node = edge["to"]
            edge["to"] = "_memory_load"
            new_edges.append({"from": "_memory_load", "to": first_node})
            break

    # Find and rewire last_node → __end__ edge
    for edge in new_edges:
        if edge.get("to") == "__end__" and edge.get("from"):
            last_node = edge["from"]
            if last_node == "_memory_load":
                continue
            edge["from"] = "_memory_save"
            new_edges.append({"from": last_node, "to": "_memory_save"})
            break

    return new_nodes, new_edges


__all__ = [
    "inject_memory_nodes",
    "get_retrieval_params",
    "build_experience_lookup_config",
    "ExperienceLookupConfig",
    "GraphPipelineConfig",
    "DepthTier",
]
