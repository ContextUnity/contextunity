"""Introspection mixin — sanitized manifest query for observability."""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass
from typing import Literal

from contextunity.core import compute_prompt_version, contextunit_pb2, get_contextunit_logger
from contextunity.core.exceptions import (
    ConfigurationError,
    PlatformServiceError,
    SecurityError,
    TamperDetectedError,
)
from contextunity.core.permissions.access import has_introspection_access
from contextunity.core.types import is_object_dict, is_object_list
from grpc.aio import ServicerContext

from contextunity.router.service.helpers import make_response, parse_unit
from contextunity.router.service.introspection_contract import (
    IntrospectionGraphJsonWire,
    IntrospectionPolicyWire,
    IntrospectionProjectJsonWire,
    PromptLookupPayloadWire,
    PromptLookupWire,
    build_introspection_project_json,
    build_introspection_tools_from_config,
    introspection_registrations_payload,
    sanitize_introspection_graph,
    sanitize_introspection_policy,
    sanitize_introspection_services,
)
from contextunity.router.service.mixins.execution.types import (
    ProjectConfigMap,
    ProjectGraphMap,
    ProjectToolMap,
)
from contextunity.router.service.security import validate_introspection_access

logger = get_contextunit_logger(__name__)

ContextUnit = contextunit_pb2.ContextUnit


@dataclass(frozen=True, slots=True)
class _PromptLookupRequest:
    tenant_id: str
    project_id: str
    prompt_ref: str
    prompt_version: str


@dataclass(frozen=True, slots=True)
class _RegisteredPromptNode:
    graph_key: str
    node_name: str
    prompt_ref: str
    prompt_version: str


def _required_lookup_string(payload: dict[str, object], field_name: str) -> str:
    value = payload.get(field_name)
    if not isinstance(value, str) or not value.strip():
        raise ConfigurationError(message=f"Prompt lookup requires non-empty {field_name!r}")
    return value


def _parse_prompt_lookup(payload: dict[str, object]) -> _PromptLookupRequest | None:
    lookup_only_fields = ("tenant_id", "prompt_ref", "prompt_version")
    if not any(field in payload for field in lookup_only_fields):
        return None
    return _PromptLookupRequest(
        tenant_id=_required_lookup_string(payload, "tenant_id"),
        project_id=_required_lookup_string(payload, "project_id"),
        prompt_ref=_required_lookup_string(payload, "prompt_ref"),
        prompt_version=_required_lookup_string(payload, "prompt_version"),
    )


def _registered_prompt_nodes(
    config: Mapping[str, object],
    *,
    prompt_ref: str,
) -> list[_RegisteredPromptNode]:
    graph_map = config.get("graph")
    if not is_object_dict(graph_map):
        return []
    matches: list[_RegisteredPromptNode] = []
    for graph_key, graph_raw in graph_map.items():
        if not is_object_dict(graph_raw):
            continue
        nodes_raw = graph_raw.get("nodes")
        if not is_object_list(nodes_raw):
            continue
        for node_raw in nodes_raw:
            if not is_object_dict(node_raw) or node_raw.get("prompt_ref") != prompt_ref:
                continue
            node_name = node_raw.get("name")
            prompt_version = node_raw.get("prompt_version")
            if not isinstance(node_name, str) or not node_name:
                continue
            if not isinstance(prompt_version, str) or not prompt_version:
                continue
            matches.append(
                _RegisteredPromptNode(
                    graph_key=graph_key,
                    node_name=node_name,
                    prompt_ref=prompt_ref,
                    prompt_version=prompt_version,
                )
            )
    return matches


def _lookup_response(
    request: _PromptLookupRequest,
    *,
    status: Literal["resolved", "not_found", "unavailable"],
    content: str | None = None,
) -> PromptLookupPayloadWire:
    lookup: PromptLookupWire = {
        "status": status,
        "prompt_ref": request.prompt_ref,
        "prompt_version": request.prompt_version,
    }
    if content is not None:
        lookup["content"] = content
    return {"prompt_lookup": lookup}


