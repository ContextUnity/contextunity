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
from typing import ClassVar, Literal

from contextunity.core.exceptions import ConfigurationError
from contextunity.core.types import is_object_dict, is_object_list
from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator

from contextunity.router.cortex.compiler.node_config import NodeConfig
from contextunity.router.cortex.compiler.state_routing import read_state_input
from contextunity.router.cortex.compiler.types import (
    CompilerEdgeSpec,
    CompilerNodeSpec,
    ProjectManifest,
)
from contextunity.router.cortex.types import GraphState

# ── Pydantic Config Models ───────────────────────────────────────

# Valid depth tier literals
DepthTier = Literal["shallow", "standard", "deep", "research"]
type RetrievalParamValue = bool | int
type RetrievalParams = dict[str, RetrievalParamValue]


class AutoExtractGraphCompletionPipelineConfig(BaseModel, frozen=True):
    """Per-graph overrides for the graph-completion extract path."""

    model_config: ClassVar[ConfigDict] = ConfigDict(extra="forbid")

    enabled: bool | None = None
    hash_dedup: bool | None = None


class AutoExtractUserMessagePipelineConfig(BaseModel, frozen=True):
    """Per-graph overrides for the user-turn extract path."""

    model_config: ClassVar[ConfigDict] = ConfigDict(extra="forbid")

    enabled: bool | None = None
    cooldown_seconds: int | None = Field(default=None, ge=0)


class AutoExtractPipelineConfig(BaseModel, frozen=True):
    """Per-graph ``pipeline.auto_extract`` block in the project manifest.

    Only fields set here override ``router.yml`` ``memory.auto_extract`` defaults
    for that graph. Tenant scope is declared separately via graph ``allowed_tenants``;
    use distinct graph entries when tenants need different extract policy.
    """

    model_config: ClassVar[ConfigDict] = ConfigDict(extra="forbid")

    enabled: bool | None = None
    graph_completion: AutoExtractGraphCompletionPipelineConfig | None = None
    user_message: AutoExtractUserMessagePipelineConfig | None = None
    min_messages: int | None = Field(default=None, ge=1)
    max_facts_per_extraction: int | None = Field(default=None, ge=1, le=50)
    max_cost_usd: float | None = Field(default=None, gt=0)
    confidence_threshold: float | None = Field(default=None, ge=0.0, le=1.0)
    extraction_model: str | None = None

    @model_validator(mode="before")
    @classmethod
    def _migrate_legacy_flat_fields(cls, data: object) -> object:
        if not is_object_dict(data):
            return data
        legacy_strategy = data.pop("strategy", None)
        legacy_hash_dedup = data.pop("hash_dedup", None)
        legacy_cooldown = data.pop("cooldown_seconds", None)
        if legacy_strategy is None and legacy_hash_dedup is None and legacy_cooldown is None:
            return data

        graph_raw = data.get("graph_completion", {})
        user_raw = data.get("user_message", {})
        graph: dict[str, object] = dict(graph_raw) if is_object_dict(graph_raw) else {}
        user: dict[str, object] = dict(user_raw) if is_object_dict(user_raw) else {}

        if legacy_strategy in ("graph_completion", "both"):
            graph.setdefault("enabled", True)
        elif legacy_strategy == "user_message":
            graph.setdefault("enabled", False)
        if legacy_strategy in ("user_message", "both"):
            user.setdefault("enabled", True)

        if legacy_hash_dedup is not None and "hash_dedup" not in graph:
            graph["hash_dedup"] = legacy_hash_dedup
        if legacy_cooldown is not None and "cooldown_seconds" not in user:
            user["cooldown_seconds"] = legacy_cooldown

        data["graph_completion"] = graph
        data["user_message"] = user
        return data


class SynapseLookupPipelineConfig(BaseModel, frozen=True):
    """Per-graph override for BrainSynapse lookup rollout."""

    model_config: ClassVar[ConfigDict] = ConfigDict(extra="forbid")

    enabled: bool | None = None


class ExperienceLookupConfig(BaseModel, frozen=True):
    """Bounded parameters controlling Brain experience similarity search on LLM nodes."""

    model_config: ClassVar[ConfigDict] = ConfigDict(extra="forbid")

    enabled: bool = False
    min_q: float = Field(default=0.7, ge=0.0, le=1.0)
    limit: int = Field(default=3, ge=1, le=100)


