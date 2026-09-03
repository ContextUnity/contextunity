"""Validation for persisted Router registration graph replay."""

from __future__ import annotations

from collections.abc import Callable
from typing import Protocol

from contextunity.core.exceptions import ConfigurationError
from contextunity.core.manifest.tenants import resolve_bundle_allowed_tenants
from contextunity.core.types import JsonDict, is_json_dict

from contextunity.router.core.registry import graph_registry
from contextunity.router.cortex.types import RegisteredProjectConfig
from contextunity.router.service.mixins.execution.types import (
    ProjectConfigMap,
    ProjectGraphMap,
    ProjectToolMap,
    RouterCallbackMap,
)
from contextunity.router.service.payloads import GraphEntry
from contextunity.router.service.registration_tools import registered_federated_tool_names


class _GraphRegistrar(Protocol):
    def __call__(
        self,
        _project_id: str,
        _graph_config: GraphEntry,
        *,
        available_tools: set[str] | None = None,
    ) -> str: ...


_ProjectConfigBuilder = Callable[[dict[str, object], JsonDict], RegisteredProjectConfig]
_ProjectSetValidator = Callable[[set[str]], None]
_ProjectDeregister = Callable[[str], list[str]]


def validate_persisted_project_identity(project_id: str, payload: JsonDict) -> None:
    """Require persisted payload identity to match its Redis key/request identity."""
    payload_project_id = payload.get("project_id")
    if not isinstance(payload_project_id, str) or not payload_project_id:
        raise ConfigurationError(message="Persisted registration missing non-empty project_id")
    if payload_project_id != project_id:
        raise ConfigurationError(
            message=(
                f"Persisted payload project_id '{payload_project_id}' does not match "
                f"Redis/request project_id '{project_id}'"
            )
        )


def validate_persisted_graph_key_field_consistency(
    graph_key: str,
    field_name: str,
    field_value: str | None,
) -> None:
    """Require explicit persisted graph identifiers to match their map key."""
    if field_value is not None and field_value != graph_key:
        raise ConfigurationError(
            message=(
                f"Graph entry {field_name} '{field_value}' does not match its map key "
                f"'{graph_key}'. The map key is the canonical graph id."
            )
        )


def prevalidate_persisted_graph_replay(
    graph_map: JsonDict,
    default_graph_raw: object,
) -> tuple[dict[str, GraphEntry], str | None]:
    """Validate every persisted graph and default before registry mutation."""
    entries: dict[str, GraphEntry] = {}
    for graph_key, raw_entry in graph_map.items():
        entry = GraphEntry.model_validate(raw_entry)
        validate_persisted_graph_key_field_consistency(graph_key, "id", entry.id)
        validate_persisted_graph_key_field_consistency(graph_key, "name", entry.name)
        if entry.id is None:
            entry = entry.model_copy(update={"id": graph_key})
        entries[graph_key] = entry.model_copy(update={"name": graph_key})

    if default_graph_raw is not None and not isinstance(default_graph_raw, str):
        raise ConfigurationError(message="Persisted default_graph must be a string")
    default_graph_id = default_graph_raw if isinstance(default_graph_raw, str) else None
    if default_graph_id and default_graph_id not in entries:
        raise ConfigurationError(
            message=f"Persisted default_graph '{default_graph_id}' is not present in graph map"
        )
    if len(entries) > 1 and not default_graph_id:
        raise ConfigurationError(
            message="Persisted multi-graph registration missing valid default_graph"
        )
    return entries, default_graph_id


def _registered_project_graph_names(project_id: str) -> set[str]:
    prefix = f"project:{project_id}:"
    return {name for name in graph_registry.list_keys() if name.startswith(prefix)}


def _has_registered_project_state(
    project_id: str,
    *,
    project_tools: ProjectToolMap,
    project_graphs: ProjectGraphMap,
    project_router_callbacks: RouterCallbackMap,
    project_configs: ProjectConfigMap,
) -> bool:
    return (
        project_id in project_tools
        or project_id in project_graphs
        or project_id in project_router_callbacks
        or project_id in project_configs
        or bool(_registered_project_graph_names(project_id))
    )


