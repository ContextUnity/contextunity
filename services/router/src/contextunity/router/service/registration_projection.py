"""L4 projection from RouterRegistrationBundle wire dict to RegisteredProjectConfig."""

from __future__ import annotations

from contextunity.core.exceptions import ConfigurationError
from contextunity.core.manifest.tenants import parse_allowed_tenants_field
from contextunity.core.sdk.payload import get_json_dict
from contextunity.core.types import (
    ContextUnitPayload,
    JsonDict,
    is_json_dict,
)

from contextunity.router.cortex.compiler.types import (
    CompilerNodeSpec,
    coerce_compiler_node_spec,
)
from contextunity.router.cortex.types import (
    RegisteredGraphMap,
    RegisteredProjectConfig,
    RegisteredToolEntry,
)
from contextunity.router.modules.observability.run_evidence import EvidenceHash
from contextunity.router.service.registration_tools import registered_federated_tool_entries

_REGISTRATION_HASH_FIELD = "__registration_hash"


def _validated_registration_hash(value: object) -> str | None:
    if value is None:
        return None
    if not isinstance(value, str):
        raise ConfigurationError(message="Registration hash must be a SHA-256 digest")
    try:
        return EvidenceHash(value).value
    except ValueError as exc:
        raise ConfigurationError(message="Registration hash must be a SHA-256 digest") from exc


def _tool_dict_to_registered(raw: JsonDict) -> RegisteredToolEntry | None:
    name = raw.get("name")
    if not isinstance(name, str) or not name:
        return None
    entry: RegisteredToolEntry = {"name": name}
    tool_type = raw.get("type")
    if isinstance(tool_type, str):
        entry["type"] = tool_type
    description = raw.get("description")
    if isinstance(description, str):
        entry["description"] = description
    config = raw.get("config")
    if is_json_dict(config):
        entry["config"] = config
    return entry


def tools_from_graph_federated_tools(
    bundle: ContextUnitPayload, *, project_id: str
) -> list[RegisteredToolEntry]:
    """Project graph-scoped federated tool metadata into registered tool entries."""
    result: list[RegisteredToolEntry] = []
    for index, raw in enumerate(registered_federated_tool_entries(bundle, project_id=project_id)):
        if not is_json_dict(raw):
            raise ConfigurationError(message=f"Tool entry at index {index} must be JSON object")
        entry = _tool_dict_to_registered(raw)
        if entry is None:
            raise ConfigurationError(message=f"Tool entry at index {index} missing non-empty name")
        result.append(entry)
    return result


def _graph_map_from_json(graph_map: JsonDict) -> RegisteredGraphMap:
    result: RegisteredGraphMap = {}
    for key, value in graph_map.items():
        if not is_json_dict(value):
            raise ConfigurationError(message=f"Graph entry '{key}' must be JSON object")
        result[key] = value
    return result


def nodes_from_graph_map(graph_map: JsonDict) -> list[CompilerNodeSpec]:
    """Merge denormalized ``nodes[]`` from all graph entries in the bundle."""
    all_nodes: list[CompilerNodeSpec] = []
    for graph_key, raw_entry in graph_map.items():
        if not is_json_dict(raw_entry):
            raise ConfigurationError(message=f"Graph entry '{graph_key}' must be JSON object")
        entry_nodes = raw_entry.get("nodes")
        if not isinstance(entry_nodes, list):
            continue
        for node in entry_nodes:
            if not is_json_dict(node):
                raise ConfigurationError(
                    message=f"Graph entry '{graph_key}' contains a non-object node"
                )
            node_with_key = dict(node)
            if "graph_key" not in node_with_key:
                node_with_key["graph_key"] = graph_key
            all_nodes.append(coerce_compiler_node_spec(node_with_key))
    return all_nodes


def registered_project_config_from_bundle(
    bundle: ContextUnitPayload,
    graph_map: JsonDict,
    *,
    registration_hash: str | None = None,
) -> RegisteredProjectConfig:
    """Project ``RegisterManifest`` bundle fields into the runtime store shape."""
    config: RegisteredProjectConfig = {}
    project_id_raw = bundle.get("project_id")
    project_id = project_id_raw if isinstance(project_id_raw, str) else ""
    if isinstance(project_id_raw, str) and project_id_raw:
        config["project_id"] = project_id_raw
    validated_registration_hash = _validated_registration_hash(registration_hash)
    if validated_registration_hash is not None:
        config["registration_hash"] = validated_registration_hash
    allowed = parse_allowed_tenants_field(bundle.get("allowed_tenants"))
    if allowed:
        config["allowed_tenants"] = allowed
    config["policy"] = get_json_dict(bundle, "policy")
    config["conductor"] = get_json_dict(bundle, "conductor")
    config["observability"] = get_json_dict(bundle, "observability")
    config["tools"] = tools_from_graph_federated_tools(bundle, project_id=project_id)
    config["services"] = get_json_dict(bundle, "services")
    tools_dict = bundle.get("tools")
    if is_json_dict(tools_dict):
        config["standalone_tools"] = tools_dict
    config["graph"] = _graph_map_from_json(graph_map)
    all_nodes = nodes_from_graph_map(graph_map)
    if all_nodes:
        config["nodes"] = all_nodes
    return config


def registered_project_config_from_persisted(
    payload: dict[str, object],
    graph_map: JsonDict,
) -> RegisteredProjectConfig:
    """Rebuild ``RegisteredProjectConfig`` from a Redis-persisted bundle payload."""
    policy_raw = payload.get("policy")
    conductor_raw = payload.get("conductor")
    observability_raw = payload.get("observability")
    services_raw = payload.get("services")
    config: RegisteredProjectConfig = {}
    project_id_raw = payload.get("project_id")
    if isinstance(project_id_raw, str) and project_id_raw:
        config["project_id"] = project_id_raw
    registration_hash = _validated_registration_hash(payload.get(_REGISTRATION_HASH_FIELD))
    if registration_hash is not None:
        config["registration_hash"] = registration_hash
    allowed = parse_allowed_tenants_field(payload.get("allowed_tenants"))
    if allowed:
        config["allowed_tenants"] = allowed
    config["policy"] = policy_raw if is_json_dict(policy_raw) else {}
    config["conductor"] = conductor_raw if is_json_dict(conductor_raw) else {}
    config["observability"] = observability_raw if is_json_dict(observability_raw) else {}
    config["tools"] = (
        tools_from_graph_federated_tools(payload, project_id=project_id_raw)
        if isinstance(project_id_raw, str) and project_id_raw
        else []
    )
    config["services"] = services_raw if is_json_dict(services_raw) else {}
    tools_dict = payload.get("tools")
    if is_json_dict(tools_dict):
        config["standalone_tools"] = tools_dict
    config["graph"] = _graph_map_from_json(graph_map)
    all_nodes = nodes_from_graph_map(graph_map)
    if all_nodes:
        config["nodes"] = all_nodes
    return config


__all__ = [
    "nodes_from_graph_map",
    "registered_project_config_from_bundle",
    "registered_project_config_from_persisted",
    "tools_from_graph_federated_tools",
]
