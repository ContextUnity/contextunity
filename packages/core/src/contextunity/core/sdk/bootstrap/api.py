"""SDK bootstrap entry point — ``register_and_start()``.
This module provides the single function that consumer projects call to
connect to ContextRouter.  It loads the ``contextunity.project.yaml``
manifest, compiles tool/prompt bindings, acquires a Shield session token
(when Shield is enabled), and opens the BiDi ``ToolExecutorStream``.
"""

from __future__ import annotations

import contextvars
import threading
from importlib import import_module
from typing import TYPE_CHECKING, Protocol, runtime_checkable

from contextunity.core.logging import get_contextunit_logger
from contextunity.core.manifest.helpers import parse_tool_ref as _parse_tool_binding
from contextunity.core.sdk.client import ExecutorLease, ProjectRuntime
from contextunity.core.sdk.streaming.bidi import StreamLoopControl
from contextunity.core.types import JsonDict, is_json_dict, is_object_list

from ..types import PromptMap, ToolHandler, ToolPayload
from .loop import bootstrap_loop
from .manifest import (
    attach_resolved_prompts_to_bundle,
    auto_resolve_prompt_refs,
    extract_node_prompts,
    load_manifest,
    resolve_prompt_refs,
    sanitize_router_registration_bundle,
    sign_prompt_integrity,
)

if TYPE_CHECKING:
    from collections.abc import Coroutine

    from contextunity.core.manifest import ContextUnityProject
    from contextunity.core.sdk.clients.router.async_client import RouterClient
    from contextunity.core.sdk.config import ProjectBootstrapConfig
    from contextunity.core.signing import AuthBackend

logger = get_contextunit_logger(__name__)
_ELECTION_MODULE = "contextunity.core.sdk.bootstrap.election"
_ACTIVE_BOOTSTRAP_RUNTIME: contextvars.ContextVar[ProjectRuntime | None] = contextvars.ContextVar(
    "contextunity_active_bootstrap_runtime", default=None
)


@runtime_checkable
class _ElectionModule(Protocol):
    def claim_executor_lease(self, *, project_id: str) -> ExecutorLease | None: ...


class _RuntimeBoundNoopLease:
    def __init__(self, runtime: ProjectRuntime) -> None:
        self.runtime = runtime
        self._released = False

    def release(self) -> None:
        self._released = True


class _IdempotentLease:
    def __init__(self, lease: ExecutorLease) -> None:
        self._lease = lease
        self._released = False
        self._lock = threading.Lock()

    def release(self) -> None:
        with self._lock:
            if self._released:
                return
            self._released = True
        self._lease.release()


def claim_executor_lease(*, project_id: str) -> ExecutorLease | None:
    """Claim project executor ownership from the optional election provider."""
    runtime = _ACTIVE_BOOTSTRAP_RUNTIME.get()
    if runtime is None:
        raise RuntimeError("Executor election requires an active project runtime")
    try:
        election = import_module(_ELECTION_MODULE)
    except ModuleNotFoundError as exc:
        if exc.name != _ELECTION_MODULE:
            raise
        return _RuntimeBoundNoopLease(runtime)
    if not isinstance(election, _ElectionModule):
        raise TypeError(f"{_ELECTION_MODULE} must define claim_executor_lease(project_id=...)")
    lease = election.claim_executor_lease(project_id=project_id)
    return _IdempotentLease(lease) if lease is not None else None


