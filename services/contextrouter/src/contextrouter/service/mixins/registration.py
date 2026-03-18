"""Registration mixin — RegisterTools, DeregisterTools, graph registration."""

from __future__ import annotations

import secrets

from contextcore import get_context_unit_logger

from contextrouter.service.decorators import grpc_error_handler
from contextrouter.service.helpers import make_response, parse_unit
from contextrouter.service.payloads import DeregisterToolsPayload, RegisterToolsPayload
from contextrouter.service.tool_factory import create_tool_from_config

logger = get_context_unit_logger(__name__)

# Module-level store for inline API keys (no-Shield fallback).
# Populated by RegisterManifest when bundle includes inline secrets.
# Accessed by ModelRegistry.create_llm() as Shield fallback.
# Dict: project_id → {provider: api_key}
_project_secrets: dict[str, dict[str, str]] = {}


def _extract_registration_token_string(context) -> str:
    """Extract bearer token from gRPC metadata for registration RPCs."""
    metadata = dict(context.invocation_metadata() or [])
    token_str = str(metadata.get("x-context-token", "")).strip()
    if token_str:
        return token_str

    auth_header = str(metadata.get("authorization", "")).strip()
    if auth_header.startswith("Bearer "):
        return auth_header[7:].strip()

    return ""


async def _fetch_registration_public_key(
    project_id: str, kid: str, shield_url: str
) -> tuple[str, str]:
    """Fetch a project's public key directly from Shield during bootstrap."""
    from contextcore import context_unit_pb2, shield_pb2_grpc
    from contextcore.grpc_utils import create_channel
    from contextcore.permissions import Permissions
    from contextcore.sdk.context_unit import ContextUnit as PydanticUnit
    from contextcore.signing import get_signing_backend
    from contextcore.token_utils import create_grpc_metadata_with_token
    from contextcore.tokens import mint_service_token
    from google.protobuf.json_format import MessageToDict

    channel = create_channel(shield_url)
    try:
        stub = shield_pb2_grpc.ShieldServiceStub(channel)
        backend = get_signing_backend(project_id="router")
        token = mint_service_token(
            "router-shield-public-key-bootstrap",
            permissions=(Permissions.SHIELD_PROJECT_KEY_READ,),
            allowed_tenants=(project_id,),
        )
        metadata = create_grpc_metadata_with_token(token=token, backend=backend)
        req = PydanticUnit(
            payload={"project_id": project_id},
            provenance=["router:register_manifest:fetch_public_key"],
        ).to_protobuf(context_unit_pb2)
        response = await stub.GetProjectPublicKey(req, metadata=metadata, timeout=10.0)
        response_dict = MessageToDict(response.payload)
        public_key_b64 = response_dict.get("publicKeyB64") or response_dict.get(
            "public_key_b64", ""
        )
        returned_kid = response_dict.get("kid", kid)
        if not public_key_b64:
            raise RuntimeError(f"Shield returned empty public key for project '{project_id}'")
        return public_key_b64, returned_kid
    finally:
        await channel.close()


async def _build_registration_verifier(
    *,
    token_str: str,
    project_id: str,
    project_secret: str | None = None,
):
    """Build a verifier backend for registration/auth bootstrap."""
    parts = token_str.split(".")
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

    from contextcore.discovery import get_project_key

    key_data = get_project_key(project_id) or {}
    stored_secret = key_data.get("project_secret")

    if "session" in key_version:
        public_key_b64 = key_data.get("public_key_b64")
        if not public_key_b64:
            from contextrouter.service.shield_client import _get_shield_url

            shield_url = _get_shield_url()
            if not shield_url:
                raise PermissionError(
                    f"No public key cached for project '{project_id}' and Shield is not configured"
                )

            public_key_b64, returned_kid = await _fetch_registration_public_key(
                project_id,
                kid,
                shield_url,
            )

            from contextcore.discovery import update_project_public_key

            update_project_public_key(project_id, public_key_b64, returned_kid)

        try:
            from contextshield.signing import Ed25519Backend
        except ImportError as exc:
            raise PermissionError("contextshield is required to verify session tokens") from exc

        return Ed25519Backend(public_key_b64=public_key_b64, kid=kid)

    if stored_secret:
        from contextcore.signing import HmacBackend

        return HmacBackend(project_id, stored_secret)

    if project_secret:
        from contextcore.signing import HmacBackend

        return HmacBackend(project_id, project_secret)

    if not stored_secret:
        raise PermissionError(
            f"No bootstrap secret cached for project '{project_id}'. "
            "First HMAC registration must use RegisterManifest with bundle.project_secret."
        )
    from contextcore.signing import HmacBackend

    return HmacBackend(project_id, stored_secret)


