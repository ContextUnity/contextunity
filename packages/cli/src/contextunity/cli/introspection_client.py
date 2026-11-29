"""CLI gRPC client for router ``IntrospectRegistrations``.

Shared types live in ``contextunity.router.service.introspection_contract``:
router owns the RPC contract; this module is the CLI **client** side (fetch + L2→L4 parse).
Other clients should import the same TypedDicts and may reuse or mirror ``parse_*``.

* **L2 in** — JSON wire from router (edge key ``from``).
* **L4 out** — ``IntrospectionProjectWire`` after ``parse_introspection_project`` (edge ``from_``).
"""

from __future__ import annotations

from collections.abc import Mapping

from contextunity.core.tokens import ContextToken
from contextunity.core.types import is_json_dict, is_object_dict, is_object_list
from contextunity.router.service.introspection_contract import (
    IntrospectionGraphEdgeJsonWire,
    IntrospectionGraphEdgeWire,
    IntrospectionGraphJsonWire,
    IntrospectionGraphNodeWire,
    IntrospectionGraphWire,
    IntrospectionPolicyWire,
    IntrospectionProjectJsonWire,
    IntrospectionProjectWire,
    IntrospectionServiceWire,
    IntrospectionToolWire,
)

# CLI/TUI aliases (historical names)
ServiceRegistration = IntrospectionServiceWire
ToolRegistration = IntrospectionToolWire
GraphNodeRegistration = IntrospectionGraphNodeWire
GraphEdgeRegistration = IntrospectionGraphEdgeWire
GraphRegistration = IntrospectionGraphWire
PolicyRegistration = IntrospectionPolicyWire
ProjectRegistration = IntrospectionProjectWire


def _string_dict(value: object) -> dict[str, str]:
    if not is_object_dict(value):
        return {}
    out: dict[str, str] = {}
    for key, raw in value.items():
        if isinstance(raw, str):
            out[key] = raw
    return out


def _string_list(value: object) -> list[str]:
    if not is_object_list(value):
        return []
    return [item for item in value if isinstance(item, str)]


def _parse_graph_edge(raw: Mapping[str, object]) -> IntrospectionGraphEdgeWire:
    edge: IntrospectionGraphEdgeWire = {}
    from_value = raw.get("from")
    if isinstance(from_value, str):
        edge["from_"] = from_value
    to_value = raw.get("to")
    if isinstance(to_value, str):
        edge["to"] = to_value
    condition_key = raw.get("condition_key")
    if isinstance(condition_key, str):
        edge["condition_key"] = condition_key
    condition_map = _string_dict(raw.get("condition_map"))
    if condition_map:
        edge["condition_map"] = condition_map
    return edge


def _parse_graph_node(raw: Mapping[str, object]) -> IntrospectionGraphNodeWire:
    node: IntrospectionGraphNodeWire = {}
    for field in ("name", "type", "model"):
        field_value = raw.get(field)
        if isinstance(field_value, str):
            node[field] = field_value
    pii_masking = raw.get("pii_masking")
    if isinstance(pii_masking, bool):
        node["pii_masking"] = pii_masking
    binding = raw.get("tool_binding")
    if isinstance(binding, str):
        node["tool_binding"] = binding
    elif is_object_list(binding):
        node["tool_binding"] = _string_list(binding)
    tools = raw.get("tools")
    if is_object_list(tools):
        parsed_tools = _string_list(tools)
        if parsed_tools:
            node["tools"] = parsed_tools
    return node


