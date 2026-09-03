"""Directed provenance graph builder for the Forge dashboard."""

from __future__ import annotations

from contextunity.core.narrowing import (
    as_str,
    as_str_list,
    json_dict_list_as_json,
    str_list_as_json,
)
from contextunity.core.types import JsonDict

__all__ = ["build_agent_hierarchy"]


def build_agent_hierarchy(events: list[JsonDict]) -> JsonDict:
    """Build a deduplicated directed provenance graph from canonical trace fields."""
    nodes: list[JsonDict] = []
    node_ids: set[str] = set()
    edges: list[tuple[str, str]] = []
    edge_ids: set[tuple[str, str]] = set()

    def add_node(agent_id: str) -> None:
        if agent_id in node_ids:
            return
        node_ids.add(agent_id)
        nodes.append(
            {
                "id": agent_id,
                "label": agent_id.replace(":", " ").title(),
                "type": agent_id.split(":", 1)[0],
            }
        )

    for event in events:
        agent_ids = as_str_list(event.get("provenance"))
        if not agent_ids:
            fallback_agent_id = as_str(event.get("agent_id"))
            agent_ids = [fallback_agent_id] if fallback_agent_id else []
        for agent_id in agent_ids:
            add_node(agent_id)
        for parent_id, child_id in zip(agent_ids, agent_ids[1:], strict=False):
            edge_id = (parent_id, child_id)
            if parent_id == child_id or edge_id in edge_ids:
                continue
            edge_ids.add(edge_id)
            edges.append(edge_id)

    children = {child_id for _, child_id in edges}
    roots = [as_str(node["id"]) for node in nodes if as_str(node["id"]) not in children]
    edge_rows: list[JsonDict] = [{"from": parent, "to": child} for parent, child in edges]
    return {
        "roots": str_list_as_json(roots),
        "nodes": json_dict_list_as_json(nodes),
        "edges": json_dict_list_as_json(edge_rows),
    }