def register_and_start(
    *,
    config: ProjectBootstrapConfig | None = None,
    prompt_map: PromptMap | None = None,
    tool_handler: ToolHandler | None = None,
    background: bool = True,
    start_executor: bool = True,
    graceful_fallback: bool = True,
    manifest_path: str = "",
    router_url: str = "",
    project_id: str = "",
    project_runtime: ProjectRuntime | None = None,
) -> threading.Thread | None:
    """Register project manifest with Router and start BiDi stream executor.

    Args:
        config: Explicit ProjectBootstrapConfig. If None, loaded from env.
        prompt_map: Mappings of prompt names to their resolved text values.
        tool_handler: Custom tool handler callable. If None, builds from ToolRegistry.
        background: If True, executes the event loop in a background thread.
        start_executor: If False, perform auth/session setup and registration
            without starting the federated tool executor stream.
        graceful_fallback: If True, catches bootstrap errors and returns None.
        manifest_path: Custom path to the manifest file.
        router_url: Router gRPC URL override.
        project_id: Project identifier override.
        project_runtime: Shared Django project runtime used by framework integrations.

    Returns:
        threading.Thread | None: The background thread if started in background,
            otherwise None.

    Raises:
        ConfigurationError: If bootstrap fails and graceful_fallback is False.
    """
    try:
        runtime_token = _ACTIVE_BOOTSTRAP_RUNTIME.set(project_runtime) if project_runtime is not None else None
        try:
            return _register_and_start_impl(
                config=config,
                prompt_map=prompt_map,
                tool_handler=tool_handler,
                background=background,
                start_executor=start_executor,
                manifest_path=manifest_path,
                router_url=router_url,
                project_id=project_id,
                project_runtime=project_runtime,
            )
        finally:
            if runtime_token is not None:
                _ACTIVE_BOOTSTRAP_RUNTIME.reset(runtime_token)
    except Exception as e:
        if graceful_fallback:
            logger.error("Bootstrap failed: %s", e, exc_info=True)
            return None
        raise


