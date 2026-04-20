from __future__ import annotations

import threading
from typing import TYPE_CHECKING, Any, Callable

from contextunity.core.logging import get_contextunit_logger

from .loop import _bootstrap_loop
from .manifest import _auto_resolve_prompt_refs, _load_manifest, _resolve_prompt_refs, _sign_prompt_integrity

if TYPE_CHECKING:
    from contextunity.core.sdk.config import ProjectBootstrapConfig
    from contextunity.core.sdk.streaming.bidi import FederatedToolCallContext

logger = get_contextunit_logger(__name__)


def _parse_tool_binding(binding: str) -> tuple[str, str]:
    """Parse namespaced tool binding into kind and local name."""
    value = binding.strip()
    if value.startswith("federated:"):
        return "federated", value[len("federated:") :]
    if value.startswith("platform:"):
        return "platform", value[len("platform:") :]
    return "", value


def register_and_start(
    *,
    config: ProjectBootstrapConfig | None = None,
    prompt_map: dict[str, Any] | None = None,
    tool_handler: Callable[[str, dict[str, Any], FederatedToolCallContext], dict[str, Any]] | None = None,
    background: bool = True,
    graceful_fallback: bool = True,
    manifest_path: str = "",
    router_url: str = "",
    project_id: str = "",
) -> threading.Thread | None:
    """Register project manifest with Router and start BiDi stream executor.

    This is the single entry point for ContextUnity project bootstrap.
    """
    try:
        return _register_and_start_impl(
            config=config,
            prompt_map=prompt_map,
            tool_handler=tool_handler,
            background=background,
            manifest_path=manifest_path,
            router_url=router_url,
            project_id=project_id,
        )
    except Exception as e:
        if graceful_fallback:
            logger.error("ContextUnity Bootstrap Failed: %s", str(e))
            return None
        raise


def _register_and_start_impl(
    *,
    config: ProjectBootstrapConfig | None = None,
    prompt_map: dict[str, Any] | None = None,
    tool_handler: Callable[[str, dict[str, Any], FederatedToolCallContext], dict[str, Any]] | None = None,
    background: bool = True,
    manifest_path: str = "",
    router_url: str = "",
    project_id: str = "",
) -> threading.Thread | None:
    """Internal registry logic."""
    # Auto-wire ToolRegistry if no explicit handler given
    if tool_handler is None:
        from contextunity.core.sdk.tools import ToolRegistry

        tool_handler = ToolRegistry.build_handler()
    if config is None:
        from contextunity.core.sdk.config import ProjectBootstrapConfig

        config = ProjectBootstrapConfig.from_env(
            project_id=project_id,
            manifest_path=manifest_path or "contextunity.project.yaml",
        )
        if router_url:
            config.router_url = router_url

    if not config.router_url:
        logger.warning("router_url not set — skipping ContextUnity registration")
        return None

    manifest_dict = _load_manifest(config.manifest_path)
    if manifest_dict is None:
        from contextunity.core.exceptions import ConfigurationError

        raise ConfigurationError(f"Failed to load manifest at {config.manifest_path}")

    project_section = manifest_dict.get("project")
    if not project_section or not isinstance(project_section, dict) or "id" not in project_section:
        from contextunity.core.exceptions import ConfigurationError

        raise ConfigurationError("Manifest missing required 'project.id' field")
    config.project_id = project_section["id"]

    from contextunity.core.sdk.identity import set_project_identity

    set_project_identity(
        project_id=project_section["id"],
        tenant_id=project_section.get("tenant", project_section["id"]),
    )

    if not prompt_map:
        # Auto-resolve prompt_ref values from project Python modules / YAML files
        prompt_map = _auto_resolve_prompt_refs(manifest_dict, config.manifest_path)

    if prompt_map:
        _resolve_prompt_refs(manifest_dict, prompt_map)

    _sign_prompt_integrity(manifest_dict, config.project_id)

    try:
        from contextunity.core.manifest import ArtifactGenerator, ContextUnityProject

        manifest = ContextUnityProject.model_validate(manifest_dict)
    except Exception as e:
        from contextunity.core.exceptions import ConfigurationError

        raise ConfigurationError(f"Manifest validation failed: {str(e)}") from e

    _resolve_toolkits(manifest)

    try:
        config.validate_service_urls(manifest)
    except ValueError as e:
        from contextunity.core.exceptions import ConfigurationError

        raise ConfigurationError(f"Config validation failed: {str(e)}") from e

    resolved_secrets = config.resolve_secrets(manifest)

    if manifest.router and manifest.router.policy and manifest.router.policy.langfuse:
        lf = manifest.router.policy.langfuse
        if lf.tracing_enabled is not None:
            from contextunity.core.config import get_core_config

            get_core_config().langfuse_enabled = lf.tracing_enabled

    generator = ArtifactGenerator(manifest)
    bundle = generator.generate_router_registration_bundle()
    worker_bindings = generator.generate_worker_bindings()

    from contextunity.core.sdk.identity import set_required_services, set_worker_bindings

    set_worker_bindings(worker_bindings)

    # Cache enabled services for Shield auto-provisioning of session token permissions
    if manifest.services:
        svc_flags: dict[str, bool] = {}
        for svc_name in ("router", "brain", "worker", "shield", "zero"):
            svc = getattr(manifest.services, svc_name, None)
            if svc and svc.enabled:
                svc_flags[svc_name] = True
        set_required_services(svc_flags)

    if not bundle:
        from contextunity.core.exceptions import ConfigurationError

        raise ConfigurationError("Empty bundle — manifest has no router config")

    shield_enabled = bool(manifest.services and manifest.services.shield and manifest.services.shield.enabled)

    if resolved_secrets and not shield_enabled:
        bundle["secrets"] = resolved_secrets
        logger.warning(
            "Shield disabled — %d API key(s) included inline in bundle (insecure). "
            "Enable Shield in manifest for production use.",
            len(resolved_secrets),
        )

    payload = {"bundle": bundle}

    tool_names: list[str] = []
    if manifest.router:
        federated_names: set[str] = set()
        for graph in manifest.router.graph.values():
            for node in graph.nodes or []:
                bindings = node.tool_binding if isinstance(node.tool_binding, list) else [node.tool_binding]
                for binding in bindings:
                    if not isinstance(binding, str):
                        continue
                    kind, tool_name = _parse_tool_binding(binding)
                    if kind == "federated" and tool_name:
                        federated_names.add(tool_name)
        tool_names = sorted(federated_names)

    backend = config.get_auth_backend(shield_enabled=shield_enabled)

    from contextunity.core.signing import set_signing_backend

    set_signing_backend(backend)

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


