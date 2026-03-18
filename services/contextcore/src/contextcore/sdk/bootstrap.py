"""ContextUnity SDK — Project Bootstrap.

Single-function registration for ContextUnity projects.
Replaces ~500 lines of boilerplate in project apps.py + stream_executor.py.

Usage (Django):

    from contextcore.sdk.bootstrap import register_and_start
    from contextcore.sdk.config import ProjectBootstrapConfig

    class ChatConfig(AppConfig):
        def ready(self):
            config = ProjectBootstrapConfig.from_env(
                manifest_path="contextunity.project.yaml",
            )
            register_and_start(
                config=config,
                prompt_map={
                    "src/chat/prompts.py::PLANNER_PROMPT": PLANNER_PROMPT,
                    "src/chat/prompts.py::DB_SCHEMA": DB_SCHEMA,
                    ...
                },
                tool_handler=my_tool_handler,
            )

After bootstrap, project code can use the cached identity:

    from contextcore.sdk.identity import get_project_id, get_tenant_id

    token = ContextToken(
        token_id=f"{get_project_id()}-service",
        allowed_tenants=(get_tenant_id(),),
    )

This single call:
  1. Reads and validates the manifest YAML
  2. Caches project_id + tenant_id from manifest (get_project_id/get_tenant_id)
  3. Resolves prompt_ref / prompt_variants_ref from prompt_map
  4. Resolves tool config refs (e.g. schema_description_ref)
  5. Compiles per-node data into the flat config via ArtifactGenerator
  6. Sends RegisterManifest gRPC to Router
  7. Starts BiDi stream executor in a background daemon thread
  8. Handles reconnection with exponential backoff
"""

from __future__ import annotations

import threading
import time
from typing import TYPE_CHECKING, Any, Callable

from contextcore.logging import get_context_unit_logger

if TYPE_CHECKING:
    from contextcore.sdk.config import ProjectBootstrapConfig
    from contextcore.sdk.stream import FederatedToolCallContext
    from contextcore.security.protocols import AuthBackend

logger = get_context_unit_logger(__name__)

# ── Constants ──
_REGISTRATION_TIMEOUT = 15
_TOKEN_TTL_REGISTER = 300  # 5 min


# ---------------------------------------------------------------------------
# Public API
# ---------------------------------------------------------------------------