def _register_and_start_impl(
    *,
    config: ProjectBootstrapConfig | None = None,
    prompt_map: PromptMap | None = None,
    tool_handler: ToolHandler | None = None,
    background: bool = True,
    start_executor: bool = True,
    manifest_path: str = "",
    router_url: str = "",
    project_id: str = "",
    project_runtime: ProjectRuntime | None = None,
) -> threading.Thread | None:
    """Internal registry logic.

    Args:
        config: Explicit ProjectBootstrapConfig. If None, loaded from env.
        prompt_map: Mappings of prompt names to their resolved text values.
        tool_handler: Custom tool handler callable. If None, builds from ToolRegistry.
        background: If True, executes the event loop in a background thread.
        start_executor: If False, skip the federated tool executor stream.
        manifest_path: Custom path to the manifest file.
        router_url: Router gRPC URL override.
        project_id: Project identifier override.
        project_runtime: Shared framework runtime for async bootstrap and executor RPCs.

    Returns:
        threading.Thread | None: The background thread if started in background,
            otherwise None.

    Raises:
        ConfigurationError: If configuration parameters are invalid.
    """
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

    manifest_dict_or_none = load_manifest(config.manifest_path)
    if manifest_dict_or_none is None:
        from contextunity.core.exceptions import ConfigurationError

        raise ConfigurationError(f"Failed to load manifest at {config.manifest_path}")
    manifest_dict: JsonDict = manifest_dict_or_none

    # Early-validate project section for identity (typed, before raw dict mutations)
    raw_project = manifest_dict.get("project")
    if not is_json_dict(raw_project):
        from contextunity.core.exceptions import ConfigurationError

        raise ConfigurationError("Manifest missing required 'project' section")

    try:
        from contextunity.core.manifest.models import ProjectSection

        project = ProjectSection.model_validate(raw_project)
    except Exception as e:
        from contextunity.core.exceptions import ConfigurationError

        raise ConfigurationError(f"Invalid project section: {e}") from e

    config.project_id = project.id

    from contextunity.core.manifest.tenants import resolve_project_allowed_tenants
    from contextunity.core.sdk.identity import set_project_identity

    allowed_tenants = resolve_project_allowed_tenants(project)
    set_project_identity(
        project_id=project.id,
        allowed_tenants=tuple(allowed_tenants),
    )

    if not prompt_map:
        # Auto-resolve prompt_ref values from project Python modules / YAML files
        prompt_map = auto_resolve_prompt_refs(manifest_dict, config.manifest_path)

    resolved_prompts = resolve_prompt_refs(manifest_dict, dict(prompt_map)) if prompt_map else ()

    sign_prompt_integrity(manifest_dict, config.project_id, resolved_prompts=resolved_prompts)

    try:
        from contextunity.core.manifest import ArtifactGenerator, ContextUnityProject

        manifest = ContextUnityProject.model_validate(manifest_dict)
    except Exception as e:
        from contextunity.core.exceptions import ConfigurationError

        raise ConfigurationError(f"Manifest validation failed: {str(e)}") from e

    resolve_toolkits(manifest)

    # Build the registry snapshot only after toolkit handlers have registered.
    if start_executor and tool_handler is None:
        from contextunity.core.sdk.tools import ToolRegistry

        tool_handler = ToolRegistry.build_handler()

    config.validate_service_urls(manifest)

    resolved_secrets = config.resolve_secrets(manifest)
    generator = ArtifactGenerator(manifest)
    shield_enabled = bool(manifest.services and manifest.services.shield and manifest.services.shield.enabled)

    prompts_for_shield = (
        extract_node_prompts(manifest_dict, resolved_prompts=resolved_prompts) if shield_enabled else {}
    )
    bundle = generator.generate_router_registration_bundle()
    if shield_enabled:
        sanitize_router_registration_bundle(bundle)
    else:
        attach_resolved_prompts_to_bundle(bundle, resolved_prompts)
    worker_bindings = generator.generate_worker_bindings()

    from contextunity.core.sdk.identity import set_required_services, set_worker_bindings

    set_worker_bindings(worker_bindings)

    # Cache enabled services for Shield auto-provisioning of session token permissions
    if manifest.services:
        svc_flags: dict[str, bool] = {}
        for svc_name in ("router", "brain", "worker", "shield"):
            svc: object = getattr(manifest.services, svc_name, None)
            if svc is not None:
                enabled_raw: object = getattr(svc, "enabled", False)
                if isinstance(enabled_raw, bool) and enabled_raw:
                    svc_flags[svc_name] = True
        set_required_services(svc_flags)

    if not bundle.enabled:
        from contextunity.core.exceptions import ConfigurationError

        raise ConfigurationError("Empty bundle — manifest has no router config")

    payload: ToolPayload = {"bundle": bundle.model_dump(exclude_none=True)}

    tool_names = _extract_stream_tool_names(bundle) if start_executor else []

    if shield_enabled:
        # In Shield mode, pass HMAC backend — the bootstrap loop will
        # acquire the Shield session token with retry.
        from contextunity.core.config import get_core_config
        from contextunity.core.signing import HmacBackend

        backend: AuthBackend = HmacBackend(
            project_id=config.project_id,
            project_secret=get_core_config().security.project_secret,
        )
    else:
        backend = config.get_auth_backend(shield_enabled=False)

    from contextunity.core.signing import set_signing_backend

    set_signing_backend(backend)

    if project_runtime is not None:
        lease = claim_executor_lease(project_id=config.project_id)
        if lease is None:
            logger.info("Project '%s' does not own the executor lease", config.project_id)
            return None
        from .loop import bootstrap_runtime_loop

        control = StreamLoopControl()

        def build_runtime_bootstrap(router_client: RouterClient) -> Coroutine[object, object, None]:
            return bootstrap_runtime_loop(
                router_client,
                config.router_url,
                config.project_id,
                payload,
                tool_names,
                tool_handler,
                resolved_secrets if shield_enabled else None,
                shield_enabled,
                config.shield_url,
                backend,
                prompts_for_shield,
                tuple(allowed_tenants),
                config.delivery_resume_window_seconds,
                config.delivery_max_cache_entries,
                config.delivery_max_message_bytes,
                control,
            )

        try:
            project_runtime.start_bootstrap(build_runtime_bootstrap, control=control, lease=lease)
        except Exception:
            lease.release()
            raise
        return None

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
        prompts_for_shield,
        tuple(allowed_tenants),
        config.delivery_resume_window_seconds,
        config.delivery_max_cache_entries,
        config.delivery_max_message_bytes,
    )

    if background:
        thread = threading.Thread(
            target=bootstrap_loop,
            args=bootstrap_args,
            daemon=True,
            name=f"cu-bootstrap-{config.project_id}",
        )
        thread.start()
        logger.info("Bootstrap started | project=%s router=%s", config.project_id, config.router_url)
        return thread
    else:
        bootstrap_loop(*bootstrap_args)
        return None


