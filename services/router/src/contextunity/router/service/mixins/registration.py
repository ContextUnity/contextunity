"""Registration mixin — RegisterTools, DeregisterTools, graph registration."""

from __future__ import annotations

import secrets

import pydantic
from contextunity.core import get_contextunit_logger
from contextunity.core.exceptions import (
    ConfigurationError,
    GraphBuilderError,
    SecurityError,
)

from contextunity.router.service.decorators import grpc_error_handler
from contextunity.router.service.helpers import make_response, parse_unit
from contextunity.router.service.payloads import FederatedToolBinding, GraphConfig, GraphEntry
from contextunity.router.service.tool_factory import create_tool_from_config

logger = get_contextunit_logger(__name__)


def _validate_graph_id_consistency(graph_key: str, entry_id: str | None) -> None:
    """Validate that an explicit graph entry id matches its map key.

    Auto-population pattern (v1alpha3): if id is None, the caller sets it from
    the key. If id is explicitly provided and differs from the key, it is a
    configuration error — the key IS the id.

    Args:
        graph_key: The YAML map key (e.g. 'cu-rag').
        entry_id: The explicit id field value from GraphEntry, or None.

    Raises:
        ConfigurationError: If entry_id is set and does not match graph_key.
    """
    if entry_id is not None and entry_id != graph_key:
        raise ConfigurationError(
            message=(
                f"Graph entry id '{entry_id}' does not match its map key '{graph_key}'. "
                "The map key is the canonical graph id. Either omit the id field "
                "(it will be auto-populated) or set it to the same value as the key."
            )
        )


def _validate_federated_bindings(
    template_name: str,
    federated_tools: dict[str, FederatedToolBinding],
) -> None:
    """Compile-time validation: template's federated nodes must have declared handlers.

    Loads the YAML template, extracts all ``type: federated`` nodes whose
    ``tool_binding`` does NOT start with ``router_`` (platform tools don't
    need manifest declarations), and checks each binding exists in the
    provided ``federated_tools`` dict.

    Raises:
        ConfigurationError: If any required federated binding is missing.
    """
    from contextunity.router.cortex.compiler.template_loader import load_template

    template = load_template(template_name)

    required_bindings: set[str] = set()
    for node in template.nodes:
        if getattr(node, "type", None) == "federated":
            binding = getattr(node, "tool_binding", None)
            # Platform tools (router_*) are internal — no manifest entry needed
            if binding and not binding.startswith("router_"):
                required_bindings.add(binding)

    declared = set(federated_tools.keys()) if federated_tools else set()
    missing = required_bindings - declared

    if missing:
        raise ConfigurationError(
            message=(
                f"Template '{template_name}' requires federated tool bindings "
                f"not declared in manifest: {sorted(missing)}. "
                f"Declared: {sorted(declared)}."
            ),
        )


def _extract_registration_token_string(context) -> str:
    """Extract bearer token from gRPC metadata for registration RPCs."""
    metadata = dict(context.invocation_metadata() or [])

    auth_header = str(metadata.get("authorization", "")).strip()
    if auth_header.startswith("Bearer "):
        return auth_header[7:].strip()

    token_str = str(metadata.get("x-context-token", "")).strip()
    if token_str:
        return token_str

    return ""


