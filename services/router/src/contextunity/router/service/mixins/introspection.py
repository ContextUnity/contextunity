"""Introspection mixin — sanitized manifest query for observability."""

from __future__ import annotations

from contextunity.core import get_contextunit_logger

from contextunity.router.service.helpers import make_response, parse_unit
from contextunity.router.service.mixins.execution.types import (
    ProjectGraphMap,
    ProjectToolMap,
    TenantConfigMap,
)

logger = get_contextunit_logger(__name__)


def _sanitize_node(node: dict[str, object]) -> dict[str, object]:
    """Strip secrets from a node dict, keep observable fields."""
    result: dict[str, object] = {
        "name": node.get("name", "?"),
        "type": node.get("type", "?"),
    }
    if node.get("model"):
        result["model"] = node["model"]
    if node.get("pii_masking"):
        result["pii_masking"] = True
    if node.get("tool_binding"):
        result["tool_binding"] = node["tool_binding"]
    if node.get("tools"):
        result["tools"] = node["tools"]
    return result


def _sanitize_edge(edge: dict[str, object]) -> dict[str, object]:
    """Keep edge structure, drop internals."""
    result: dict[str, object] = {"from": edge.get("from", "?")}
    if edge.get("to"):
        result["to"] = edge["to"]
    if edge.get("condition_key"):
        result["condition_key"] = edge["condition_key"]
        result["condition_map"] = edge.get("condition_map", {})
    return result


def _sanitize_graph(graph_key: str, gdata: dict[str, object]) -> dict[str, object]:
    """Sanitize a single graph entry."""
    result: dict[str, object] = {"name": graph_key}

    if gdata.get("template"):
        result["source"] = gdata["template"]
    elif gdata.get("builtin"):
        result["source"] = f"builtin:{gdata['builtin']}"
    else:
        result["source"] = "inline"

    nodes = gdata.get("nodes")
    if isinstance(nodes, list):
        result["nodes"] = [_sanitize_node(n) for n in nodes if isinstance(n, dict)]

    edges = gdata.get("edges")
    if isinstance(edges, list):
        result["edges"] = [_sanitize_edge(e) for e in edges if isinstance(e, dict)]

    return result


def _sanitize_policy(policy: dict[str, object]) -> dict[str, object]:
    """Strip secret refs from policy."""
    result: dict[str, object] = {}
    models_raw = policy.get("models")
    if isinstance(models_raw, dict):
        llm_raw = models_raw.get("llm")
        if isinstance(llm_raw, dict):
            result["default_llm"] = llm_raw.get("default")
            fallbacks = llm_raw.get("fallback")
            if isinstance(fallbacks, list):
                result["fallback_llms"] = fallbacks
        embeddings_raw = models_raw.get("embeddings")
        if isinstance(embeddings_raw, dict):
            result["default_embeddings"] = embeddings_raw.get("default")
    langfuse_raw = policy.get("langfuse")
    if isinstance(langfuse_raw, dict):
        result["langfuse_tracing"] = langfuse_raw.get("tracing_enabled", False)
    return result


class IntrospectionMixin:
    """Mixin providing IntrospectRegistrations RPC."""

    _project_graphs: ProjectGraphMap = {}
    _project_configs: TenantConfigMap = {}
    _project_tools: ProjectToolMap = {}

    async def IntrospectRegistrations(self, request, context):
        """Return sanitized manifest data for registered projects.

        All data comes from in-memory state populated during
        RegisterManifest — no Redis round-trip needed.
        """
        unit = parse_unit(request)
        requested_project = (unit.payload or {}).get("project_id")

        project_ids = [requested_project] if requested_project else list(self._project_tools.keys())

        projects = []
        for pid in project_ids:
            if pid not in self._project_tools:
                continue

            config = self._project_configs.get(pid, {})

            # Tools
            tools_raw = config.get("tools", [])
            tools = []
            if isinstance(tools_raw, list):
                for t in tools_raw:
                    if isinstance(t, dict):
                        tools.append({"name": t.get("name", "?"), "type": t.get("type", "?")})
                    elif isinstance(t, str):
                        tools.append({"name": t, "type": "federated"})

            # Graphs — sanitize from stored graph_map
            raw_graph_map = config.get("graph", {})
            graphs = {}
            default_graph = None
            project_graph_names = self._project_graphs.get(pid, {})
            if "default" in project_graph_names:
                for gkey, compiled in project_graph_names.items():
                    if gkey != "default" and compiled == project_graph_names["default"]:
                        default_graph = gkey
                        break

            if isinstance(raw_graph_map, dict):
                for gkey, gdata in raw_graph_map.items():
                    if not isinstance(gkey, str) or not isinstance(gdata, dict):
                        continue
                    sanitized = _sanitize_graph(gkey, gdata)
                    if gkey == default_graph:
                        sanitized["default"] = True
                    graphs[gkey] = sanitized

            raw_policy = config.get("policy", {})
            entry = {
                "project_id": pid,
                "tools": tools,
                "graphs": graphs,
                "services": config.get("services", {}),
                "policy": _sanitize_policy(raw_policy if isinstance(raw_policy, dict) else {}),
            }
            projects.append(entry)

        return make_response(
            payload={"projects": projects},
            trace_id=str(unit.trace_id),
            security=unit.security,
        )


__all__ = ["IntrospectionMixin"]
