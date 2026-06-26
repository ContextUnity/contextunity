"""Federated tool registration helpers shared by RegisterManifest and Redis restore."""

from __future__ import annotations

from contextunity.core.exceptions import ConfigurationError
from contextunity.core.types import (
    ContextUnitPayload,
    is_json_dict,
    is_object_dict,
    is_object_list,
)

_FEDERATED_TOOL_TYPES = frozenset({"bidi", "commerce", "sql"})


def _strict_graph_federated_tool_dicts(bundle: ContextUnitPayload) -> list[dict[str, object]]:
    """Return generated graph-scoped federated tool entries."""
    collected: list[dict[str, object]] = []

    graph_map = bundle.get("graph")
    if is_json_dict(graph_map):
        for graph_key, raw_entry in graph_map.items():
            if not is_object_dict(raw_entry):
                continue
            config = raw_entry.get("config")
            if not is_object_dict(config):
                continue
            federated_tools = config.get("federated_tools")
            if not is_object_list(federated_tools):
                continue
            for index, raw_tool in enumerate(federated_tools):
                if not is_object_dict(raw_tool):
                    raise ConfigurationError(
                        message=(f"Graph '{graph_key}' federated_tools[{index}] must be an object")
                    )
                tool_dict = dict(raw_tool)
                tool_config_raw: object = tool_dict.get("config")
                if tool_config_raw is None:
                    tool_config_raw = {}
                if not is_object_dict(tool_config_raw):
                    raise ConfigurationError(
                        message=f"Graph '{graph_key}' tool config must be an object"
                    )
                merged_config = dict(tool_config_raw)
                _ = merged_config.setdefault("graph_key", graph_key)
                tool_dict["config"] = merged_config
                collected.append(tool_dict)

    return collected


def _validate_federated_tool(raw_tool: dict[str, object], *, project_id: str) -> str:
    """Validate one graph-scoped federated tool entry and return its name."""
    name = raw_tool.get("name")
    if not isinstance(name, str) or not name:
        raise ConfigurationError(message="Federated tool entry missing non-empty name")

    raw_type = raw_tool.get("type")
    if not isinstance(raw_type, str) or raw_type not in _FEDERATED_TOOL_TYPES:
        raise ConfigurationError(
            message=f"Federated tool '{name}' type must be one of {sorted(_FEDERATED_TOOL_TYPES)}"
        )

    raw_config: object = raw_tool.get("config", {})
    if raw_config is None:
        raw_config = {}
    if not is_object_dict(raw_config):
        raise ConfigurationError(message=f"Tool '{name}' config must be an object")
    configured_project = raw_config.get("project_id")
    if configured_project is not None and configured_project != project_id:
        raise ConfigurationError(
            message=(
                f"Tool '{name}' project_id {configured_project!r} "
                f"does not match bundle project_id {project_id!r}"
            )
        )

    return name


def registered_federated_tool_names(bundle: ContextUnitPayload, *, project_id: str) -> list[str]:
    """Return graph-scoped federated tool names allowed to open BiDi streams."""
    return [
        str(entry["name"])
        for entry in registered_federated_tool_entries(bundle, project_id=project_id)
    ]


def registered_federated_tool_entries(
    bundle: ContextUnitPayload, *, project_id: str
) -> list[dict[str, object]]:
    """Return validated graph-scoped federated tool metadata entries."""
    seen: set[str] = set()
    entries: list[dict[str, object]] = []
    for raw_tool in _strict_graph_federated_tool_dicts(bundle):
        name = _validate_federated_tool(raw_tool, project_id=project_id)
        if name not in seen:
            entries.append(raw_tool)
            seen.add(name)
    return entries


__all__ = ["registered_federated_tool_entries", "registered_federated_tool_names"]