def register_and_start(
    *,
    config: ProjectBootstrapConfig | None = None,
    prompt_map: dict[str, Any] | None = None,
    tool_handler: Callable[[str, dict, FederatedToolCallContext], dict] | None = None,
    background: bool = True,
    # Legacy params — used if config is not provided
    manifest_path: str = "",
    router_url: str = "",
    project_id: str = "",
) -> threading.Thread | None:
    """Register project manifest with Router and start BiDi stream executor.

    This is the single entry point for ContextUnity project bootstrap.

    Args:
        config: Validated ProjectBootstrapConfig. Preferred way — all params
            in one validated object. If not provided, falls back to
            manifest_path/router_url/project_id params.
        prompt_map: Maps prompt_ref strings to actual prompt values.
        tool_handler: Project-provided callback:
            ``(tool_name, args_dict, auth_context) -> result_dict``.
        background: If True (default), run in a background daemon thread.

    Returns:
        Background thread (if background=True), or None.
    """
    # Build config if not provided
    if config is None:
        from contextcore.sdk.config import ProjectBootstrapConfig

        config = ProjectBootstrapConfig(
            project_id=project_id,
            router_url=router_url,
            manifest_path=manifest_path or "contextunity.project.yaml",
        )

    if not config.router_url:
        logger.warning("router_url not set — skipping ContextUnity registration")
        return None

    # Load and prepare manifest early (fail fast on bad YAML)
    manifest_dict = _load_manifest(config.manifest_path)
    if manifest_dict is None:
        return None

    # Enforce manifest as the single source of truth for project identity
    project_section = manifest_dict.get("project")
    if not project_section or not isinstance(project_section, dict) or "id" not in project_section:
        logger.error("Manifest missing required 'project.id' field")
        return None
    config.project_id = project_section["id"]

    # Cache project identity globally — project code uses get_project_id() / get_tenant_id()
    # instead of env vars or Django settings.
    from contextcore.sdk.identity import set_project_identity

    set_project_identity(
        project_id=project_section["id"],
        tenant_id=project_section.get("tenant", project_section["id"]),
    )

    # Resolve prompt refs into config
    if prompt_map:
        _resolve_prompt_refs(manifest_dict, prompt_map, config.project_id)

    # Validate manifest
    try:
        from contextcore.manifest import ArtifactGenerator, ContextUnityProject

        manifest = ContextUnityProject.model_validate(manifest_dict)
    except Exception as e:
        logger.error("Manifest validation failed: %s", e)
        return None

    # Validate service URLs against manifest
    try:
        config.validate_service_urls(manifest)
    except ValueError as e:
        logger.error("Config validation failed: %s", e)
        return None

    # Resolve secrets via config (validated, not raw os.environ.get)
    resolved_secrets = config.resolve_secrets(manifest)

    # Compile manifest into runtime bindings locally.
    generator = ArtifactGenerator(manifest)
    bundle = generator.generate_router_registration_bundle(resolved_secrets=resolved_secrets)
    worker_bindings = generator.generate_worker_bindings()

    from contextcore.sdk.identity import set_worker_bindings

    set_worker_bindings(worker_bindings)

    if not bundle:
        logger.warning("Empty bundle — manifest has no router config")
        return None

    # Determine Shield mode from manifest
    shield_enabled = manifest.services and manifest.services.shield and manifest.services.shield.enabled

    # Secret routing:
    #   Shield ON  → secrets go ONLY to Shield (never in bundle)
    #   Shield OFF → secrets stay inline in bundle (dev/staging/open-source)
    if resolved_secrets and not shield_enabled:
        bundle["secrets"] = resolved_secrets
        logger.warning(
            "Shield disabled — %d API key(s) included inline in bundle (insecure). "
            "Enable Shield in manifest for production use.",
            len(resolved_secrets),
        )

    payload = {"bundle": bundle}

    # Extract tool names for the stream executor
    tool_names = []
    if manifest.router and manifest.router.tools:
        for item in manifest.router.tools:
            if hasattr(item, "tools"):
                for t in item.tools:
                    if t.execution == "federated" or item.execution == "federated":
                        tool_names.append(t.name)
            elif getattr(item, "execution", None) == "federated":
                tool_names.append(item.name)

    backend = config.get_auth_backend()

    # Cache globally so SDK clients can call get_signing_backend() without args
    from contextcore.signing import set_signing_backend

    set_signing_backend(backend)

    # Pass shield_enabled + secrets for Shield sync in bootstrap loop
    bootstrap_args = (
        config.router_url,
        config.project_id,
        payload,
        tool_names,
        tool_handler,
        resolved_secrets if shield_enabled else None,
        shield_enabled,
        config.shield_url,
        backend,
    )

    if background:
        thread = threading.Thread(
            target=_bootstrap_loop,
            args=bootstrap_args,
            daemon=True,
            name=f"cu-bootstrap-{config.project_id}",
        )
        thread.start()
        logger.info("Bootstrap started | project=%s router=%s", config.project_id, config.router_url)
        return thread
    else:
        _bootstrap_loop(*bootstrap_args)
        return None


# ---------------------------------------------------------------------------
# Manifest Loading & Resolution
# ---------------------------------------------------------------------------


def _load_manifest(manifest_path: str) -> dict | None:
    """Load and return manifest dict from YAML file."""
    import yaml

    try:
        with open(manifest_path, encoding="utf-8") as f:
            return yaml.safe_load(f)
    except FileNotFoundError:
        logger.error("Manifest not found: %s", manifest_path)
        return None
    except Exception as e:
        logger.error("Failed to read manifest %s: %s", manifest_path, e)
        return None


