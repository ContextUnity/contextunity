"""Bundle-level validation owned by Router registration."""

from __future__ import annotations

from contextunity.core.exceptions import ConfigurationError
from contextunity.core.types import ContextUnitPayload, JsonDict, is_json_dict

from contextunity.router.service.payloads import GraphEntry


def _strict_graph_map(bundle: ContextUnitPayload) -> JsonDict:
    """Return the registration graph map, failing closed on malformed bundles."""
    graph_map = bundle.get("graph")
    if not is_json_dict(graph_map) or not graph_map:
        raise ConfigurationError(
            message="RegisterManifest bundle missing non-empty 'graph' dictionary"
        )
    return graph_map


def _registration_shield_enabled(bundle: ContextUnitPayload) -> bool:
    services = bundle.get("services")
    if not is_json_dict(services):
        return False
    shield = services.get("shield")
    return is_json_dict(shield) and shield.get("enabled") is True


def _validate_default_graph(default_graph_id: str, graph_entries: dict[str, GraphEntry]) -> None:
    """Ensure multi-graph bundles declare an unambiguous default graph."""
    if default_graph_id:
        if default_graph_id not in graph_entries:
            raise ConfigurationError(
                message=f"default_graph '{default_graph_id}' is not present in graph map"
            )
        return
    if len(graph_entries) > 1:
        raise ConfigurationError(
            message="RegisterManifest multi-graph bundles must declare a valid default_graph"
        )


__all__ = [
    "_registration_shield_enabled",
    "_strict_graph_map",
    "_validate_default_graph",
]
