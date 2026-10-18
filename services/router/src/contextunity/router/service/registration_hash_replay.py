"""Fail-closed Redis replay for hash-matched registration requests."""

from __future__ import annotations

from collections.abc import Awaitable, Callable

from contextunity.core.exceptions import ConfigurationError
from contextunity.core.types import ContextUnitPayload, is_json_dict

from contextunity.router.service.mixins.execution.types import ProjectGraphMap, ProjectToolMap
from contextunity.router.service.shield_client import get_shield_url

RestoreProjectRegistration = Callable[[str], Awaitable[bool]]


def _non_empty_default_graph(graph_map: object) -> str | None:
    """Return the usable default graph only from a complete graph map."""
    if not is_json_dict(graph_map):
        return None
    default_graph = graph_map.get("default")
    if not isinstance(default_graph, str) or not default_graph:
        return None
    return default_graph


async def require_hash_matched_default_graph(
    *,
    project_id: str,
    project_graphs: ProjectGraphMap,
    restore_project: RestoreProjectRegistration,
    is_standalone_tools_only: bool = False,
) -> str:
    """Return a replayed default graph or fail closed against incomplete state."""
    default_graph = _non_empty_default_graph(project_graphs.get(project_id))
    if default_graph is not None:
        return default_graph

    restored = await restore_project(project_id)
    default_graph = _non_empty_default_graph(project_graphs.get(project_id))
    if default_graph is not None:
        return default_graph
    if is_standalone_tools_only and restored:
        return ""
    raise ConfigurationError(
        message=f"Project '{project_id}' has no registered non-empty default graph"
    )


def hash_matched_registration_response_payload(
    *,
    project_id: str,
    default_graph: str,
    project_tools: ProjectToolMap,
) -> ContextUnitPayload:
    """Build the stable RPC payload after a successful idempotent replay."""
    return {
        "registered_tools": project_tools.get(project_id, []),
        "graph": default_graph.replace(f"project:{project_id}:", "") if default_graph else "",
        "status": "ok",
        "hash_matched": True,
        "shield_url": get_shield_url(),
    }


__all__ = [
    "hash_matched_registration_response_payload",
    "require_hash_matched_default_graph",
]