class GraphPipelineConfig(BaseModel):
    """Toggle and depth configuration for the ``pipeline:`` manifest section.

    The ``memory_synapse_*`` fields are optional filter overrides for the
    depth-tier BrainSynapse query that ``deep``/``research`` inject
    alongside ``_memory_load`` — when omitted, the query is unfiltered
    beyond the tier's own bounded ``min_q``/``limit`` defaults.
    """

    model_config: ClassVar[ConfigDict] = ConfigDict(extra="forbid")

    memory: bool = False
    memory_depth: DepthTier = "standard"
    memory_synapse_min_q: float | None = Field(default=None, ge=0.0, le=1.0)
    memory_synapse_node_role: str | None = None
    memory_synapse_action_type: str | None = None
    memory_synapse_scope_path: str | None = None
    synapse_lookup: SynapseLookupPipelineConfig | None = None
    auto_extract: AutoExtractPipelineConfig | None = None
    reflection: bool = False
    verification: bool = False
    visualization: bool = False
    suggestions: bool = False

    @field_validator("synapse_lookup", mode="before")
    @classmethod
    def _coerce_synapse_lookup(cls, value: object) -> object:
        if isinstance(value, bool):
            return {"enabled": value}
        return value


# ── Retrieval Depth Tiers ─────────────────────────────────────────

_DEPTH_TIERS: dict[str, RetrievalParams] = {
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
    },
}


def get_retrieval_params(depth: str | None) -> RetrievalParams:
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


def build_experience_lookup_config(config: dict[str, object]) -> dict[str, object]:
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
    enabled_raw = config.get("experience_lookup", False)
    enabled = enabled_raw if isinstance(enabled_raw, bool) else False
    if not enabled:
        return {"enabled": False}

    min_q_raw = config.get("experience_min_q", 0.7)
    limit_raw = config.get("experience_limit", 3)

    validated = ExperienceLookupConfig(
        enabled=True,
        min_q=min_q_raw if isinstance(min_q_raw, (int, float)) else 0.7,
        limit=limit_raw if isinstance(limit_raw, int) else 3,
    )
    return validated.model_dump()


# ── Memory Node Injection ────────────────────────────────────────


def _make_memory_load_node(graph_config: ProjectManifest) -> CompilerNodeSpec:
    """Build a ``_memory_load`` platform node spec bound to ``brain_memory_read``.

    Passes ``include_facts`` / ``include_episodes`` / ``last_n`` /
    ``facts_limit`` from the depth tier. The tier's ``experiences_limit``
    is handled by the separate ``_memory_synapse_query`` node (BrainSynapse
    reads stay off this tool).
    """
    pipeline = graph_config.get("pipeline", {})
    depth = pipeline.get("memory_depth")
    retrieval_params = get_retrieval_params(depth)

    include_facts = retrieval_params.get("include_facts", True)
    include_episodes = retrieval_params.get("include_episodes", True)
    episodes_limit = retrieval_params.get("episodes_limit", 5)
    facts_limit = retrieval_params.get("facts_limit", 20)
    tool_cfg: dict[str, object] = {
        "include_facts": include_facts if isinstance(include_facts, bool) else True,
        "include_episodes": include_episodes if isinstance(include_episodes, bool) else True,
        "last_n": episodes_limit if type(episodes_limit) is int else 5,
        "facts_limit": facts_limit if type(facts_limit) is int else 20,
    }

    mem_cfg = NodeConfig(
        state_output_key="memory",
        tool_config=tool_cfg,
    )

    return {
        "name": "_memory_load",
        "type": "tool",
        "tool_binding": "brain_memory_read",
        "config": mem_cfg.as_manifest_dict(),
    }


def resolve_synapse_lookup_enabled(graph_config: ProjectManifest) -> bool:
    """Merge router rollout gate with per-graph ``pipeline.synapse_lookup``."""
    from contextunity.router.core.config import get_core_config

    pipeline = _resolve_pipeline_config(graph_config)
    if pipeline.synapse_lookup is not None and pipeline.synapse_lookup.enabled is not None:
        return pipeline.synapse_lookup.enabled
    return get_core_config().memory.synapse_lookup.enabled


def _resolve_pipeline_config(graph_config: ProjectManifest) -> GraphPipelineConfig:
    raw_pipeline = graph_config.get("pipeline", {})
    return (
        GraphPipelineConfig.model_validate(raw_pipeline)
        if is_object_dict(raw_pipeline)
        else GraphPipelineConfig()
    )