async def _build_registration_verifier(
    *,
    token_str: str,
    project_id: str,
):
    """Build a verifier backend for registration/auth bootstrap.

    Resolution order:
    1. Redis: stored project_secret or public_key (from previous registration)
    2. Shield: fetch Ed25519 public key (Enterprise mode)
    3. Env: CU_PROJECT_SECRET from SharedConfig (HMAC single-project mode)
    """
    parts = token_str.rsplit(".", 2)
    if len(parts) != 3:
        raise PermissionError("Registration token must use composite kid wire format")

    kid = parts[0]
    if ":" not in kid:
        raise PermissionError(
            "Registration token must use composite kid format '<project>:<key-version>'"
        )

    caller_project_id, key_version = kid.split(":", 1)
    if caller_project_id != project_id:
        raise PermissionError(
            f"Registration token project mismatch: token project '{caller_project_id}' "
            f"cannot register project '{project_id}'"
        )

    from contextunity.core.discovery import get_project_key

    key_data = get_project_key(project_id) or {}
    stored_secret = key_data.get("project_secret")

    if "session" in key_version:
        public_key_b64 = key_data.get("public_key_b64")
        if not public_key_b64:
            from contextunity.router.service.shield_client import _get_shield_url

            shield_url = _get_shield_url()
            if not shield_url:
                raise PermissionError(
                    f"No public key cached for project '{project_id}' and Shield is not configured"
                )

            from contextunity.core.token_utils import fetch_project_public_key_async

            public_key_b64, returned_kid = await fetch_project_public_key_async(
                project_id,
                kid,
                shield_url,
                provenance="router:register_manifest:fetch_public_key",
            )

            from contextunity.core.discovery import update_project_public_key

            update_project_public_key(project_id, public_key_b64, returned_kid)

        try:
            from contextunity.core.ed25519 import Ed25519Backend
        except ImportError as exc:
            raise PermissionError("contextunity.core.ed25519 failed to import") from exc

        return Ed25519Backend(public_key_b64=public_key_b64, kid=kid)

    # HMAC mode: try stored secret first, then env fallback
    if stored_secret:
        from contextunity.core.signing import HmacBackend

        return HmacBackend(project_id, stored_secret)

    # Env fallback: CU_PROJECT_SECRET from SharedConfig
    from contextunity.core.config import get_core_config

    env_secret = get_core_config().security.project_secret
    if env_secret:
        from contextunity.core.signing import HmacBackend

        return HmacBackend(project_id, env_secret)

    raise PermissionError(
        f"No HMAC secret available for project '{project_id}'. "
        f"Set CU_PROJECT_SECRET env var or use Shield mode (Ed25519)."
    )


async def _get_verified_registration_auth_context(
    context,
    *,
    project_id: str,
):
    """Verify registration token and return canonical auth context."""
    from contextunity.core.authz.context import VerifiedAuthContext
    from contextunity.core.token_utils import verify_token_string

    token_str = _extract_registration_token_string(context)
    if not token_str:
        raise PermissionError("Missing registration token in gRPC metadata")

    backend = await _build_registration_verifier(
        token_str=token_str,
        project_id=project_id,
    )
    token = verify_token_string(token_str, backend)
    if token is None:
        raise PermissionError("Registration token cryptographic verification failed")
    if token.is_expired():
        raise PermissionError(f"Registration token expired for project '{project_id}'")

    return VerifiedAuthContext.from_token(token, token_str, project_id=project_id)