async def _get_verified_registration_auth_context(
    context,
    *,
    project_id: str,
    project_secret: str | None = None,
):
    """Verify registration token and return canonical auth context."""
    from contextcore.authz.context import VerifiedAuthContext
    from contextcore.token_utils import verify_token_string

    token_str = _extract_registration_token_string(context)
    if not token_str:
        raise PermissionError("Missing registration token in gRPC metadata")

    backend = await _build_registration_verifier(
        token_str=token_str,
        project_id=project_id,
        project_secret=project_secret,
    )
    token = verify_token_string(token_str, backend)
    if token is None:
        raise PermissionError("Registration token cryptographic verification failed")
    if token.is_expired():
        raise PermissionError(f"Registration token expired for project '{project_id}'")

    return VerifiedAuthContext.from_token(token, token_str, project_id=project_id)


class RegistrationMixin:
    """Mixin providing RegisterTools, DeregisterTools, and graph management."""

    @grpc_error_handler
    async def RegisterTools(self, request, context):
        """Register project tools and graph in Router.

        Creates real BaseTool instances in Router's process.
        DB URLs are stored securely in closure scope.

        Security: Requires 'tools:register' write scope.
        """
        unit = parse_unit(request)

        try:
            params = RegisterToolsPayload(**unit.payload)
        except Exception as e:
            raise ValueError(f"Invalid RegisterTools payload: {e}") from e

        # ── VULN-5: Validate graph config (prompt injection defense) ──
        if params.graph and hasattr(params.graph, "config"):
            cfg = params.graph.config if isinstance(params.graph.config, dict) else {}
            prompt = cfg.get("planner_prompt", "")
            if isinstance(prompt, str) and len(prompt) > 10_000:
                raise ValueError(
                    f"planner_prompt exceeds maximum length (10,000 chars, "
                    f"got {len(prompt)}). Reduce prompt size to prevent "
                    f"context window exhaustion."
                )

        from contextcore.authz import authorize
        from contextcore.discovery import register_project, verify_project_owner

        auth_ctx = await _get_verified_registration_auth_context(
            context,
            project_id=params.project_id,
        )
        decision = authorize(
            auth_ctx,
            registration_project_id=params.project_id,
            tenant_id=params.project_id,
            service="router",
            rpc_name="RegisterTools",
        )
        if decision.denied:
            raise PermissionError(
                f"Registration denied for project '{params.project_id}': {decision.reason}"
            )

        if not verify_project_owner(params.project_id, params.project_id):
            raise PermissionError(
                f"Project '{params.project_id}' is already registered by "
                "a different owner. Cannot hijack."
            )
        register_project(
            params.project_id,
            params.project_id,
            tools=[t.name for t in params.tools],
        )

        # Idempotent re-registration
        if params.project_id in self._project_tools:
            self._deregister_project(params.project_id)

        registered_tools: list[str] = []

        for tool_def in params.tools:
            try:
                tools = create_tool_from_config(
                    name=tool_def.name,
                    tool_type=tool_def.type,
                    description=tool_def.description,
                    config=tool_def.config,
                )
                from contextrouter.modules.tools import register_tool

                for tool_instance in tools:
                    register_tool(tool_instance, tenant=params.project_id)
                    registered_tools.append(tool_instance.name)
                    logger.info(
                        "Registered tool '%s' for project '%s'",
                        tool_instance.name,
                        params.project_id,
                    )
            except Exception as e:
                logger.error(
                    "Failed to create tool '%s' for project '%s': %s",
                    tool_def.name,
                    params.project_id,
                    e,
                )
                raise ValueError(f"Failed to create tool '{tool_def.name}': {e}") from e

        self._project_tools[params.project_id] = registered_tools

        graph_name = None
        if params.graph:
            graph_name = self._register_graph(params.project_id, params.graph)

        await self._persist_registration(params.project_id, unit.payload)

        # ── Per-registration stream secret (one-time use) ──────────
        # Generated here, stored in Router memory, returned to project.
        # Consumed (deleted) on first stream connect → one-time use.
        # Enterprise deployments can additionally use Shield for audit.
        stream_secret = secrets.token_urlsafe(32)
        with self._stream_secrets_lock:
            self._stream_secrets[params.project_id] = stream_secret

        logger.info(
            "Project '%s' registered: %d tools, graph=%s",
            params.project_id,
            len(registered_tools),
            graph_name or "none",
        )

        from contextrouter.service.shield_client import _get_shield_url

        response_payload = {
            "registered_tools": registered_tools,
            "graph": graph_name,
            "status": "ok",
            "stream_secret": stream_secret,
            "shield_url": _get_shield_url(),
        }

        return make_response(
            payload=response_payload,
            trace_id=str(unit.trace_id),
            provenance=list(unit.provenance) + ["router:register_tools"],
            security=unit.security,
        )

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

        from contextrouter.service.payloads import RegisterManifestPayload

        try:
            params = RegisterManifestPayload(**unit.payload)
        except Exception as e:
            raise ValueError(f"Invalid RegisterManifest payload: {e}") from e

        bundle = params.bundle
        if not bundle:
            raise ValueError(
                "RegisterManifest requires 'bundle' — a pre-compiled registration bundle "
                "from ArtifactGenerator (contextcore.manifest.generators)"
            )

        project_id = bundle.get("project_id", "")
        tenant_id = bundle.get("tenant_id", project_id)
        project_secret = bundle.get("project_secret")

        from contextcore.authz import authorize
        from contextcore.discovery import register_project, verify_project_owner

        auth_ctx = await _get_verified_registration_auth_context(
            context,
            project_id=project_id,
            project_secret=project_secret,
        )
        decision = authorize(
            auth_ctx,
            registration_project_id=project_id,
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
        register_project(project_id, tenant_id, tools=[], project_secret=project_secret)
        bundle.pop("project_secret", None)

        # Hash Idempotency check
        if params.hash:
            is_matched = await self._check_manifest_hash(project_id, params.hash)
            if is_matched:
                logger.debug(
                    "Project '%s' manifest hash matched. Skipping re-registration.", project_id
                )
                from contextrouter.service.shield_client import _get_shield_url

                stream_secret = self._stream_secrets.get(project_id)
                return make_response(
                    payload={
                        "registered_tools": self._project_tools.get(project_id, []),
                        "graph": self._project_graphs.get(project_id, "").replace(
                            f"project:{project_id}:", ""
                        ),
                        "status": "ok",
                        "hash_matched": True,
                        "stream_secret": stream_secret,
                        "shield_url": _get_shield_url(),
                    },
                    trace_id=str(unit.trace_id),
                    provenance=list(unit.provenance) + ["router:register_manifest"],
                    security=unit.security,
                )

        # ── Store inline secrets (no-Shield fallback) ──────────────
        inline_secrets = bundle.pop("secrets", None)
        if inline_secrets:
            _project_secrets[project_id] = inline_secrets
            logger.info(
                "Stored %d inline API key(s) for project '%s' (no-Shield mode)",
                len(inline_secrets),
                project_id,
            )

        # De-register existing tools
        if project_id in self._project_tools:
            self._deregister_project(project_id)

        registered_tools: list[str] = []

        from contextrouter.service.payloads import GraphConfig, ToolConfig

        # Instantiate tools
        for tool_dict in bundle.get("tools", []):
            try:
                execution = tool_dict.get("execution", "router-local")
                tool_name = tool_dict.get("name")
                if execution == "federated":
                    logger.debug("Skipping local instantiation for federated tool %s", tool_name)
                    registered_tools.append(tool_name)
                    continue

                tool_def = ToolConfig(**tool_dict)
                tools = create_tool_from_config(
                    name=tool_def.name,
                    tool_type=tool_def.type,
                    description=tool_def.description,
                    config=tool_def.config,
                )
                from contextrouter.modules.tools import register_tool

                for tool_instance in tools:
                    register_tool(tool_instance, tenant=tenant_id)
                    registered_tools.append(tool_instance.name)
            except Exception as e:
                logger.error(
                    "Failed to create tool '%s' for project '%s': %s", tool_name, project_id, e
                )
                raise ValueError(f"Failed to create tool '{tool_name}': {e}") from e

        self._project_tools[project_id] = registered_tools

        graph_name = None
        graph_dict = bundle.get("graph")
        if graph_dict:
            graph_config = GraphConfig(
                name=graph_dict["id"],
                template=graph_dict.get("template"),
                config=graph_dict.get("config", {}),
            )
            graph_name = self._register_graph(project_id, graph_config)

        await self._persist_registration(project_id, bundle)

        if params.hash:
            await self._save_manifest_hash(project_id, params.hash)

        # Update registered tools list in redis
        if len(registered_tools) > 0:
            from contextcore.discovery import register_project

            register_project(project_id, tenant_id, tools=registered_tools)

        stream_secret = secrets.token_urlsafe(32)
        with self._stream_secrets_lock:
            self._stream_secrets[project_id] = stream_secret

        from contextrouter.service.shield_client import _get_shield_url

        response_payload = {
            "registered_tools": registered_tools,
            "graph": graph_name,
            "status": "ok",
            "hash_matched": False,
            "stream_secret": stream_secret,
            "shield_url": _get_shield_url(),
        }

        return make_response(
            payload=response_payload,
            trace_id=str(unit.trace_id),
            provenance=list(unit.provenance) + ["router:register_manifest"],
            security=unit.security,
        )

    @grpc_error_handler
    async def DeregisterTools(self, request, context):
        """Deregister project tools and graph.

        Security: Enforces tenant ownership — only the project owner
        can deregister their own tools.
        """
        unit = parse_unit(request)

        try:
            params = DeregisterToolsPayload(**unit.payload)
        except Exception as e:
            raise ValueError(f"Invalid DeregisterTools payload: {e}") from e

        from contextcore.authz import authorize

        auth_ctx = await _get_verified_registration_auth_context(
            context,
            project_id=params.project_id,
        )
        decision = authorize(
            auth_ctx,
            registration_project_id=params.project_id,
            tenant_id=params.project_id,
            service="router",
            rpc_name="DeregisterTools",
        )
        if decision.denied:
            raise PermissionError(
                f"Deregistration denied for project '{params.project_id}': {decision.reason}"
            )

        deregistered = self._deregister_project(params.project_id)
        await self._remove_persisted_registration(params.project_id)

        # Clean up stream secret (thread-safe)
        with self._stream_secrets_lock:
            self._stream_secrets.pop(params.project_id, None)

        return make_response(
            payload={"deregistered": deregistered, "status": "ok"},
            trace_id=str(unit.trace_id),
            provenance=list(unit.provenance) + ["router:deregister_tools"],
            security=unit.security,
        )

    def _register_graph(self, project_id: str, graph_config: object) -> str:
        """Register a graph from config.

        v1alpha runtime supports template-based graphs only.
        """
        from contextrouter.core.registry import graph_registry

        # Namespace the graph name to prevent replacing core system graphs
        original_name = graph_config.name
        name = f"project:{project_id}:{original_name}"

        if graph_config.template:
            template = graph_config.template
            config = graph_config.config

            if template == "sql_analytics":
                builder = self._build_sql_analytics_graph_factory(config)
            elif template == "gardener":
                from contextrouter.cortex.graphs.commerce.gardener.graph import (
                    build_gardener_graph,
                )

                def builder(_config=config):
                    return build_gardener_graph(_config)
            elif template == "dispatcher":
                from contextrouter.cortex.graphs.dispatcher_agent import (
                    build_dispatcher_graph,
                )

                builder = build_dispatcher_graph
            elif template == "rag_retrieval":
                from contextrouter.cortex.graphs.rag_retrieval.graph import (
                    build_graph as build_rag_graph,
                )

                builder = build_rag_graph
            elif template == "news_engine":
                from contextrouter.cortex.graphs.news_engine.graph import (
                    build_news_engine_graph,
                )

                builder = build_news_engine_graph
            else:
                raise ValueError(
                    f"Unknown graph template: {template}. "
                    f"Available: sql_analytics, gardener, dispatcher, rag_retrieval, news_engine"
                )

            # Prevent overwriting since it's already properly namespaced and deregistered first
            graph_registry.register(name, builder, overwrite=True)
            self._project_graphs[project_id] = name
            if isinstance(config, dict):
                self._project_configs[project_id] = config
            logger.info(
                "Registered graph '%s' (template=%s) for project '%s'",
                name,
                template,
                project_id,
            )
            return original_name

        elif graph_config.nodes and graph_config.edges:
            raise ValueError(
                "Declarative graph registration is not supported in v1alpha. "
                "Use a template-based graph."
            )
        else:
            raise ValueError("Graph config must have either 'template' or 'nodes'+'edges'")

    def _build_sql_analytics_graph_factory(self, config: dict):
        """Create a graph builder function for sql_analytics template."""

        def builder():
            from contextrouter.cortex.graphs.sql_analytics.builder import (
                build_sql_analytics_graph,
            )

            return build_sql_analytics_graph(config)

        return builder

    def _deregister_project(self, project_id: str) -> list[str]:
        """Remove all tools and graph for a project."""
        from contextrouter.modules.tools import deregister_tool

        deregistered: list[str] = []

        tool_names = self._project_tools.pop(project_id, [])
        for name in tool_names:
            if deregister_tool(name):
                deregistered.append(name)

        graph_name = self._project_graphs.pop(project_id, None)
        if graph_name:
            logger.info("Deregistered graph '%s' (project '%s')", graph_name, project_id)
            deregistered.append(f"graph:{graph_name}")

        return deregistered


__all__ = ["RegistrationMixin"]