def _node_requests_synapse_lookup(node_spec: CompilerNodeSpec) -> bool:
    raw_config = node_spec.get("config", {})
    node_config = raw_config if is_object_dict(raw_config) else {}
    enabled = node_config.get("experience_lookup", False)
    return enabled is True


def _pipeline_depth(pipeline: dict[str, object]) -> str | None:
    depth = pipeline.get("memory_depth")
    return depth if isinstance(depth, str) else None


def graph_requires_synapse_lookup(
    nodes: list[CompilerNodeSpec], graph_config: ProjectManifest
) -> bool:
    """Whether the manifest requests any BrainSynapse lookup injection."""
    raw_pipeline = graph_config.get("pipeline", {})
    if is_object_dict(raw_pipeline) and raw_pipeline.get("memory"):
        retrieval_params = get_retrieval_params(_pipeline_depth(raw_pipeline))
        if retrieval_params.get("include_experiences") is True:
            return True
    return any(_node_requests_synapse_lookup(node_spec) for node_spec in nodes)


def _make_memory_synapse_query_node(graph_config: ProjectManifest) -> CompilerNodeSpec:
    """Build the ``_memory_synapse_query`` node bound to ``brain_synapse_query``.

    Only injected for depth tiers with ``include_experiences: True``
    (``deep``/``research``) — the bounded ``experiences_limit`` for the tier
    becomes the query's ``limit``. Uses its own dedicated
    ``state_output_key`` (not ``"dynamic"``) since exactly one of these
    nodes ever runs per graph — no cross-node cache is needed here, unlike
    the per-node ``experience_lookup`` injection in ``inject_synapse_query_nodes``.
    """
    pipeline = _resolve_pipeline_config(graph_config)
    retrieval_params = get_retrieval_params(pipeline.memory_depth)
    limit = retrieval_params.get("experiences_limit", 10)

    query_cfg = NodeConfig(
        state_output_key="memory_synapses",
        tool_config={
            "limit": limit if type(limit) is int else 10,
            "min_q": pipeline.memory_synapse_min_q
            if pipeline.memory_synapse_min_q is not None
            else 0.7,
            "node_role": pipeline.memory_synapse_node_role,
            "action_type": pipeline.memory_synapse_action_type,
            "scope_path": pipeline.memory_synapse_scope_path,
        },
    )
    return {
        "name": "_memory_synapse_query",
        "type": "tool",
        "tool_binding": "brain_synapse_query",
        "config": query_cfg.as_manifest_dict(),
    }


def _make_memory_save_node() -> CompilerNodeSpec:
    """Create the _memory_save platform node spec.

    PII scanning is handled internally by the brain_memory_write
    executor via Zero — not exposed as a separate graph node.
    """
    save_cfg = NodeConfig(
        state_input_key="messages",
        tool_config={"pii_scan": True},
    )
    return {
        "name": "_memory_save",
        "type": "tool",
        "tool_binding": "brain_memory_write",
        "config": save_cfg.as_manifest_dict(),
    }


def inject_memory_nodes(
    nodes: list[CompilerNodeSpec],
    edges: list[CompilerEdgeSpec],
    graph_config: ProjectManifest,
    *,
    synapse_lookup_enabled: bool = False,
) -> tuple[list[CompilerNodeSpec], list[CompilerEdgeSpec]]:
    """Auto-inject memory nodes if pipeline.memory is true.

    Rewires edges:
        __start__ → first_node  →  __start__ → _memory_load → first_node
        last_node → __end__     →  last_node → _memory_save → __end__

    For depth tiers with ``include_experiences: True`` (``deep``/``research``),
    a ``_memory_synapse_query`` node is chained in between ``_memory_load``
    and ``first_node`` — BrainCell/episode reads (``_memory_load``) and
    BrainSynapse reads (``_memory_synapse_query``) stay on separate nodes and
    separate state keys (``memory`` vs. ``memory_synapses``) rather than one
    node conflating both.

    Args:
        nodes: Original node list (not modified in-place).
        edges: Original edge list (not modified in-place).
        graph_config: Graph-level config dict.

    Returns:
        (new_nodes, new_edges) — copies with injected memory nodes.
        If memory not enabled, returns originals unchanged.
    """
    pipeline = graph_config.get("pipeline", {})
    if not is_object_dict(pipeline) or not pipeline.get("memory"):
        return nodes, edges

    # Deep copy to avoid mutating originals
    new_nodes = copy.deepcopy(nodes)
    new_edges = copy.deepcopy(edges)

    # Create memory nodes. _make_memory_load_node raises ConfigurationError
    # for an invalid memory_depth before any Pydantic-based validation below
    # gets a chance to run, so both stay consistent about how a bad depth
    # tier is reported.
    load_node = _make_memory_load_node(graph_config)
    save_node = _make_memory_save_node()
    new_nodes.append(load_node)
    new_nodes.append(save_node)

    retrieval_params = get_retrieval_params(_pipeline_depth(pipeline))
    last_injected_load_name = "_memory_load"
    if retrieval_params.get("include_experiences") and synapse_lookup_enabled:
        synapse_node = _make_memory_synapse_query_node(graph_config)
        new_nodes.append(synapse_node)
        new_edges.append({"from_node": "_memory_load", "to_node": "_memory_synapse_query"})
        last_injected_load_name = "_memory_synapse_query"

    # Find and rewire __start__ → first_node edge
    for edge in new_edges:
        to_val = edge.get("to_node")
        if edge.get("from_node") == "__start__" and to_val:
            edge["to_node"] = "_memory_load"
            new_edges.append({"from_node": last_injected_load_name, "to_node": to_val})
            break

    # Find and rewire last_node → __end__ edge
    for edge in new_edges:
        from_val = edge.get("from_node")
        if edge.get("to_node") == "__end__" and from_val:
            if from_val == "_memory_load":
                continue
            edge["from_node"] = "_memory_save"
            new_edges.append({"from_node": from_val, "to_node": "_memory_save"})
            break

    return new_nodes, new_edges