def resolve_toolkits(manifest: ContextUnityProject) -> None:
    """Resolve toolkit tools to qualified identities and register their handlers.

    Args:
        manifest: The loaded ContextUnityProject manifest.

    Raises:
        ToolkitResolutionError: If a toolkit is unknown, a bare federated alias
            matches multiple toolkit tools, candidates conflict, or a physical
            toolkit identity is already registered.

    Toolkit discovery and ToolkitRef exclude/override keys remain bare names.
    Graph maps include qualified identities and include bare aliases only when
    one discovered toolkit tool has that name. Agent nodes receive qualified
    allowlist entries for the methods in their node-local ToolkitRefs after
    exclusions and overrides are applied.
    """
    if not manifest.router or not manifest.router.graph:
        return

    from contextunity.core.manifest.models import RouterGraph, RouterNode, RouterNodeMeta, ToolkitOverride, ToolkitRef
    from contextunity.core.sdk.toolkit import FederatedToolkit, ToolConfig, ToolDefinition, ToolkitResolutionError

    # Collect global toolkit refs
    global_refs = manifest.router.toolkits or []
    graph_plans: list[tuple[str, RouterGraph, dict[str, tuple[str, str]], dict[int, dict[str, str]]]] = []
    planned_candidates: dict[str, tuple[str, str, ToolDefinition, ToolConfig]] = {}

    for graph_key, graph in manifest.router.graph.items():
        # Merge global, per-graph, and agent-node toolkit refs.
        node_refs: list[tuple[str | ToolkitRef, RouterNode | None]] = []
        for node in graph.nodes or []:
            agent_node = node if node.type == "agent" else None
            node_refs.extend((toolkit_ref, agent_node) for toolkit_ref in node.toolkits or [])
        graph_refs = [(toolkit_ref, None) for toolkit_ref in global_refs + (graph.toolkits or [])] + node_refs
        if not graph_refs:
            continue

        resolved_identities: dict[str, tuple[str, str]] = {}
        identity_plans: dict[str, tuple[str, ToolConfig]] = {}
        identities_by_bare_name: dict[str, set[str]] = {}
        planned_node_tools: dict[int, dict[str, str]] = {}

        for tk_ref_or_str, agent_node in graph_refs:
            # Normalize to ToolkitRef-like structure
            if isinstance(tk_ref_or_str, str):
                tk_name = tk_ref_or_str
                exclude: set[str] = set()
                overrides: dict[str, ToolkitOverride] = {}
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

                toolkit_tool_name = f"{tk_name}.{defn.name}"
                global_tool_name = toolkit_tool_name
                resolved_config = defn.config

                # Apply overrides natively to the definition if present
                override = overrides.get(defn.name)
                if override:
                    # Update config fields
                    cfg_update = override.model_dump(exclude_none=True)
                    if cfg_update:
                        resolved_config = defn.config.model_copy(update=cfg_update)
                        # Keep graph-specific override variants distinct within a toolkit identity.
                        global_tool_name = f"{toolkit_tool_name}_{graph_key}"

                identity_plan = (global_tool_name, resolved_config)
                existing_identity_plan = identity_plans.get(toolkit_tool_name)
                if existing_identity_plan is not None and existing_identity_plan != identity_plan:
                    raise ToolkitResolutionError(
                        f"Conflicting toolkit candidates for logical tool '{toolkit_tool_name}' "
                        + f"in graph '{graph_key}'"
                    )
                identity_plans.setdefault(toolkit_tool_name, identity_plan)
                resolved_identities.setdefault(toolkit_tool_name, (global_tool_name, tk_name))
                identities_by_bare_name.setdefault(defn.name, set()).add(toolkit_tool_name)
                if agent_node is not None:
                    planned_node_tools.setdefault(id(agent_node), {})[toolkit_tool_name] = global_tool_name
                candidate = (global_tool_name, tk_name, defn, resolved_config)
                existing_candidate = planned_candidates.get(global_tool_name)
                same_implementation = False
                if existing_candidate is not None:
                    existing_implementation = existing_candidate[2].implementation
                    candidate_implementation = defn.implementation
                    if existing_implementation is not None or candidate_implementation is not None:
                        same_implementation = existing_implementation is candidate_implementation
                    else:
                        same_implementation = existing_candidate[2].fn is defn.fn
                if existing_candidate is not None and (
                    existing_candidate[1] != tk_name
                    or existing_candidate[2].name != defn.name
                    or existing_candidate[3] != resolved_config
                    or not same_implementation
                ):
                    raise ToolkitResolutionError(
                        f"Conflicting toolkit candidates for physical tool '{global_tool_name}' in graph '{graph_key}'"
                    )
                planned_candidates.setdefault(global_tool_name, candidate)

        # Explicit toolkit identities are always available to Router. Bare aliases
        # are included only when one toolkit supplies that name.
        resolved_graph_tools = dict(resolved_identities)
        for bare_name, toolkit_identities in identities_by_bare_name.items():
            if len(toolkit_identities) == 1:
                toolkit_tool_name = next(iter(toolkit_identities))
                resolved_graph_tools[bare_name] = resolved_identities[toolkit_tool_name]

        # Validate all manifest references before changing the process-wide registry.
        for node in graph.nodes or []:
            node_bindings: list[str] = []
            if isinstance(node.tool_binding, str):
                node_bindings.append(node.tool_binding)
            elif isinstance(node.tool_binding, list):
                node_bindings.extend(node.tool_binding)

            for binding in [*node_bindings, *(node.tools or [])]:
                kind, tool_name = _parse_tool_binding(binding)
                if kind != "federated":
                    continue

                if "." in tool_name:
                    # Qualified refs unresolved by this process remain available downstream.
                    continue

                matches = identities_by_bare_name.get(tool_name, set())
                if len(matches) > 1:
                    qualified_names = ", ".join(f"federated:{name}" for name in sorted(matches))
                    raise ToolkitResolutionError(
                        f"Ambiguous bare federated tool '{tool_name}' in graph '{graph_key}'; "
                        + f"use one of: {qualified_names}"
                    )

        graph_plans.append((graph_key, graph, resolved_graph_tools, planned_node_tools))

    from contextunity.core.sdk.tools import FunctionTool, ToolRegistry

    existing_names = set(ToolRegistry.tool_names())
    collisions = sorted(existing_names.intersection(planned_candidates))
    if collisions:
        raise ToolkitResolutionError("Toolkit physical tool identity already registered: " + ", ".join(collisions))

    for global_tool_name, tk_name, defn, resolved_config in planned_candidates.values():
        defn.config = resolved_config
        setattr(defn.fn, "tool_config", resolved_config)
        ToolRegistry.register(FunctionTool(global_tool_name, defn.fn))
        logger.debug("Registered federated tool '%s' from toolkit '%s'", global_tool_name, tk_name)

    # Publish graph identities only after every planned handler has registered.
    for graph_key, graph, resolved_graph_tools, planned_node_tools in graph_plans:
        if resolved_graph_tools:
            tool_map = {
                logical_name: resolved_name
                for logical_name, (resolved_name, _toolkit_name) in resolved_graph_tools.items()
            }
            graph.set_federated_tool_map(tool_map)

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

        # Agent allowlists are graph execution input. Publish only toolkit methods
        # referenced by each node after the complete graph has passed preflight.
        for node in graph.nodes or []:
            node_tool_map = planned_node_tools.get(id(node), {})
            if not node_tool_map:
                continue

            existing_tools = list(node.tools or [])
            explicitly_allowed: set[str] = set()
            for binding in existing_tools:
                kind, tool_name = _parse_tool_binding(binding)
                if kind != "federated":
                    continue
                resolved = resolved_graph_tools.get(tool_name)
                explicitly_allowed.add(resolved[0] if resolved else tool_name)

            merged_tools = list(dict.fromkeys(existing_tools))
            merged_tool_refs = set(merged_tools)
            for logical_name, physical_name in sorted(node_tool_map.items()):
                if physical_name in explicitly_allowed:
                    continue
                qualified_ref = f"federated:{logical_name}"
                if qualified_ref not in merged_tool_refs:
                    merged_tools.append(qualified_ref)
                    merged_tool_refs.add(qualified_ref)
            node.tools = merged_tools


def _extract_stream_tool_names(bundle: object) -> list[str]:
    """Return project-side BiDi tool names from graph-scoped bundle config."""
    names: set[str] = set()
    graph_raw: object = getattr(bundle, "graph", {})
    if not is_json_dict(graph_raw):
        return []

    for graph_entry in graph_raw.values():
        if not is_json_dict(graph_entry):
            continue
        config = graph_entry.get("config")
        if not is_json_dict(config):
            continue
        federated_tools = config.get("federated_tools")
        if not is_object_list(federated_tools):
            continue
        for raw_tool in federated_tools:
            if not is_json_dict(raw_tool):
                continue
            name = raw_tool.get("name")
            if isinstance(name, str) and name:
                names.add(name)

    return sorted(names)