def cleanup_replayed_project(
    project_id: str,
    *,
    project_tools: ProjectToolMap,
    project_graphs: ProjectGraphMap,
    project_router_callbacks: RouterCallbackMap,
    project_configs: ProjectConfigMap,
    deregister_project: _ProjectDeregister,
    tool_names: set[str],
) -> None:
    if _has_registered_project_state(
        project_id,
        project_tools=project_tools,
        project_graphs=project_graphs,
        project_router_callbacks=project_router_callbacks,
        project_configs=project_configs,
    ):
        _ = deregister_project(project_id)
    for graph_name in _registered_project_graph_names(project_id):
        _ = graph_registry.unregister(graph_name)
    if tool_names:
        from contextunity.router.modules.tools import deregister_tool

        for tool_name in tool_names:
            _ = deregister_tool(tool_name, project_id=project_id)


def replay_persisted_project(
    project_id: str,
    payload: JsonDict,
    *,
    project_tools: ProjectToolMap,
    project_graphs: ProjectGraphMap,
    project_router_callbacks: RouterCallbackMap,
    project_configs: ProjectConfigMap,
    register_graph: _GraphRegistrar,
    deregister_project: _ProjectDeregister,
    validate_project_set: _ProjectSetValidator,
    build_project_config: _ProjectConfigBuilder,
) -> str:
    """Validate first, then atomically replace a persisted project registration."""
    registered_tools: set[str] = set()
    replacement_started = False
    try:
        validate_persisted_project_identity(project_id, payload)
        resolve_bundle_allowed_tenants(dict(payload))
        registered_tools = set(
            registered_federated_tool_names(dict(payload), project_id=project_id)
        )
        graph_map_raw = payload.get("graph")
        if not is_json_dict(graph_map_raw) or not graph_map_raw:
            raise ConfigurationError(
                message="Persisted registration missing non-empty graph dictionary"
            )
        graph_entries, default_graph_id = prevalidate_persisted_graph_replay(
            graph_map_raw,
            payload.get("default_graph"),
        )
        validate_project_set(set(project_configs) | {project_id})
        restored_config = build_project_config(dict(payload), graph_map_raw)

        replacement_started = True
        cleanup_replayed_project(
            project_id,
            project_tools=project_tools,
            project_graphs=project_graphs,
            project_router_callbacks=project_router_callbacks,
            project_configs=project_configs,
            deregister_project=deregister_project,
            tool_names=set(),
        )

        registered_graph_map: dict[str, str] = {}
        callbacks_map: dict[str, list[str]] = {}
        project_graphs[project_id] = registered_graph_map
        for graph_key, entry in graph_entries.items():
            registered_graph_map[graph_key] = f"project:{project_id}:{entry.name}"
            registered_graph_map[graph_key] = register_graph(
                project_id,
                entry,
                available_tools=registered_tools,
            )
            if entry.router_callbacks:
                callbacks_map[graph_key] = list(entry.router_callbacks)

        if default_graph_id:
            registered_graph_map["default"] = registered_graph_map[default_graph_id]
        else:
            registered_graph_map["default"] = next(iter(registered_graph_map.values()))
        project_router_callbacks[project_id] = callbacks_map
        project_configs[project_id] = restored_config
        project_tools[project_id] = sorted(registered_tools)
        return registered_graph_map["default"]
    except Exception:
        if replacement_started:
            cleanup_replayed_project(
                project_id,
                project_tools=project_tools,
                project_graphs=project_graphs,
                project_router_callbacks=project_router_callbacks,
                project_configs=project_configs,
                deregister_project=deregister_project,
                tool_names=registered_tools,
            )
        raise


__all__ = [
    "cleanup_replayed_project",
    "prevalidate_persisted_graph_replay",
    "replay_persisted_project",
    "validate_persisted_graph_key_field_consistency",
    "validate_persisted_project_identity",
]