# ── Synapse Query Injection ───────────────────────────────────────


def _synapse_query_node_name(node_name: str) -> str:
    return f"_{node_name}_synapse_query"


def _make_synapse_query_node(node_name: str, node_config: dict[str, object]) -> CompilerNodeSpec:
    """Build a ``_<node_name>_synapse_query`` node bound to ``brain_synapse_query``.

    ``state_output_key`` is pinned to ``"dynamic"`` (rather than the tool's
    default ``"final_output"``) so results — and the per-run query cache —
    land in the one state field every node in the run shares, instead of
    being overwritten by whichever node executes next.
    """
    lookup = build_experience_lookup_config(node_config)
    query_cfg = NodeConfig(
        state_output_key="dynamic",
        tool_config={
            "min_q": lookup.get("min_q", 0.7),
            "limit": lookup.get("limit", 3),
        },
    )
    return {
        "name": _synapse_query_node_name(node_name),
        "type": "tool",
        "tool_binding": "brain_synapse_query",
        "config": query_cfg.as_manifest_dict(),
    }


def inject_synapse_query_nodes(
    nodes: list[CompilerNodeSpec],
    edges: list[CompilerEdgeSpec],
    graph_config: ProjectManifest,
    *,
    synapse_lookup_enabled: bool = False,
) -> tuple[list[CompilerNodeSpec], list[CompilerEdgeSpec]]:
    """Auto-inject a Synapse-query node before every node with ``experience_lookup: true``.

    Rewires every edge or conditional target that targets such a node to instead target the
    injected ``_<node>_synapse_query`` node, then connects that node onward
    to the original target — the same rewiring shape ``inject_memory_nodes``
    uses for ``_memory_load``, applied per-node instead of once for the
    whole graph.

    Args:
        nodes: Original node list (not modified in-place).
        edges: Original edge list (not modified in-place).
        graph_config: Graph-level config dict (unused today, kept for
            signature parity with ``inject_memory_nodes``).

    Returns:
        (new_nodes, new_edges) — copies with injected query nodes. If no
        node requests ``experience_lookup``, returns the originals unchanged.
    """
    _ = graph_config
    if not synapse_lookup_enabled:
        return nodes, edges
    targets: list[tuple[str, dict[str, object]]] = []
    for node_spec in nodes:
        name = node_spec.get("name")
        if not isinstance(name, str):
            continue
        if _node_requests_synapse_lookup(node_spec):
            raw_config = node_spec.get("config", {})
            node_config = raw_config if is_object_dict(raw_config) else {}
            targets.append((name, dict(node_config)))

    if not targets:
        return nodes, edges

    new_nodes = copy.deepcopy(nodes)
    new_edges = copy.deepcopy(edges)

    for node_name, node_config in targets:
        query_name = _synapse_query_node_name(node_name)
        query_node = _make_synapse_query_node(node_name, node_config)
        new_nodes.append(query_node)

        rewired = False
        for edge in new_edges:
            if edge.get("to_node") == node_name and edge.get("from_node") != query_name:
                edge["to_node"] = query_name
                rewired = True
            cond_map = edge.get("condition_map")
            if cond_map:
                new_condition_map: dict[str, str] = {}
                condition_rewired = False
                for condition, target in cond_map.items():
                    if target == node_name:
                        new_condition_map[condition] = query_name
                        condition_rewired = True
                    else:
                        new_condition_map[condition] = target
                if condition_rewired:
                    edge["condition_map"] = new_condition_map
                    rewired = True
        if rewired:
            new_edges.append({"from_node": query_name, "to_node": node_name})
        else:
            raise ConfigurationError(
                message=f"experience_lookup node '{node_name}' has no incoming edge to rewire"
            )

    return new_nodes, new_edges


