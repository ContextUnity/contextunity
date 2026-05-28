"""Registration mixin — RegisterTools, DeregisterTools, graph registration."""

from __future__ import annotations

import secrets
import threading
from typing import TYPE_CHECKING

import pydantic
from contextunity.core import get_contextunit_logger
from contextunity.core.exceptions import (
    ConfigurationError,
    SecurityError,
)

from contextunity.router.service.decorators import grpc_error_handler
from contextunity.router.service.graph_registration import (
    deregister_project_graphs,
    register_graph_for_project,
)
from contextunity.router.service.helpers import make_response, parse_unit
from contextunity.router.service.mixins.execution.types import (
    ProjectGraphMap,
    ProjectToolMap,
    RouterCallbackMap,
    TenantConfigMap,
)
from contextunity.router.service.payloads import GraphEntry, RegisterManifestPayload, ToolConfig
from contextunity.router.service.registration_auth import get_verified_registration_auth_context
from contextunity.router.service.tool_factory import create_tool_from_config

logger = get_contextunit_logger(__name__)


def _cache_project_stream_secret(project_id: str, tenant_id: str, stream_secret: str) -> None:
    """Persist stream auth material needed after Router restart or cross-instance routing."""
    from contextunity.core.discovery import register_project, update_project_stream_secret

    register_project(
        project_id,
        tenant_id,
        tools=[],
    )
    update_project_stream_secret(project_id, stream_secret)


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