def _resolve_toolkits(manifest) -> None:
    """Read toolkits from manifest and instantiate them, registering bound methods as tools."""
    if not manifest.router:
        return

    from contextunity.core.manifest.models import RouterNodeMeta
    from contextunity.core.sdk.toolkit import FederatedToolkit, ToolkitResolutionError
    from contextunity.core.sdk.tools import ToolRegistry

    # Collect global toolkit refs
    global_refs = manifest.router.toolkits or []

    for graph_key, graph in manifest.router.graph.items():
        # Merge global and per-graph toolkits
        graph_refs = global_refs + (graph.toolkits or [])
        if not graph_refs:
            continue

        resolved_graph_tools: dict[str, tuple[str, str]] = {}

        for tk_ref_or_str in graph_refs:
            # Normalize to ToolkitRef-like structure
            if isinstance(tk_ref_or_str, str):
                tk_name = tk_ref_or_str
                exclude = set()
                overrides = {}
            else:
                tk_name = tk_ref_or_str.name
                exclude = set(tk_ref_or_str.exclude or [])
                overrides = tk_ref_or_str.overrides or {}

            try:
                tk_class = FederatedToolkit.resolve(tk_name)
            except ToolkitResolutionError as e:
                # Fail-closed semantic
                raise ToolkitResolutionError(
                    f"Failed to resolve toolkit '{tk_name}' for graph '{graph_key}': {e}"
                ) from e

            # Discover all methods
            discovered = tk_class.discover_tools()

            for defn in discovered.values():
                if defn.name in exclude:
                    continue

                # Prepare the flat global name
                global_tool_name = defn.name

                # Apply overrides natively to the definition if present
                override = overrides.get(defn.name)
                if override:
                    # Update config fields
                    cfg_update = override.model_dump(exclude_none=True)
                    if cfg_update:
                        defn.config = defn.config.model_copy(update=cfg_update)
                        # We use a graph-specific name to store overridden variants to prevent global scope pollution
                        global_tool_name = f"{defn.name}_{graph_key}"

                resolved_graph_tools[defn.name] = (global_tool_name, tk_name)

                # Register in the global ToolRegistry using the (possibly graph-specific) name
                try:
                    # Inject configuration overrides dynamically to the execution
                    # To strictly respect the override at execution time, we attach the modified config
                    defn.fn._tool_config = defn.config
                    ToolRegistry.register(global_tool_name, defn.fn)
                    logger.debug("Registered federated tool '%s' from toolkit '%s'", global_tool_name, tk_name)
                except ValueError:
                    # If it's already registered globally, we can silently skip since the handler is reused
                    pass

        # Inject resolver metadata into graph nodes that bind toolkit tools.
        for node in graph.nodes or []:
            if not isinstance(node.tool_binding, str):
                continue
            kind, tool_name = _parse_tool_binding(node.tool_binding)
            if kind != "federated":
                continue
            resolved = resolved_graph_tools.get(tool_name)
            if not resolved:
                continue
            handler_name, toolkit_name = resolved
            existing_meta = node.meta.model_dump(exclude_none=True) if node.meta else {}
            if "handler" not in existing_meta:
                existing_meta["handler"] = handler_name
            if "source" not in existing_meta:
                existing_meta["source"] = "toolkit"
            if "toolkit" not in existing_meta:
                existing_meta["toolkit"] = toolkit_name
            node.meta = RouterNodeMeta.model_validate(existing_meta)