def _resolve_prompt_refs(
    manifest_dict: dict,
    prompt_map: dict[str, Any],
    project_id: str,
) -> None:
    """Resolve prompt_ref and config refs in-place inside the manifest dict.

    For each graph node with a prompt_ref, looks up the value in prompt_map
    and injects it into graph.config as {node_name}_prompt.

    For tool configs with _ref suffixes, resolves them similarly.
    """
    router = manifest_dict.get("router", {})
    graph = router.get("graph", {})

    # Ensure config dict exists
    if "config" not in graph or not graph["config"]:
        graph["config"] = {}

    # Resolve node prompt_ref → config
    for node in graph.get("nodes", []):
        node_name = node.get("name")
        if not node_name:
            continue

        prompt_ref = node.get("prompt_ref")
        if prompt_ref and prompt_ref in prompt_map:
            graph["config"][f"{node_name}_prompt"] = prompt_map[prompt_ref]

        variants_ref = node.get("prompt_variants_ref")
        if variants_ref and variants_ref in prompt_map:
            graph["config"][f"{node_name}_sub_prompts"] = prompt_map[variants_ref]

    # Resolve tool config _ref fields
    for tool in router.get("tools", []):
        tool_config = tool.get("config", {})

        # Find and resolve any field ending in _ref
        ref_keys = [k for k in tool_config if k.endswith("_ref")]
        for ref_key in ref_keys:
            ref_value = tool_config.pop(ref_key)
            if ref_value in prompt_map:
                # schema_description_ref → schema_description
                target_key = ref_key[:-4]  # strip "_ref"
                tool_config[target_key] = prompt_map[ref_value]

        # Always inject project_id
        tool_config["project_id"] = project_id


# ---------------------------------------------------------------------------
# Registration
# ---------------------------------------------------------------------------


def _do_register(
    router_url: str,
    project_id: str,
    payload: dict,
    backend: AuthBackend,
) -> tuple[str, str]:
    """Send RegisterManifest gRPC to Router.

    Returns:
        (stream_secret, shield_url) tuple.

    Raises:
        Exception on gRPC failure.
    """
    from contextcore import ContextUnit, context_unit_pb2, router_pb2_grpc
    from contextcore.grpc_utils import create_channel_sync
    from contextcore.sdk.models import SecurityScopes
    from contextcore.token_utils import create_grpc_metadata_with_token
    from contextcore.tokens import ContextToken

    token = ContextToken(
        token_id=f"{project_id}-service",
        permissions=(
            "tools:register",
            f"tools:register:{project_id}",
        ),
        allowed_tenants=(project_id,),
        exp_unix=time.time() + _TOKEN_TTL_REGISTER,
    )
    metadata = create_grpc_metadata_with_token(token, backend=backend)

    channel = create_channel_sync(router_url)
    try:
        stub = router_pb2_grpc.RouterServiceStub(channel)

        # Open Source mode requires HMAC secret to verify tokens in router
        from contextcore.signing import HmacBackend

        if isinstance(backend, HmacBackend) and "bundle" in payload:
            payload["bundle"]["project_secret"] = backend.secret

        unit = ContextUnit(
            payload=payload,
            provenance=[f"{project_id}:register_manifest"],
            security=SecurityScopes(write=[f"tools:register:{project_id}"]),
        )
        pb = unit.to_protobuf(context_unit_pb2)
        response = stub.RegisterManifest(pb, metadata=metadata, wait_for_ready=True, timeout=_REGISTRATION_TIMEOUT)

        result = dict(response.payload)

        # Parse registered tools for logging
        raw_tools = result.get("registered_tools", [])
        if hasattr(raw_tools, "values"):
            tool_list = [v.string_value for v in raw_tools.values]
        elif isinstance(raw_tools, list):
            tool_list = [str(t) for t in raw_tools]
        else:
            tool_list = [str(raw_tools)]

        graph_name = result.get("graph", "none")
        secret = str(result.get("stream_secret", ""))
        shield_url = str(result.get("shield_url", ""))

        logger.info(
            "Registered | tools=[%s] graph=%s shield=%s",
            ", ".join(tool_list),
            graph_name,
            shield_url or "none",
        )
        return secret, shield_url
    finally:
        channel.close()


# ---------------------------------------------------------------------------
# Bootstrap Loop (registration → stream handoff)
# ---------------------------------------------------------------------------


