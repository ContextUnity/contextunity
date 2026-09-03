"""Memory and Synapse graph-node injection."""

from __future__ import annotations

import copy

from contextunity.core.exceptions import ConfigurationError
from contextunity.core.types import is_object_dict

from contextunity.router.cortex.compiler.memory_injection.config import (
    build_synapse_lookup_config,
    get_retrieval_params,
    resolve_graph_memory_settings,
)
from contextunity.router.cortex.compiler.node_config import NodeConfig
from contextunity.router.cortex.compiler.types import (
    CompilerEdgeSpec,
    CompilerNodeSpec,
    ProjectManifest,
)


def _make_memory_load_node(graph_config: ProjectManifest) -> CompilerNodeSpec:
    """Build a ``_memory_load`` platform node spec bound to ``brain_memory_read``.

    Passes ``include_facts`` / ``include_conversation_history`` / ``last_n`` /
    ``facts_limit`` / ``search_depth`` / ``scope_path`` from the resolved
    depth tier. The tier's ``synapses_limit`` is handled by the separate
    ``_memory_synapse_query`` node (BrainSynapse reads stay off this tool).

    ``scope_path`` here is only the BrainCell/fact filter
    (``settings.scope_path`` / public ``config.memory.scope_path``).
    ``memory_synapse_scope_path`` / public ``synapse_scope_path`` must
    never be applied to this node — those filter only
    ``_memory_synapse_query``.
    """
    settings = resolve_graph_memory_settings(graph_config)
    retrieval_params = get_retrieval_params(settings.depth)

    include_facts = retrieval_params.get("include_facts", True)
    include_conversation_history = retrieval_params.get("include_conversation_history", True)
    conversation_records_limit = retrieval_params.get("conversation_records_limit", 5)
    facts_limit = retrieval_params.get("facts_limit", 20)
    # BrainCell/fact scope only — never fall back to synapse_scope_path.
    scope_path = settings.scope_path
    tool_cfg: dict[str, object] = {
        "include_facts": include_facts if isinstance(include_facts, bool) else True,
        "include_conversation_history": include_conversation_history
        if isinstance(include_conversation_history, bool)
        else True,
        "last_n": conversation_records_limit if type(conversation_records_limit) is int else 5,
        "facts_limit": facts_limit if type(facts_limit) is int else 20,
        "search_depth": settings.depth,
    }
    if scope_path:
        tool_cfg["scope_path"] = scope_path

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
    """Merge router rollout gate with per-graph synapse_lookup override."""
    from contextunity.router.core.config import get_core_config

    settings = resolve_graph_memory_settings(graph_config)
    if settings.synapse_lookup is not None and settings.synapse_lookup.enabled is not None:
        return settings.synapse_lookup.enabled
    return get_core_config().memory.synapse_lookup.enabled


def _node_requests_synapse_lookup(node_spec: CompilerNodeSpec) -> bool:
    raw_config = node_spec.get("config", {})
    node_config = raw_config if is_object_dict(raw_config) else {}
    enabled = node_config.get("synapse_lookup", False)
    return enabled is True


def graph_requires_synapse_lookup(
    nodes: list[CompilerNodeSpec], graph_config: ProjectManifest
) -> bool:
    """Whether the manifest requests any BrainSynapse lookup injection."""
    settings = resolve_graph_memory_settings(graph_config)
    if settings.inject:
        retrieval_params = get_retrieval_params(settings.depth)
        if retrieval_params.get("include_synapses") is True:
            return True
    return any(_node_requests_synapse_lookup(node_spec) for node_spec in nodes)


def _make_memory_synapse_query_node(graph_config: ProjectManifest) -> CompilerNodeSpec:
    """Build the ``_memory_synapse_query`` node bound to ``brain_synapse_query``.

    Only injected for depth tiers with ``include_synapses: True``
    (``deep``/``research``) — the bounded ``synapses_limit`` for the tier
    becomes the query's ``limit``. Uses its own dedicated
    ``state_output_key`` (not ``"dynamic"``) since exactly one of these
    nodes ever runs per graph — no cross-node cache is needed here, unlike
    the per-node ``synapse_lookup`` injection in ``inject_synapse_query_nodes``.
    """
    settings = resolve_graph_memory_settings(graph_config)
    retrieval_params = get_retrieval_params(settings.depth)
    limit = retrieval_params.get("synapses_limit", 10)

    query_cfg = NodeConfig(
        state_output_key="memory_synapses",
        tool_config={
            "limit": limit if type(limit) is int else 10,
            "min_q": settings.synapse_min_q if settings.synapse_min_q is not None else 0.7,
            "node_role": settings.synapse_node_role,
            "action_type": settings.synapse_action_type,
            "scope_path": settings.synapse_scope_path,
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

    The compiler emits no PII-specific configuration and imposes no PII policy.
    """
    save_cfg = NodeConfig(state_input_key="messages")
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
    """Auto-inject memory nodes when ``config.memory.inject`` is true.

    Public contract is ``config.memory.inject`` / ``depth`` only (v1alpha8).

    Rewires edges:
        __start__ → first_node  →  __start__ → _memory_load → first_node
        last_node → __end__     →  last_node → _memory_save → __end__

    For depth tiers with ``include_synapses: True`` (``deep``/``research``),
    a ``_memory_synapse_query`` node is chained in between ``_memory_load``
    and ``first_node`` — BrainCell/conversation_record reads (``_memory_load``) and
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
    settings = resolve_graph_memory_settings(graph_config)
    if not settings.inject:
        return nodes, edges

    # Deep copy to avoid mutating originals
    new_nodes = copy.deepcopy(nodes)
    new_edges = copy.deepcopy(edges)

    # Create memory nodes. _make_memory_load_node raises ConfigurationError
    # for an invalid depth before any Pydantic-based validation below
    # gets a chance to run, so both stay consistent about how a bad depth
    # tier is reported.
    load_node = _make_memory_load_node(graph_config)
    save_node = _make_memory_save_node()
    new_nodes.append(load_node)
    new_nodes.append(save_node)

    retrieval_params = get_retrieval_params(settings.depth)
    last_injected_load_name = "_memory_load"
    if retrieval_params.get("include_synapses") and synapse_lookup_enabled:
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
    lookup = build_synapse_lookup_config(node_config)
    tool_config: dict[str, object] = {
        "min_q": lookup.get("min_q", 0.7),
        "limit": lookup.get("limit", 3),
    }
    for filter_name in ("action_type", "agent_id", "node_role", "status", "scope_path"):
        filter_value = lookup.get(filter_name)
        if filter_value is not None:
            tool_config[filter_name] = filter_value
    query_cfg = NodeConfig(state_output_key="dynamic", tool_config=tool_config)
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
    """Auto-inject a Synapse-query node before every node with ``synapse_lookup: true``.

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
        node requests ``synapse_lookup``, returns the originals unchanged.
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
                message=f"synapse_lookup node '{node_name}' has no incoming edge to rewire"
            )

    return new_nodes, new_edges
