"""Registration mixin — RegisterManifest and project graph registration."""

from __future__ import annotations

from typing import TYPE_CHECKING

import pydantic
from contextunity.core import contextunit_pb2, get_contextunit_logger
from contextunity.core.exceptions import (
    ConfigurationError,
    SecurityError,
)
from contextunity.core.sdk.payload import get_str
from contextunity.core.types import ContextUnitPayload, JsonDict, is_json_dict
from grpc.aio import ServicerContext

from contextunity.router.core import get_core_config
from contextunity.router.modules.observability.external_telemetry import (
    validate_oss_direct_registration_set,
)
from contextunity.router.service.decorators import grpc_error_handler
from contextunity.router.service.graph_registration import (
    deregister_project_graphs,
    register_graph_for_project,
)
from contextunity.router.service.helpers import make_response, parse_unit
from contextunity.router.service.mixins.execution.types import (
    ProjectConfigMap,
    ProjectGraphMap,
    ProjectToolMap,
    RouterCallbackMap,
)
from contextunity.router.service.payloads import GraphEntry, RegisterManifestPayload
from contextunity.router.service.registration_auth import get_verified_registration_auth_context
from contextunity.router.service.registration_projection import (
    registered_project_config_from_bundle,
)
from contextunity.router.service.registration_tools import registered_federated_tool_names

logger = get_contextunit_logger(__name__)

ContextUnit = contextunit_pb2.ContextUnit


def _validate_graph_key_field_consistency(
    graph_key: str,
    field_name: str,
    field_value: str | None,
) -> None:
    """Validate that an explicit graph key-derived field matches its map key.

    Auto-population pattern (v1alpha3): if id is None, the caller sets it from
    the key. If id is explicitly provided and differs from the key, it is a
    configuration error — the key IS the id.

    Args:
        graph_key: The YAML map key (e.g. 'cu-rag').
        field_name: GraphEntry field name.
        field_value: The explicit field value from GraphEntry, or None.

    Raises:
        ConfigurationError: If field_value is set and does not match graph_key.
    """
    if field_value is not None and field_value != graph_key:
        raise ConfigurationError(
            message=(
                f"Graph entry {field_name} '{field_value}' does not match its map key "
                f"'{graph_key}'. The map key is the canonical graph id. Either omit the field "
                "(it will be auto-populated) or set it to the same value as the key."
            )
        )


def _validate_graph_id_consistency(graph_key: str, entry_id: str | None) -> None:
    """Backward-compatible wrapper for tests and older internal imports."""
    _validate_graph_key_field_consistency(graph_key, "id", entry_id)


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


def _validated_graph_entries(graph_map: JsonDict) -> dict[str, GraphEntry]:
    """Validate all graph entries before mutating registries."""
    entries: dict[str, GraphEntry] = {}
    for graph_key, raw_entry in graph_map.items():
        try:
            validated = GraphEntry.model_validate(raw_entry)
        except pydantic.ValidationError as exc:
            raise ConfigurationError(message=f"Invalid graph entry '{graph_key}': {exc}") from exc

        _validate_graph_key_field_consistency(graph_key, "id", validated.id)
        _validate_graph_key_field_consistency(graph_key, "name", validated.name)
        if validated.id is None:
            validated = validated.model_copy(update={"id": graph_key})
        entries[graph_key] = validated.model_copy(update={"name": graph_key})
    return entries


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


