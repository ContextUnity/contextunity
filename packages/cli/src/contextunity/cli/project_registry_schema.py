"""Reusable contracts for Router project registration introspection payloads."""

from __future__ import annotations

from typing import Mapping, TypedDict


class ServiceRegistration(TypedDict, total=False):
    """Service toggles exposed by Router introspection."""

    enabled: bool


class ToolRegistration(TypedDict, total=False):
    """Tool entry exposed by Router introspection."""

    name: str
    type: str


class GraphNodeRegistration(TypedDict, total=False):
    """Graph node entry exposed by Router introspection."""

    name: str
    type: str
    model: str
    pii_masking: bool
    tool_binding: str | list[str]


class GraphEdgeRegistration(TypedDict, total=False):
    """Graph edge entry exposed by Router introspection."""

    from_: str
    to: str
    condition_key: str
    condition_map: dict[str, str]


class GraphRegistration(TypedDict, total=False):
    """Graph registration entry exposed by Router introspection."""

    default: bool
    source: str
    nodes: list[GraphNodeRegistration]
    edges: list[GraphEdgeRegistration]


class PolicyRegistration(TypedDict, total=False):
    """Policy section exposed by Router introspection."""

    default_ai_model: str
    fallback_ai_models: list[str]
    langfuse_tracing: bool


class ProjectRegistration(TypedDict, total=False):
    """Top-level project registration payload for CLI/TUI consumers."""

    project_id: str
    services: dict[str, ServiceRegistration]
    tools: list[ToolRegistration]
    graphs: dict[str, GraphRegistration]
    policy: PolicyRegistration


def _string_dict(value: object) -> dict[str, str]:
    if not isinstance(value, Mapping):
        return {}
    out: dict[str, str] = {}
    for key, raw in value.items():
        if not isinstance(key, str):
            continue
        if isinstance(raw, str):
            out[key] = raw
    return out


def _string_list(value: object) -> list[str]:
    if not isinstance(value, list):
        return []
    return [item for item in value if isinstance(item, str)]


def normalize_project_registration(raw: Mapping[str, object]) -> ProjectRegistration:
    """Normalize one raw project payload into a typed reusable contract."""
    result: ProjectRegistration = {}

    project_id = raw.get("project_id")
    if isinstance(project_id, str) and project_id:
        result["project_id"] = project_id

    services_obj = raw.get("services")
    if isinstance(services_obj, Mapping):
        services: dict[str, ServiceRegistration] = {}
        for service_name, service_payload in services_obj.items():
            if not isinstance(service_name, str) or not isinstance(service_payload, Mapping):
                continue
            enabled = service_payload.get("enabled")
            service_entry: ServiceRegistration = {}
            if isinstance(enabled, bool):
                service_entry["enabled"] = enabled
            services[service_name] = service_entry
        if services:
            result["services"] = services

    tools_obj = raw.get("tools")
    if isinstance(tools_obj, list):
        tools: list[ToolRegistration] = []
        for tool_obj in tools_obj:
            if not isinstance(tool_obj, Mapping):
                continue
            tool: ToolRegistration = {}
            tool_name = tool_obj.get("name")
            if isinstance(tool_name, str):
                tool["name"] = tool_name
            tool_type = tool_obj.get("type")
            if isinstance(tool_type, str):
                tool["type"] = tool_type
            tools.append(tool)
        if tools:
            result["tools"] = tools

    graphs_obj = raw.get("graphs")
    if isinstance(graphs_obj, Mapping):
        graphs: dict[str, GraphRegistration] = {}
        for graph_name, graph_obj in graphs_obj.items():
            if not isinstance(graph_name, str) or not isinstance(graph_obj, Mapping):
                continue
            graph: GraphRegistration = {}

            is_default = graph_obj.get("default")
            if isinstance(is_default, bool):
                graph["default"] = is_default
            source = graph_obj.get("source")
            if isinstance(source, str):
                graph["source"] = source

            nodes_obj = graph_obj.get("nodes")
            if isinstance(nodes_obj, list):
                nodes: list[GraphNodeRegistration] = []
                for node_obj in nodes_obj:
                    if not isinstance(node_obj, Mapping):
                        continue
                    node: GraphNodeRegistration = {}
                    for field in ("name", "type", "model"):
                        field_value = node_obj.get(field)
                        if isinstance(field_value, str):
                            node[field] = field_value
                    pii_masking = node_obj.get("pii_masking")
                    if isinstance(pii_masking, bool):
                        node["pii_masking"] = pii_masking
                    binding = node_obj.get("tool_binding")
                    if isinstance(binding, str):
                        node["tool_binding"] = binding
                    elif isinstance(binding, list):
                        node["tool_binding"] = _string_list(binding)
                    nodes.append(node)
                if nodes:
                    graph["nodes"] = nodes

            edges_obj = graph_obj.get("edges")
            if isinstance(edges_obj, list):
                edges: list[GraphEdgeRegistration] = []
                for edge_obj in edges_obj:
                    if not isinstance(edge_obj, Mapping):
                        continue
                    edge: GraphEdgeRegistration = {}
                    from_value = edge_obj.get("from")
                    if isinstance(from_value, str):
                        edge["from_"] = from_value
                    to_value = edge_obj.get("to")
                    if isinstance(to_value, str):
                        edge["to"] = to_value
                    condition_key = edge_obj.get("condition_key")
                    if isinstance(condition_key, str):
                        edge["condition_key"] = condition_key
                    condition_map = edge_obj.get("condition_map")
                    mapped = _string_dict(condition_map)
                    if mapped:
                        edge["condition_map"] = mapped
                    edges.append(edge)
                if edges:
                    graph["edges"] = edges

            graphs[graph_name] = graph
        if graphs:
            result["graphs"] = graphs

    policy_obj = raw.get("policy")
    if isinstance(policy_obj, Mapping):
        policy: PolicyRegistration = {}
        default_model = policy_obj.get("default_ai_model")
        if isinstance(default_model, str):
            policy["default_ai_model"] = default_model
        fallback_models = _string_list(policy_obj.get("fallback_ai_models"))
        if fallback_models:
            policy["fallback_ai_models"] = fallback_models
        tracing = policy_obj.get("langfuse_tracing")
        if isinstance(tracing, bool):
            policy["langfuse_tracing"] = tracing
        if policy:
            result["policy"] = policy

    return result


def extract_project_registrations(payload: Mapping[str, object]) -> list[ProjectRegistration]:
    """Extract and normalize project registrations from introspection payload."""
    projects = payload.get("projects")
    if not isinstance(projects, list):
        return []

    out: list[ProjectRegistration] = []
    for project_obj in projects:
        if not isinstance(project_obj, Mapping):
            continue
        normalized = normalize_project_registration(project_obj)
        project_id = normalized.get("project_id")
        if isinstance(project_id, str) and project_id:
            out.append(normalized)
    return out