# ── Prompt Context Formatting ──────────────────────────────────────

_MAX_FACTS_IN_PROMPT = 10
_MAX_EPISODES_IN_PROMPT = 5
_MAX_SYNAPSES_IN_PROMPT = 10


def _format_facts(facts: object) -> str | None:
    if not is_object_dict(facts) or not facts:
        return None
    lines = [f"- {key}: {value}" for key, value in list(facts.items())[:_MAX_FACTS_IN_PROMPT]]
    return "Known facts about the user:\n" + "\n".join(lines)


def _format_episodes(episodes: object) -> str | None:
    if not is_object_list(episodes) or not episodes:
        return None
    lines: list[str] = []
    for episode in episodes[:_MAX_EPISODES_IN_PROMPT]:
        if not is_object_dict(episode):
            continue
        content = episode.get("content")
        if isinstance(content, str) and content:
            lines.append(f"- {content}")
    if not lines:
        return None
    return "Recent conversation episodes:\n" + "\n".join(lines)


def _format_synapses(synapses: object) -> str | None:
    if not is_object_list(synapses) or not synapses:
        return None
    lines: list[str] = []
    for synapse in synapses[:_MAX_SYNAPSES_IN_PROMPT]:
        if not is_object_dict(synapse):
            continue
        summary = synapse.get("context_summary")
        action_type = synapse.get("action_type")
        q_composite = synapse.get("q_composite")
        label = (
            str(summary) if isinstance(summary, str) and summary else str(action_type or "action")
        )
        if isinstance(q_composite, int | float):
            lines.append(f"- {label} (quality {q_composite:.2f})")
        else:
            lines.append(f"- {label}")
    if not lines:
        return None
    return "Relevant past experience (BrainSynapse):\n" + "\n".join(lines)


def format_memory_context_for_prompt(state: GraphState) -> str | None:
    """Build a bounded, labeled summary of injected memory for the system prompt.

    Reads every source this module can produce: BrainCell facts/episodes
    from ``_memory_load`` (``state["memory"]``), the depth-tier BrainSynapse
    query (``state["memory_synapses"]``), and the per-node
    ``experience_lookup`` query (``state["dynamic"]["synapses"]``) — kept in
    clearly labeled, separate sections rather than one blended blob, and
    capped at a fixed item count regardless of how many the underlying
    query actually fetched. Returns ``None`` when nothing was injected.
    """
    sections: list[str] = []

    memory = state.get("memory")
    if is_object_dict(memory):
        facts_section = _format_facts(memory.get("facts"))
        if facts_section:
            sections.append(facts_section)
        episodes_section = _format_episodes(memory.get("episodes"))
        if episodes_section:
            sections.append(episodes_section)

    memory_synapses = state.get("memory_synapses")
    synapses: object = memory_synapses.get("synapses") if is_object_dict(memory_synapses) else None
    if not is_object_list(synapses):
        synapses = read_state_input(state, "synapses")
    synapses_section = _format_synapses(synapses)
    if synapses_section:
        sections.append(synapses_section)

    return "\n\n".join(sections) if sections else None


__all__ = [
    "resolve_synapse_lookup_enabled",
    "inject_memory_nodes",
    "inject_synapse_query_nodes",
    "graph_requires_synapse_lookup",
    "format_memory_context_for_prompt",
    "get_retrieval_params",
    "build_experience_lookup_config",
    "AutoExtractGraphCompletionPipelineConfig",
    "AutoExtractPipelineConfig",
    "AutoExtractUserMessagePipelineConfig",
    "SynapseLookupPipelineConfig",
    "ExperienceLookupConfig",
    "GraphPipelineConfig",
    "DepthTier",
]