def _bootstrap_loop(
    router_url: str,
    project_id: str,
    payload: dict,
    tool_names: list[str],
    tool_handler: Callable[[str, dict, FederatedToolCallContext], dict] | None,
    resolved_secrets: dict[str, str] | None = None,
    shield_enabled: bool = False,
    shield_url: str = "",
    backend: AuthBackend | None = None,
) -> None:
    """Main bootstrap: [Shield sync] → register → stream loop.

    If shield_enabled:
      - Secrets are synced to Shield BEFORE registration
      - Bundle sent to Router contains NO secrets
      - If Shield sync fails → CRITICAL error, abort bootstrap
    If not shield_enabled:
      - Secrets are already inline in bundle (set by register_and_start)
      - Router stores them in _project_secrets
    """
    from .stream import run_stream_loop

    # Step 1: Sync secrets to Shield (if enabled) — BEFORE registration
    if resolved_secrets and shield_enabled:
        if not shield_url:
            logger.critical(
                "Shield is enabled in manifest but shield_url is not configured. "
                "Set CONTEXTSHIELD_GRPC_URL in env or config. Aborting bootstrap."
            )
            return

        try:
            synced = _put_secrets_to_shield(project_id, resolved_secrets, shield_url, backend)
            logger.info(
                "Synced %d API key(s) to Shield: %s",
                len(synced),
                ", ".join(synced),
            )
        except Exception as e:
            logger.critical(
                "Shield sync FAILED for project '%s': %s. "
                "Shield is enabled in manifest — secrets must reach Shield. "
                "Aborting bootstrap.",
                project_id,
                e,
            )
            return

    # Step 2: Register bundle with Router
    logger.info("Registering with Router at %s...", router_url)
    try:
        stream_secret, _shield_url = _do_register(router_url, project_id, payload, backend)
    except Exception as e:
        logger.error("Registration failed: %s", e)
        return

    if not stream_secret:
        logger.warning("No stream_secret returned — stream auth may fail. Check Router security config.")

    # Step 3: Stream executor loop with reconnection
    if not tool_names:
        logger.info("No federated tools — skipping stream executor")
        return

    if not tool_handler:
        logger.warning(
            "No tool_handler provided — stream executor has no tool to run. Pass tool_handler= to register_and_start()."
        )
        return

    def re_register():
        """Re-register on reconnect — returns new stream_secret."""
        return _do_register(router_url, project_id, payload, backend)

    run_stream_loop(
        router_url=router_url,
        project_id=project_id,
        tool_names=tool_names,
        tool_handler=tool_handler,
        register_fn=re_register,
        stream_secret=stream_secret,
        backend=backend,
    )


def _put_secrets_to_shield(
    project_id: str,
    secrets: dict[str, str],
    shield_url: str,
    backend: AuthBackend | None,
) -> list[str]:
    """Send API keys to Shield via PutSecret gRPC. Returns list of synced providers."""
    from contextcore import ContextUnit, context_unit_pb2, shield_pb2_grpc
    from contextcore.grpc_utils import create_channel_sync
    from contextcore.sdk.models import SecurityScopes
    from contextcore.token_utils import create_grpc_metadata_with_token
    from contextcore.tokens import ContextToken

    token = ContextToken(
        token_id=f"{project_id}-shield-sync",
        permissions=(
            "shield:put_secret",
            "shield:secrets:write",
        ),
        allowed_tenants=(project_id,),
        exp_unix=time.time() + _TOKEN_TTL_REGISTER,
    )
    metadata = create_grpc_metadata_with_token(token, backend=backend)

    channel = create_channel_sync(shield_url)
    synced: list[str] = []
    failed: list[tuple[str, Exception]] = []
    try:
        stub = shield_pb2_grpc.ShieldServiceStub(channel)
        for provider, api_key in secrets.items():
            shield_path = f"{project_id}/api_keys/{provider}"
            try:
                unit = ContextUnit(
                    payload={
                        "path": shield_path,
                        "value": api_key,
                        "tenant_id": project_id,
                        "created_by": f"{project_id}:sdk_bootstrap",
                        "tags": {"type": "llm_api_key", "provider": provider},
                    },
                    provenance=[f"{project_id}:sdk_bootstrap:put_secret"],
                    security=SecurityScopes(write=["secrets:write"]),
                )
                stub.PutSecret(
                    unit.to_protobuf(context_unit_pb2),
                    metadata=metadata,
                    timeout=5,
                )
                synced.append(provider)
            except Exception as e:
                failed.append((provider, e))
    finally:
        channel.close()

    if failed:
        detail = "; ".join(f"{p}: {e}" for p, e in failed)
        raise RuntimeError(f"Shield sync incomplete — {len(failed)}/{len(secrets)} provider(s) failed: {detail}")

    return synced
