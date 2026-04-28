"""Topology helpers for graph compilation."""

from __future__ import annotations

from contextunity.core.manifest.helpers import parse_tool_ref

# Backward-compatible alias — compiler internals use this name.
parse_binding = parse_tool_ref


def normalize_tool_ref(ref: str) -> str:
    kind, name = parse_tool_ref(ref)
    return name if kind in {"federated", "platform"} else ref


def auto_complete_entry_exit_edges(nodes: list[dict], edges: list[dict]) -> list[dict]:
    """Auto-inject __start__/__end__ edges for local graphs when omitted."""
    if not nodes:
        return edges
    updated_edges = [dict(edge) for edge in edges]
    node_names = [str(node.get("name")) for node in nodes if node.get("name")]
    if not node_names:
        return updated_edges

    has_start = any(edge.get("from") == "__start__" for edge in updated_edges)
    if not has_start:
        updated_edges.insert(0, {"from": "__start__", "to": node_names[0]})

    has_end = any(edge.get("to") == "__end__" for edge in updated_edges)
    if has_end:
        return updated_edges

    outgoing: set[str] = set()
    for edge in updated_edges:
        from_node = edge.get("from")
        if isinstance(from_node, str):
            outgoing.add(from_node)

    terminals = [name for name in node_names if name not in outgoing]
    if not terminals:
        terminals = [node_names[-1]]
    for terminal in terminals:
        updated_edges.append({"from": terminal, "to": "__end__"})
    return updated_edges


def analyze_topology(edges: list[dict]) -> tuple[set[str], set[str]]:
    """Return entry nodes and nodes whose conditional edges require JSON."""
    entry_nodes: set[str] = set()
    json_required_nodes: set[str] = set()
    for edge in edges:
        if edge.get("from") == "__start__":
            target = edge.get("to")
            if isinstance(target, str):
                entry_nodes.add(target)
        if edge.get("condition_key"):
            source = edge.get("from")
            if isinstance(source, str) and source != "__start__":
                json_required_nodes.add(source)
    return entry_nodes, json_required_nodes


__all__ = [
    "analyze_topology",
    "auto_complete_entry_exit_edges",
    "normalize_tool_ref",
    "parse_binding",
    "parse_tool_ref",
]
