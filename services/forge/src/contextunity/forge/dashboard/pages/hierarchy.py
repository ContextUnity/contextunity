"""Agent hierarchy tree builder (ported from Django view agents.py)."""

from __future__ import annotations

from contextunity.core.narrowing import as_json_dict, as_str, json_dict_list_as_json
from contextunity.core.types import JsonDict

__all__ = ["build_agent_hierarchy"]


def build_agent_hierarchy(events: list[JsonDict]) -> JsonDict:
    """Build agent hierarchy tree from trace records."""
    nodes: dict[str, JsonDict] = {}
    edges: list[tuple[str, str]] = []

    for event in events:
        metadata = as_json_dict(event.get("metadata"))
        provenance = metadata.get("provenance")

        if not isinstance(provenance, list):
            agent_id = as_str(event.get("agent_id"))
            if agent_id and agent_id not in nodes:
                nodes[agent_id] = {
                    "id": agent_id,
                    "label": agent_id.replace(":", " ").title(),
                    "type": (
                        agent_id.split(":")[0]
                        if ":" in agent_id
                        else as_str(event.get("tenant_id"), default="agent")
                    ),
                    "children": [],
                }
            continue

        agent_ids: list[str] = []
        for prov in provenance:
            prov_str = prov if isinstance(prov, str) else as_str(prov)
            parts = prov_str.split(":")
            if len(parts) >= 2:
                service = parts[0]
                agent_part = parts[1]
                if len(parts) >= 3 and parts[1] == "subagent":
                    aid = f"{service}:{parts[1]}:{parts[2]}"
                else:
                    aid = f"{service}:{agent_part}"
                agent_ids.append(aid)

        for i in range(len(agent_ids) - 1):
            parent_id = agent_ids[i]
            child_id = agent_ids[i + 1]

            if parent_id not in nodes:
                nodes[parent_id] = {
                    "id": parent_id,
                    "label": parent_id.replace(":", " ").title(),
                    "type": parent_id.split(":")[0],
                    "children": [],
                }
            if child_id not in nodes:
                nodes[child_id] = {
                    "id": child_id,
                    "label": child_id.replace(":", " ").title(),
                    "type": child_id.split(":")[0],
                    "children": [],
                }

            edge_key = (parent_id, child_id)
            if edge_key not in edges:
                edges.append(edge_key)
                parent_children = nodes[parent_id].get("children")
                if isinstance(parent_children, list):
                    parent_children.append(child_id)

    all_children: set[str] = set()
    for node in nodes.values():
        children = node.get("children")
        if isinstance(children, list):
            for child in children:
                if isinstance(child, str):
                    all_children.add(child)

    root_nodes = [nid for nid in nodes if nid not in all_children]

    def build_tree(node_id: str) -> JsonDict:
        node = nodes[node_id]
        children_raw = node.get("children")
        child_ids: list[str] = []
        if isinstance(children_raw, list):
            for child in children_raw:
                if isinstance(child, str):
                    child_ids.append(child)
        return {
            "id": node["id"],
            "label": node["label"],
            "type": node["type"],
            "children": [build_tree(child_id) for child_id in child_ids],
        }

    tree = [build_tree(root_id) for root_id in root_nodes]
    edge_rows: list[JsonDict] = [
        {"from": parent, "to": child} for parent, child in edges
    ]
    return {
        "tree": json_dict_list_as_json(tree),
        "nodes": json_dict_list_as_json(list(nodes.values())),
        "edges": json_dict_list_as_json(edge_rows),
    }