class RegistrationMixin:
    """Mixin providing RegisterManifest, and graph management."""

    _project_graphs: ProjectGraphMap = {}
    _project_configs: ProjectConfigMap = {}
    _project_tools: ProjectToolMap = {}
    _project_router_callbacks: RouterCallbackMap = {}

    if TYPE_CHECKING:

        async def _check_manifest_hash(self, project_id: str, current_hash: str) -> bool: ...

        async def _persist_registration(
            self, project_id: str, payload: dict[str, object]
        ) -> None: ...

        async def _persist_registration_atomic(
            self,
            project_id: str,
            payload: dict[str, object],
            *,
            manifest_hash: str,
        ) -> None: ...

        async def _save_manifest_hash(self, project_id: str, new_hash: str) -> None: ...

        async def _restore_project_from_persistence(self, project_id: str) -> bool: ...

    @grpc_error_handler
    async def RegisterManifest(
        self,
        request: ContextUnit,
        context: ServicerContext[ContextUnit, ContextUnit],
    ) -> ContextUnit:
        """Register project tools and graph via manifest or pre-compiled bundle.

        Accepts a pre-compiled registration bundle produced by
        ``ArtifactGenerator`` on the project side.

        The bundle must declare ``project_id`` and ``allowed_tenants``; it must
        NOT contain ``project_secret`` or inline ``secrets``.
        """
        unit = parse_unit(request)

        try:
            params = RegisterManifestPayload.model_validate(unit.payload or {})
        except pydantic.ValidationError as e:
            raise ConfigurationError(
                message=f"Invalid RegisterManifest payload: {e}",
            ) from e

        bundle_raw = params.bundle
        if not bundle_raw:
            raise ConfigurationError(
                message=(
                    "RegisterManifest requires 'bundle' — a pre-compiled registration bundle "
                    "from ArtifactGenerator (contextunity.core.manifest.generators)"
                ),
            )
        bundle: ContextUnitPayload = dict(bundle_raw)
        from contextunity.core.manifest.bundle_hash import compute_registration_bundle_hash

        server_manifest_hash = compute_registration_bundle_hash(dict(bundle_raw))

        project_id = get_str(bundle, "project_id")
        if not project_id:
            raise ConfigurationError(
                message="RegisterManifest bundle missing non-empty 'project_id'"
            )

        from contextunity.core.manifest.tenants import (
            require_token_covers_allowed_tenants,
            resolve_bundle_allowed_tenants,
        )

        allowed_tenants = resolve_bundle_allowed_tenants(bundle)
        bundle["allowed_tenants"] = allowed_tenants

        if "project_secret" in bundle:
            raise SecurityError(
                message=(
                    "RegisterManifest payload must NOT contain 'project_secret'. "
                    "Signing material is resolved from the configured auth posture. "
                    "Update your contextunity.core SDK."
                ),
            )

        if "tools" in bundle:
            raise SecurityError(
                message=(
                    "RegisterManifest payload must NOT contain root 'tools'. "
                    "Project-side stream tools are declared under graph config "
                    "'federated_tools'. Update your contextunity.core SDK."
                ),
            )

        from contextunity.core.authz import authorize

        auth_ctx = await get_verified_registration_auth_context(
            context,
            project_id=project_id,
            shield_enabled=_registration_shield_enabled(bundle),
        )
        require_token_covers_allowed_tenants(
            auth_ctx,
            allowed_tenants=allowed_tenants,
            project_id=project_id,
        )
        decision = authorize(
            auth_ctx,
            registration_project_id=project_id,
            service="router",
            rpc_name="RegisterManifest",
        )
        if decision.denied:
            raise SecurityError(
                f"Registration denied for project '{project_id}': {decision.reason}"
            )

        is_matched = await self._check_manifest_hash(project_id, server_manifest_hash)
        if is_matched:
            logger.debug(
                "Project '%s' manifest hash matched. Skipping re-registration.", project_id
            )
            from contextunity.router.service.shield_client import get_shield_url

            graph_map = self._project_graphs.get(project_id)
            if not isinstance(graph_map, dict):
                _ = await self._restore_project_from_persistence(project_id)
                graph_map = self._project_graphs.get(project_id)
            if not isinstance(graph_map, dict):
                raise ConfigurationError(
                    message=f"Project '{project_id}' has no registered graph map"
                )
            graph_entry = graph_map.get("default", "")

            return make_response(
                payload={
                    "registered_tools": self._project_tools.get(project_id, []),
                    "graph": graph_entry.replace(f"project:{project_id}:", ""),
                    "status": "ok",
                    "hash_matched": True,
                    "shield_url": get_shield_url(),
                },
                trace_id=str(unit.trace_id),
                security=unit.security,
            )

        # ── Store inline secrets (no-Shield fallback) ──────────────
        if "secrets" in bundle:
            raise SecurityError(
                message=(
                    "RegisterManifest payload must NOT contain inline 'secrets'. "
                    "Use Shield secret sync or process environment variables instead."
                ),
            )

        # Validate and instantiate everything before mutating global registries.
        graph_map = _strict_graph_map(bundle)
        graph_entries = _validated_graph_entries(graph_map)
        default_graph_id = get_str(bundle, "default_graph")
        _validate_default_graph(default_graph_id, graph_entries)
        federated_tool_names = registered_federated_tool_names(bundle, project_id=project_id)

        from contextunity.router.core.registry import graph_registry

        try:
            validate_oss_direct_registration_set(
                get_core_config().observability_export,
                set(self._project_configs) | {project_id},
            )
        except ValueError as exc:
            raise SecurityError("project registration violates OSS-direct posture") from exc

        had_old_tools = project_id in self._project_tools
        had_old_graphs = project_id in self._project_graphs
        had_old_config = project_id in self._project_configs
        had_old_callbacks = project_id in self._project_router_callbacks
        old_tool_names = list(self._project_tools.get(project_id, []))
        old_graph_map = self._project_graphs.get(project_id, {})
        old_project_config = self._project_configs.get(project_id, {})
        old_callbacks = self._project_router_callbacks.get(project_id, {})
        old_graph_factories = {
            name: graph_registry.get(name)
            for name in set(old_graph_map.values())
            if graph_registry.has(name)
        }

        if project_id in self._project_tools:
            _ = self._deregister_project(project_id)
        _ = self._project_configs.pop(project_id, None)

        registered_tools: list[str] = []
        graph_name = ""

        try:
            registered_tools = list(federated_tool_names)
            self._project_tools[project_id] = registered_tools

            registered_graph_map: dict[str, str] = {}
            callbacks_map: dict[str, list[str]] = {}
            for graph_key, validated in graph_entries.items():
                g_name = self._register_graph(
                    project_id,
                    validated,
                    available_tools=set(registered_tools),
                )
                registered_graph_map[graph_key] = g_name

                if validated.router_callbacks:
                    callbacks_map[graph_key] = list(validated.router_callbacks)

            if default_graph_id:
                registered_graph_map["default"] = registered_graph_map[default_graph_id]
            else:
                registered_graph_map["default"] = next(iter(registered_graph_map.values()))

            self._project_graphs[project_id] = registered_graph_map
            self._project_router_callbacks[project_id] = callbacks_map
            self._project_configs[project_id] = registered_project_config_from_bundle(
                bundle,
                graph_map,
                registration_hash=server_manifest_hash,
            )
            graph_name = registered_graph_map["default"]
        except Exception:
            _ = self._deregister_project(project_id)
            _ = self._project_configs.pop(project_id, None)
            for registry_name, graph_factory in old_graph_factories.items():
                graph_registry.register(registry_name, graph_factory, overwrite=True)
            if had_old_tools:
                self._project_tools[project_id] = old_tool_names
            if had_old_graphs:
                self._project_graphs[project_id] = old_graph_map
            if had_old_config:
                self._project_configs[project_id] = old_project_config
            if had_old_callbacks:
                self._project_router_callbacks[project_id] = old_callbacks
            raise

        persisted_bundle = dict(bundle)
        persisted_bundle["__registration_hash"] = server_manifest_hash

        # Atomic MULTI/EXEC: bundle + :hash land together so a restart never
        # restores a bundle missing its idempotency sidecar.
        await self._persist_registration_atomic(
            project_id,
            persisted_bundle,
            manifest_hash=server_manifest_hash,
        )

        from contextunity.router.service.shield_client import get_shield_url

        response_payload = {
            "registered_tools": registered_tools,
            "graph": graph_name.replace(f"project:{project_id}:", ""),
            "status": "ok",
            "hash_matched": False,
            "shield_url": get_shield_url(),
        }

        return make_response(
            payload=response_payload,
            trace_id=str(unit.trace_id),
            security=unit.security,
        )

    def _register_graph(
        self,
        project_id: str,
        graph_config: GraphEntry,
        *,
        available_tools: set[str] | None = None,
    ) -> str:
        """Register a graph from config."""
        return register_graph_for_project(
            project_id,
            graph_config,
            available_tools=available_tools,
        )

    def _deregister_project(self, project_id: str) -> list[str]:
        """Remove all tools and graph for a project."""
        return deregister_project_graphs(
            project_tools=self._project_tools,
            project_graphs=self._project_graphs,
            project_router_callbacks=self._project_router_callbacks,
            project_configs=self._project_configs,
            project_id=project_id,
        )


__all__ = ["RegistrationMixin", "_validate_graph_id_consistency"]