class RegistrationMixin:
    """Mixin providing RegisterManifest, and graph management."""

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

        from contextunity.router.service.payloads import RegisterManifestPayload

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

        auth_ctx = await _get_verified_registration_auth_context(
            context,
            project_id=project_id,
        )
        decision = authorize(
            auth_ctx,
            tenant_id=tenant_id,
            service="router",
            rpc_name="RegisterManifest",
        )
        if decision.denied:
            raise PermissionError(
                f"Registration denied for project '{project_id}': {decision.reason}"
            )

        if not verify_project_owner(project_id, tenant_id):
            raise PermissionError(
                f"Project '{project_id}' is already registered to "
                f"a different tenant. Cannot hijack identity."
            )
        register_project(project_id, tenant_id, tools=[])

        # Hash Idempotency check
        if params.hash:
            is_matched = await self._check_manifest_hash(project_id, params.hash)
            if is_matched:
                logger.debug(
                    "Project '%s' manifest hash matched. Skipping re-registration.", project_id
                )
                from contextunity.router.service.shield_client import _get_shield_url

                stream_secret = self._stream_secrets.get(project_id)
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

        from contextunity.router.service.payloads import GraphConfig, ToolConfig

        for tool_dict in bundle.get("tools", []):
            try:
                tool_name = tool_dict.get("name")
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
                _validate_graph_id_consistency(graph_key, validated.id)
                if validated.id is None:
                    validated = validated.model_copy(update={"id": graph_key})

                graph_config = GraphConfig(
                    name=graph_key,
                    template=validated.template,
                    overrides=validated.overrides.copy() if validated.overrides else None,
                    federated_tools=validated.federated_tools or None,
                    config=validated.config,
                    nodes=validated.nodes,
                    edges=validated.edges,
                )
                g_name = self._register_graph(project_id, graph_config)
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
        from contextunity.core.discovery import register_project

        register_project(project_id, tenant_id, tools=registered_tools, api_keys=inline_secrets)

        stream_secret = secrets.token_urlsafe(32)
        with self._stream_secrets_lock:
            self._stream_secrets[project_id] = stream_secret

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

    def _register_graph(self, project_id: str, graph_config: GraphConfig) -> str:
        """Register a graph from config.

        v1alpha runtime supports template-based graphs only.
        """
        from contextunity.router.core.registry import graph_registry

        # Namespace the graph name to prevent replacing core system graphs
        original_name = graph_config.name
        name = f"project:{project_id}:{original_name}"

        if graph_config.template and graph_config.template != "local":
            template = graph_config.template
            config = graph_config.config

            # ── Phase 4: YAML template routing ──
            # template="yaml:rag_retrieval" → compile from YAML template
            # with consumer overrides via graph_config.overrides
            if template.startswith("yaml:"):
                yaml_template_name = template[5:]  # strip "yaml:" prefix
                overrides = getattr(graph_config, "overrides", None) or {}

                # Phase 8.8: Validate federated tool bindings before compilation
                _validate_federated_bindings(
                    template_name=yaml_template_name,
                    federated_tools=graph_config.federated_tools or {},
                )

                # Atomic hot-reload: compile first, swap on success.
                # If compilation fails, the existing graph stays untouched.
                try:
                    from contextunity.router.cortex.compiler.builder import (
                        build_from_template,
                    )

                    compiled_graph = build_from_template(
                        template_name=yaml_template_name,
                        overrides=overrides,
                        config=config,
                    )
                except (ConfigurationError, GraphBuilderError, SecurityError):
                    logger.exception(
                        "Failed to compile yaml template '%s' for project '%s'. "
                        "Registry left unchanged (atomic safety).",
                        yaml_template_name,
                        project_id,
                    )
                    raise

                # Compilation succeeded — swap atomically into registry
                def builder(_compiled=compiled_graph):
                    return _compiled

                from contextunity.router.core.registry import graph_registry

                graph_registry.register(name, builder, overwrite=True)

                logger.info(
                    "Registered yaml template graph '%s' (template=%s) for project '%s' (atomic)",
                    name,
                    yaml_template_name,
                    project_id,
                )
                return name

            # ── Phase 5c: YAML-first resolution for template aliases ──
            # Templates migrated to YAML compile through
            # build_from_template() with atomic safety.
            _yaml_template_aliases: dict[str, str] = {
                "rag_retrieval": "retrieval_augmented",
                "sql_analytics": "retrieval_augmented",
                "enricher": "enricher",
                "news_pipeline": "news_pipeline",
                "rlm_bulk_matcher": "rlm_bulk_matcher",
            }

            if template in _yaml_template_aliases:
                yaml_name = _yaml_template_aliases[template]
                overrides = getattr(graph_config, "overrides", None) or {}

                # Phase 8.8: Validate federated tool bindings before compilation
                _validate_federated_bindings(
                    template_name=yaml_name,
                    federated_tools=graph_config.federated_tools or {},
                )

                try:
                    from contextunity.router.cortex.compiler.builder import (
                        build_from_template,
                    )

                    compiled_graph = build_from_template(
                        template_name=yaml_name,
                        overrides=overrides,
                        config=config,
                    )
                except (ConfigurationError, GraphBuilderError, SecurityError):
                    logger.exception(
                        "Failed to compile yaml template '%s' (alias '%s') "
                        "for project '%s'. Registry left unchanged.",
                        yaml_name,
                        template,
                        project_id,
                    )
                    raise

                def builder(_compiled=compiled_graph):
                    return _compiled

                from contextunity.router.core.registry import graph_registry

                graph_registry.register(name, builder, overwrite=True)

                logger.info(
                    "Registered yaml graph '%s' (template=%s→%s) for project '%s' (atomic)",
                    name,
                    template,
                    yaml_name,
                    project_id,
                )
                return name

            elif template == "dispatcher":
                from contextunity.router.cortex.dispatcher_agent import (
                    build_dispatcher_graph,
                )

                builder = build_dispatcher_graph
            else:
                raise ConfigurationError(
                    message=(
                        f"Unknown graph template: '{template}'. "
                        f"Available built-in: {sorted(_yaml_template_aliases)}, dispatcher. "
                        f"For YAML templates use 'yaml:<template_name>' prefix."
                    ),
                )

            # Prevent overwriting since it's already properly namespaced and deregistered first
            graph_registry.register(name, builder, overwrite=True)
            logger.info(
                "Registered graph '%s' (template=%s) for project '%s'",
                name,
                template,
                project_id,
            )
            return name

        elif graph_config.template == "local":
            name = f"project:{project_id}:{graph_config.name}"

            # ── Atomic hot-reload: compile first, swap on success ──
            # Compile eagerly to catch errors before touching the registry.
            # If compilation fails, the existing graph stays untouched.
            try:
                from contextunity.router.cortex.compiler.builder import (
                    build_custom_graph,
                )

                # Wrap in {"config": ...} to match the nesting convention
                # expected by validate_manifest_security (config.config.max_retries)
                compiler_config = {"config": graph_config.config}

                compiled_graph = build_custom_graph(
                    graph_config.nodes or [], graph_config.edges or [], compiler_config
                )
            except (GraphBuilderError, SecurityError):
                logger.exception(
                    "Failed to compile custom graph '%s' for project '%s'. "
                    "Registry left unchanged (atomic safety).",
                    name,
                    project_id,
                )
                raise

            # Compilation succeeded — swap atomically into registry
            def builder(_compiled=compiled_graph):
                return _compiled

            from contextunity.router.core.registry import graph_registry

            graph_registry.register(name, builder, overwrite=True)

            logger.info("Registered local graph '%s' for project '%s' (atomic)", name, project_id)
            return name

        else:
            raise ConfigurationError(
                message="Graph config must have either template=<name> or template='local'"
            )

    def _deregister_project(self, project_id: str) -> list[str]:
        """Remove all tools and graph for a project."""
        from contextunity.router.modules.tools import deregister_tool

        deregistered: list[str] = []

        tool_names = self._project_tools.pop(project_id, [])
        for name in tool_names:
            if deregister_tool(name):
                deregistered.append(name)

        graph_entry = self._project_graphs.pop(project_id, None)
        if graph_entry:
            if not isinstance(graph_entry, dict):
                raise ConfigurationError(
                    message=f"Corrupted graph registry for project '{project_id}': expected dict, got {type(graph_entry).__name__}"
                )
            from contextunity.router.core.registry import graph_registry

            # Multi-graph deregistration (dict[str, str])
            unique_graphs = set(val for key, val in graph_entry.items() if key != "default")
            for item in unique_graphs:
                graph_registry.unregister(item)
                logger.info("Deregistered graph '%s' (project '%s')", item, project_id)
                deregistered.append(f"graph:{item}")

        # Clean up router_callbacks metadata
        if hasattr(self, "_project_router_callbacks"):
            self._project_router_callbacks.pop(project_id, None)

        return deregistered


__all__ = ["RegistrationMixin"]