def parse_introspection_project(raw: Mapping[str, object]) -> IntrospectionProjectWire:
    """Narrow one project wire dict (L2 JSON) into typed view for CLI/TUI."""
    result: IntrospectionProjectWire = {}

    project_id = raw.get("project_id")
    if isinstance(project_id, str) and project_id:
        result["project_id"] = project_id

    services_raw = raw.get("services")
    if is_object_dict(services_raw):
        services: dict[str, IntrospectionServiceWire] = {}
        for service_name, service_payload in services_raw.items():
            if not is_object_dict(service_payload):
                continue
            enabled = service_payload.get("enabled")
            service_entry: IntrospectionServiceWire = {}
            if isinstance(enabled, bool):
                service_entry["enabled"] = enabled
            services[service_name] = service_entry
        if services:
            result["services"] = services

    tools_raw = raw.get("tools")
    if is_object_list(tools_raw):
        tools: list[IntrospectionToolWire] = []
        for tool_entry in tools_raw:
            if is_object_dict(tool_entry):
                tool: IntrospectionToolWire = {}
                tool_name = tool_entry.get("name")
                if isinstance(tool_name, str):
                    tool["name"] = tool_name
                tool_type = tool_entry.get("type")
                if isinstance(tool_type, str):
                    tool["type"] = tool_type
                tools.append(tool)
            elif isinstance(tool_entry, str):
                tools.append({"name": tool_entry, "type": "federated"})
        if tools:
            result["tools"] = tools

    graphs_raw = raw.get("graphs")
    if is_object_dict(graphs_raw):
        graphs: dict[str, IntrospectionGraphWire] = {}
        for graph_name, graph_obj in graphs_raw.items():
            if not is_object_dict(graph_obj):
                continue
            graph: IntrospectionGraphWire = {}
            graph_name_field = graph_obj.get("name")
            if isinstance(graph_name_field, str):
                graph["name"] = graph_name_field
            else:
                graph["name"] = graph_name

            is_default = graph_obj.get("default")
            if isinstance(is_default, bool):
                graph["default"] = is_default
            source = graph_obj.get("source")
            if isinstance(source, str):
                graph["source"] = source

            nodes_raw = graph_obj.get("nodes")
            if is_object_list(nodes_raw):
                nodes = [_parse_graph_node(node) for node in nodes_raw if is_object_dict(node)]
                if nodes:
                    graph["nodes"] = nodes

            edges_raw = graph_obj.get("edges")
            if is_object_list(edges_raw):
                edges = [_parse_graph_edge(edge) for edge in edges_raw if is_object_dict(edge)]
                if edges:
                    graph["edges"] = edges

            graphs[graph_name] = graph
        if graphs:
            result["graphs"] = graphs

    policy_raw = raw.get("policy")
    if is_object_dict(policy_raw):
        policy: IntrospectionPolicyWire = {}
        default_llm = policy_raw.get("default_llm")
        if isinstance(default_llm, str):
            policy["default_llm"] = default_llm
        fallback_llms = _string_list(policy_raw.get("fallback_llms"))
        if fallback_llms:
            policy["fallback_llms"] = fallback_llms
        default_embeddings = policy_raw.get("default_embeddings")
        if isinstance(default_embeddings, str):
            policy["default_embeddings"] = default_embeddings
        if policy:
            result["policy"] = policy

    return result


def extract_introspection_projects(payload: Mapping[str, object]) -> list[IntrospectionProjectWire]:
    """Extract projects from introspection response payload."""
    projects_raw = payload.get("projects")
    if not is_object_list(projects_raw):
        return []

    out: list[IntrospectionProjectWire] = []
    for project_entry in projects_raw:
        if not is_object_dict(project_entry):
            continue
        normalized = parse_introspection_project(project_entry)
        project_id = normalized.get("project_id")
        if isinstance(project_id, str) and project_id:
            out.append(normalized)
    return out


def fetch_introspection_registrations(
    *,
    router_url: str,
    token: str | ContextToken,
    project_id: str | None = None,
    timeout_s: float = 3,
) -> list[IntrospectionProjectWire]:
    """Call ``IntrospectRegistrations`` and return parsed project contracts."""
    from contextunity.core import router_pb2_grpc
    from contextunity.core.contextunit_pb2 import ContextUnit
    from contextunity.core.grpc_utils import create_channel_sync
    from contextunity.core.signing import get_signing_backend
    from contextunity.core.token_utils import create_grpc_metadata_with_token
    from contextunity.core.tokens import PlatformBound
    from google.protobuf import struct_pb2

    backend_project_id = (
        "platform"
        if isinstance(token, ContextToken) and isinstance(token.project_binding, PlatformBound)
        else project_id or "cli-introspect"
    )
    backend = get_signing_backend(project_id=backend_project_id)
    metadata = create_grpc_metadata_with_token(token, backend=backend)

    payload = struct_pb2.Struct()
    if project_id:
        payload["project_id"] = project_id

    unit = ContextUnit(payload=payload)
    channel = create_channel_sync(router_url)
    try:
        stub = router_pb2_grpc.RouterServiceStub(channel)
        response = stub.IntrospectRegistrations(unit, metadata=metadata, timeout=timeout_s)
        from google.protobuf.json_format import MessageToDict

        result_raw = MessageToDict(response.payload)
    finally:
        channel.close()

    if not is_json_dict(result_raw):
        return []
    return extract_introspection_projects(result_raw)


extract_project_registrations = extract_introspection_projects
normalize_project_registration = parse_introspection_project

__all__ = [
    "GraphEdgeRegistration",
    "GraphNodeRegistration",
    "GraphRegistration",
    "IntrospectionGraphEdgeJsonWire",
    "IntrospectionGraphJsonWire",
    "IntrospectionProjectJsonWire",
    "IntrospectionProjectWire",
    "PolicyRegistration",
    "ProjectRegistration",
    "ServiceRegistration",
    "ToolRegistration",
    "extract_introspection_projects",
    "extract_project_registrations",
    "fetch_introspection_registrations",
    "normalize_project_registration",
    "parse_introspection_project",
]