class RegistrationMixin:
    """Mixin providing RegisterManifest, and graph management."""

    _project_graphs: ProjectGraphMap = {}
    _project_configs: TenantConfigMap = {}
    _project_tools: ProjectToolMap = {}
    _project_router_callbacks: RouterCallbackMap = {}
    _stream_secrets: dict[str, str] = {}
    _stream_secrets_lock: threading.Lock = threading.Lock()

    if TYPE_CHECKING:

        async def _check_manifest_hash(self, project_id: str, current_hash: str) -> bool: ...
        async def _persist_registration(
            self, project_id: str, payload: dict[str, object]
        ) -> None: ...
        async def _save_manifest_hash(self, project_id: str, new_hash: str) -> None: ...

    @grpc_error_handler
    async def RegisterManifest(self, request, context):
        """Register project tools and graph via manifest or pre-compiled bundle.

        Accepts either:
          - bundle: pre-compiled by ArtifactGenerator on project side (preferred)
          - manifest: raw ContextUnityProject dict (backward compat — compiled here)

        When bundle includes inline secrets (no-Shield scenario), stores them
        per-tenant in _project_secrets for create_llm() fallback.
        """
        unit = parse_unit(request)

        try:
            params = RegisterManifestPayload(**unit.payload)
        except pydantic.ValidationError as e:
            raise ConfigurationError(
                message=f"Invalid RegisterManifest payload: {e}",
            ) from e

        bundle = params.bundle
        if not bundle:
            raise ConfigurationError(
                message=(
                    "RegisterManifest requires 'bundle' — a pre-compiled registration bundle "
                    "from ArtifactGenerator (contextunity.core.manifest.generators)"
                ),
            )

        project_id = bundle.get("project_id", "")
        tenant_id = bundle.get("tenant_id", project_id)

        if "project_secret" in bundle:
            raise SecurityError(
                message=(
                    "RegisterManifest payload must NOT contain 'project_secret'. "
                    "HMAC secrets are resolved from CU_PROJECT_SECRET env var. "
                    "Update your contextunity.core SDK."
                ),
            )

        from contextunity.core.authz import authorize
        from contextunity.core.discovery import register_project, verify_project_owner

        auth_ctx = await get_verified_registration_auth_context(
            context,
            project_id=project_id,
        )
        decision = authorize(
            auth_ctx,
            registration_project_id=project_id,
            tenant_id=tenant_id,
            service="router",
            rpc_name="RegisterManifest",
        )
        if decision.denied:
            raise SecurityError(
                f"Registration denied for project '{project_id}': {decision.reason}"
            )

        if not verify_project_owner(project_id, tenant_id):
            raise SecurityError(
                f"Project '{project_id}' is already registered to "
                f"a different tenant. Cannot hijack identity."
            )
        register_project(
            project_id,
            tenant_id,
            tools=[],
        )

        # Hash Idempotency check
        if params.hash:
            is_matched = await self._check_manifest_hash(project_id, params.hash)
            if is_matched:
                logger.debug(
                    "Project '%s' manifest hash matched. Skipping re-registration.", project_id
                )
                from contextunity.router.service.shield_client import _get_shield_url

                stream_secret = secrets.token_urlsafe(32)
                with self._stream_secrets_lock:
                    self._stream_secrets[project_id] = stream_secret
                _cache_project_stream_secret(project_id, tenant_id, stream_secret)

                # For Phase 8 backward compatibility, if .get() returns a dict, handle it gracefully
                graph_entry = self._project_graphs.get(project_id, "")
                if isinstance(graph_entry, dict):
                    # In Phase 8, UI uses default graph for display if available
                    graph_entry = graph_entry.get("default", "")

                return make_response(
                    payload={
                        "registered_tools": self._project_tools.get(project_id, []),
                        "graph": graph_entry.replace(f"project:{project_id}:", ""),
                        "status": "ok",
                        "hash_matched": True,
                        "stream_secret": stream_secret,
                        "shield_url": _get_shield_url(),
                    },
                    trace_id=str(unit.trace_id),
                    security=unit.security,
                )

        # ── Store inline secrets (no-Shield fallback) ──────────────
        inline_secrets = bundle.pop("secrets", None)

        # De-register existing tools
        if project_id in self._project_tools:
            self._deregister_project(project_id)

        registered_tools: list[str] = []

        for tool_dict in bundle.get("tools", []):
            tool_name = tool_dict.get("name")
            try:
                tool_def = ToolConfig(**tool_dict)
                tools = create_tool_from_config(
                    name=tool_def.name,
                    tool_type=tool_def.type,
                    description=tool_def.description,
                    config=tool_def.config,
                )
                from contextunity.router.modules.tools import register_tool

                for tool_instance in tools:
                    register_tool(tool_instance, tenant=tenant_id)
                    registered_tools.append(tool_instance.name)
            except (pydantic.ValidationError, ConfigurationError) as e:
                logger.error(
                    "Failed to create tool '%s' for project '%s': %s", tool_name, project_id, e
                )
                raise ConfigurationError(
                    message=f"Failed to create tool '{tool_name}': {e}",
                ) from e

        self._project_tools[project_id] = registered_tools

        # ── Register graphs ──
        # Phase 8: Multi-graph manifest uses bundle.get("graph") map + bundle.get("default_graph")
        graph_map = bundle.get("graph")
        default_graph_id = bundle.get("default_graph")

        if project_id not in self._project_configs:
            self._project_configs[project_id] = {}

        graph_name = ""

        if graph_map:
            # Multi-graph registration
            registered_graph_map: dict[str, str] = {}
            callbacks_map: dict[str, list[str]] = {}
            for graph_key, raw_entry in graph_map.items():
                # Validate each entry through Pydantic (extra='forbid' blocks injection)
                try:
                    validated = GraphEntry.model_validate(raw_entry)
                except pydantic.ValidationError as exc:
                    raise ConfigurationError(
                        message=f"Invalid graph entry '{graph_key}': {exc}"
                    ) from exc

                # v1alpha3: validate id consistency, then auto-populate from key if absent
                _validate_graph_key_field_consistency(graph_key, "id", validated.id)
                _validate_graph_key_field_consistency(graph_key, "name", validated.name)
                if validated.id is None:
                    validated = validated.model_copy(update={"id": graph_key})

                # Set name from map key for registry
                validated = validated.model_copy(update={"name": graph_key})

                g_name = self._register_graph(
                    project_id,
                    validated,
                    available_tools=set(registered_tools),
                )
                registered_graph_map[graph_key] = g_name

                # Persist router_callbacks for ExecuteNode authorization (C2 fix)
                if validated.router_callbacks:
                    callbacks_map[graph_key] = list(validated.router_callbacks)

            if default_graph_id and default_graph_id in registered_graph_map:
                # Explicit default_graph declared in manifest
                registered_graph_map["default"] = registered_graph_map[default_graph_id]
            elif len(registered_graph_map) == 1:
                # Single-graph manifest: implicitly the default
                registered_graph_map["default"] = next(iter(registered_graph_map.values()))

            self._project_graphs[project_id] = registered_graph_map
            self._project_router_callbacks[project_id] = callbacks_map

            # Enrich configs for policy usage later
            self._project_configs[project_id]["policy"] = bundle.get("policy", {})
            self._project_configs[project_id]["tools"] = bundle.get("tools", [])
            self._project_configs[project_id]["services"] = bundle.get("services", {})
            self._project_configs[project_id]["graph"] = graph_map

            # Persist nodes array (with prompt_version hashes computed during
            # bootstrap) so runtime config resolution works.  For multi-graph
            # manifests, merge nodes from all graph entries — node names are
            # unique per-project by manifest schema contract.
            all_nodes = []
            for _gk, raw_entry in graph_map.items():
                entry_nodes = raw_entry.get("nodes") or []
                all_nodes.extend(entry_nodes)
            if all_nodes:
                self._project_configs[project_id]["nodes"] = all_nodes

            graph_name = registered_graph_map.get("default", "")

        else:
            raise ConfigurationError(
                message="RegisterManifest bundle missing 'graph' dictionary (must be a map of graph entries)."
            )

        await self._persist_registration(project_id, bundle)

        if params.hash:
            await self._save_manifest_hash(project_id, params.hash)

        # Update registered tools list in redis and persist inline secrets (open-source scale-safe)
        from contextunity.core.config import get_core_config as _get_shared_config
        from contextunity.core.discovery import register_project

        # Always pass the current project_secret so stale Redis entries
        # (e.g. from a previous Shield/enterprise session) get overwritten.
        _current_secret = _get_shared_config().security.project_secret or None

        stream_secret = secrets.token_urlsafe(32)
        with self._stream_secrets_lock:
            self._stream_secrets[project_id] = stream_secret

        register_project(
            project_id,
            tenant_id,
            tools=registered_tools,
            api_keys=inline_secrets,
            project_secret=_current_secret,
        )
        from contextunity.core.discovery import update_project_stream_secret

        update_project_stream_secret(project_id, stream_secret)

        from contextunity.router.service.shield_client import _get_shield_url

        response_payload = {
            "registered_tools": registered_tools,
            "graph": graph_name.replace(f"project:{project_id}:", ""),
            "status": "ok",
            "hash_matched": False,
            "stream_secret": stream_secret,
            "shield_url": _get_shield_url(),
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
        return deregister_project_graphs(self, project_id)


__all__ = ["RegistrationMixin"]