class IntrospectionMixin:
    """Mixin providing IntrospectRegistrations RPC."""

    _project_graphs: ProjectGraphMap = {}
    _project_configs: ProjectConfigMap = {}
    _project_tools: ProjectToolMap = {}

    async def IntrospectRegistrations(
        self,
        request: ContextUnit,
        context: ServicerContext[ContextUnit, ContextUnit],
    ) -> ContextUnit:
        """Return sanitized manifest data for registered projects.

        All data comes from in-memory state populated during
        RegisterManifest — no Redis round-trip needed.

        Project visibility is gated by **permissions** (``router:introspect:{pid}``,
        ``tools:register:{pid}``, or ``admin:all``), not by ``allowed_tenants``.
        """
        unit = parse_unit(request)
        payload: dict[str, object] = dict(unit.payload or {})
        prompt_lookup = _parse_prompt_lookup(payload)
        requested_raw = payload.get("project_id")
        requested_project = requested_raw if isinstance(requested_raw, str) else None

        token = validate_introspection_access(
            unit,
            context,
            project_id=requested_project,
        )

        if prompt_lookup is not None:
            if not token.can_access_tenant(prompt_lookup.tenant_id):
                raise SecurityError(f"Prompt lookup denied for tenant '{prompt_lookup.tenant_id}'")
            lookup_payload = self._resolve_registered_system_prompt(prompt_lookup)
            return make_response(
                payload=lookup_payload,
                trace_id=str(unit.trace_id),
                security=unit.security,
            )

        if requested_project:
            project_ids: list[str] = [requested_project]
        else:
            project_ids = [
                pid
                for pid in self._project_tools
                if has_introspection_access(token.permissions, pid)
            ]

        projects: list[IntrospectionProjectJsonWire] = []
        for pid in project_ids:
            if pid not in self._project_tools:
                continue

            config = self._project_configs.get(pid, {})
            tools = build_introspection_tools_from_config(config.get("tools", []))

            raw_graph_map = config.get("graph", {})
            graphs: dict[str, IntrospectionGraphJsonWire] = {}
            default_graph: str | None = None
            project_graph_names = self._project_graphs.get(pid, {})
            if "default" in project_graph_names:
                for gkey, compiled in project_graph_names.items():
                    if gkey != "default" and compiled == project_graph_names["default"]:
                        default_graph = gkey
                        break

            if is_object_dict(raw_graph_map):
                for gkey, gdata_obj in raw_graph_map.items():
                    if not is_object_dict(gdata_obj):
                        continue
                    sanitized = sanitize_introspection_graph(gkey, gdata_obj)
                    if gkey == default_graph:
                        sanitized["default"] = True
                    graphs[gkey] = sanitized

            raw_policy = config.get("policy", {})
            policy_wire: IntrospectionPolicyWire = (
                sanitize_introspection_policy(raw_policy) if is_object_dict(raw_policy) else {}
            )
            services_wire = sanitize_introspection_services(config.get("services", {}))
            projects.append(
                build_introspection_project_json(
                    project_id=pid,
                    tools=tools,
                    graphs=graphs,
                    services=services_wire,
                    policy=policy_wire,
                )
            )

        return make_response(
            payload=introspection_registrations_payload(projects),
            trace_id=str(unit.trace_id),
            security=unit.security,
        )

    def _resolve_registered_system_prompt(
        self,
        request: _PromptLookupRequest,
    ) -> PromptLookupPayloadWire:
        """Resolve one exact registered Shield prompt without local fallbacks."""
        config = self._project_configs.get(request.project_id)
        if config is None:
            return _lookup_response(request, status="not_found")

        candidates = _registered_prompt_nodes(config, prompt_ref=request.prompt_ref)
        exact = [node for node in candidates if node.prompt_version == request.prompt_version]
        if not exact:
            if candidates:
                raise TamperDetectedError(
                    message=(
                        "Registered prompt_version does not match the exact requested "
                        f"version for prompt_ref {request.prompt_ref!r}"
                    ),
                    path=request.prompt_ref,
                    tenant_id=request.tenant_id,
                )
            return _lookup_response(request, status="not_found")
        if len(exact) != 1:
            raise ConfigurationError(
                message=(
                    "Registered prompt lookup is ambiguous: expected exactly one node for "
                    f"{request.prompt_ref!r}@{request.prompt_version!r}"
                )
            )

        services_raw = config.get("services")
        shield_raw = services_raw.get("shield") if is_object_dict(services_raw) else None
        if not is_object_dict(shield_raw) or shield_raw.get("enabled") is not True:
            return _lookup_response(request, status="unavailable")

        node = exact[0]
        from contextunity.router.cortex.prompt_source import shield_prompt_path
        from contextunity.router.service.shield_client import shield_get_secret

        path = shield_prompt_path(
            request.project_id,
            node.node_name,
            graph_key=node.graph_key,
        )
        try:
            prompt_text = shield_get_secret(path, tenant_id=request.tenant_id)
        except (PlatformServiceError, SecurityError):
            return _lookup_response(request, status="unavailable")
        if prompt_text is None:
            return _lookup_response(request, status="unavailable")
        if compute_prompt_version(prompt_text) != request.prompt_version:
            raise TamperDetectedError(
                message=f"Canonical Shield prompt version mismatch for {path!r}",
                path=path,
                tenant_id=request.tenant_id,
            )
        return _lookup_response(request, status="resolved", content=prompt_text)


__all__ = ["IntrospectionMixin"]
