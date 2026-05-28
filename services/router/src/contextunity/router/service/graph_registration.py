"""Graph registration helpers for RegisterManifest."""

from __future__ import annotations

from typing import Any

from contextunity.core import get_contextunit_logger
from contextunity.core.exceptions import ConfigurationError, SecurityError
from contextunity.core.manifest.helpers import parse_tool_ref as _parse_tool_binding

from contextunity.router.core.exceptions import RouterGraphBuilderError
from contextunity.router.service.payloads import GraphEntry

logger = get_contextunit_logger(__name__)


def _validate_template_federated_tools(
    template_name: str,
    available_tools: set[str],
    resolved_tools: dict[str, str] | None = None,
) -> None:
    """Validate that all federated tools required by a YAML template are registered.

    Args:
        template_name: YAML template identifier to load and inspect.
        available_tools: Tool names currently registered for the project.
        resolved_tools: Optional logical-to-actual name mapping for aliased tools.

    Raises:
        ConfigurationError: If required federated tools are missing.
    """
    from contextunity.router.cortex.compiler.template_loader import load_template

    template = load_template(template_name)
    required: set[str] = set()
    for node in template.nodes:
        if node.type != "tool" or not node.tool_binding:
            continue
        kind, tool_name = _parse_tool_binding(node.tool_binding)
        if kind == "federated" and tool_name:
            required.add(tool_name)

    resolved_tools = resolved_tools or {}
    satisfied = set(available_tools)
    for logical_name, actual_name in resolved_tools.items():
        if actual_name in available_tools:
            satisfied.add(logical_name)

    missing = required - satisfied
    if missing:
        raise ConfigurationError(
            message=(
                f"Template '{template_name}' requires federated tools not registered "
                f"by toolkits or explicit tool bindings: {sorted(missing)}. "
                f"Available: {sorted(satisfied)}."
            ),
        )


def _federated_tool_map(config: dict[str, Any] | None) -> dict[str, str] | None:
    """Extract the ``federated_tool_map`` from graph config, if present.

    Args:
        config: Graph configuration dict (may be ``None``).

    Returns:
        Logical-to-actual tool name mapping, or ``None``.
    """
    if not isinstance(config, dict):
        return None
    resolved = config.get("federated_tool_map")
    return resolved if isinstance(resolved, dict) else None


def _compile_yaml_graph(
    *,
    project_id: str,
    registry_name: str,
    template_name: str,
    template_label: str,
    config: dict[str, Any] | None,
    overrides: dict[str, dict[str, Any]],
):
    """Build and register a graph from a YAML template definition."""
    try:
        from contextunity.router.cortex.compiler.builder import build_from_template
        from contextunity.router.cortex.compiler.types import ProjectManifest

        manifest = ProjectManifest(**config) if config else None

        workflow = build_from_template(
            template_name=template_name,
            overrides=overrides,
            config=manifest,
        )
        compiled_graph = workflow.compile()
    except (ConfigurationError, RouterGraphBuilderError, SecurityError):
        logger.exception(
            "Failed to compile yaml template '%s' (%s) for project '%s'. Registry left unchanged.",
            template_name,
            template_label,
            project_id,
        )
        raise

    def builder(_compiled=compiled_graph):
        """Return the pre-compiled graph (closure captures the instance)."""
        return _compiled

    from contextunity.router.core.registry import graph_registry

    graph_registry.register(registry_name, builder, overwrite=True)
    logger.info(
        "Registered yaml graph '%s' (template=%s) for project '%s' (atomic)",
        registry_name,
        template_label,
        project_id,
    )
    return registry_name


def _register_yaml_graph(
    project_id: str,
    registry_name: str,
    graph_config: GraphEntry,
    *,
    template_name: str,
    template_label: str,
    available_tools: set[str],
) -> str:
    """Validate federated tools and compile a YAML template graph.

    Args:
        project_id: Owning project identifier.
        registry_name: Namespaced registry key.
        graph_config: Graph entry with template and optional overrides.
        template_name: YAML template name to load.
        template_label: Human-readable label for logging.
        available_tools: Currently registered tool names for the project.

    Returns:
        The registered graph's registry name.
    """
    overrides = getattr(graph_config, "overrides", None) or {}
    _validate_template_federated_tools(
        template_name,
        available_tools,
        _federated_tool_map(graph_config.config),
    )
    return _compile_yaml_graph(
        project_id=project_id,
        registry_name=registry_name,
        template_name=template_name,
        template_label=template_label,
        config=graph_config.config,
        overrides=overrides,
    )


def _register_local_graph(project_id: str, registry_name: str, graph_config: GraphEntry) -> str:
    """Compile and register an inline (nodes/edges) graph definition.

    Args:
        project_id: Owning project identifier.
        registry_name: Namespaced registry key.
        graph_config: Graph entry with inline ``nodes`` and ``edges``.

    Returns:
        The registered graph's registry name.
    """
    try:
        from contextunity.router.cortex.compiler.builder import build_local_graph
        from contextunity.router.cortex.compiler.types import (
            CompilerEdgeSpec,
            CompilerNodeSpec,
            ProjectManifest,
        )

        compiler_config = ProjectManifest(**dict(graph_config.config or {}))
        nodes = [
            CompilerNodeSpec(**n.model_dump(exclude_none=True, by_alias=False))
            for n in (graph_config.nodes or [])
        ]
        edges = [
            CompilerEdgeSpec(**e.model_dump(exclude_none=True, by_alias=False))
            for e in (graph_config.edges or [])
        ]

        workflow = build_local_graph(nodes, edges, compiler_config)
        compiled_graph = workflow.compile()
    except (RouterGraphBuilderError, SecurityError):
        logger.exception(
            "Failed to compile local graph '%s' for project '%s'. Registry left unchanged.",
            registry_name,
            project_id,
        )
        raise

    def builder(_compiled=compiled_graph):
        """Return the pre-compiled graph (closure captures the instance)."""
        return _compiled

    from contextunity.router.core.registry import graph_registry

    graph_registry.register(registry_name, builder, overwrite=True)
    logger.info("Registered local graph '%s' for project '%s' (atomic)", registry_name, project_id)
    return registry_name


def register_graph_for_project(
    project_id: str,
    graph_config: GraphEntry,
    *,
    available_tools: set[str] | None = None,
) -> str:
    """Compile and register a project graph under a namespaced registry key.

    Selects the compilation path based on graph source type: inline
    nodes/edges, YAML template, or builtin dispatcher.

    Args:
        project_id: Owning project identifier.
        graph_config: Graph entry specifying the source and configuration.
        available_tools: Registered tool names for federated validation.

    Returns:
        The namespaced registry key for the compiled graph.

    Raises:
        ConfigurationError: If no valid graph source is defined.
    """
    registry_name = f"project:{project_id}:{graph_config.name}"
    available_tools = available_tools or set()

    if graph_config.nodes is not None or graph_config.edges is not None:
        return _register_local_graph(project_id, registry_name, graph_config)

    if graph_config.template:
        if not graph_config.template.startswith("yaml:"):
            raise ConfigurationError(
                message="Graph template source must use 'yaml:<template_name>'"
            )
        yaml_template_name = graph_config.template[5:]
        return _register_yaml_graph(
            project_id,
            registry_name,
            graph_config,
            template_name=yaml_template_name,
            template_label=yaml_template_name,
            available_tools=available_tools,
        )

    if graph_config.builtin == "dispatcher":
        from contextunity.router.core.registry import graph_registry
        from contextunity.router.cortex.dispatcher_agent import build_dispatcher_graph

        graph_registry.register(registry_name, build_dispatcher_graph, overwrite=True)
        logger.info(
            "Registered graph '%s' (builtin=%s) for project '%s'",
            registry_name,
            graph_config.builtin,
            project_id,
        )
        return registry_name

    raise ConfigurationError(
        message=(
            "Graph config must define exactly one graph source: "
            "inline nodes/edges, template='yaml:<template_name>', or builtin='dispatcher'."
        ),
    )


def deregister_project_graphs(service, project_id: str) -> list[str]:
    """Remove all tools and graph registry entries for a project.

    Cleans up federated tools, graph registry entries, and
    router callback maps associated with the project.

    Args:
        service: ``DispatcherService`` instance holding project state maps.
        project_id: Project to deregister.

    Returns:
        List of deregistered tool and graph names.

    Raises:
        ConfigurationError: If the graph registry is corrupted.
    """
    from contextunity.router.modules.tools import deregister_tool

    deregistered: list[str] = []

    tool_names = service._project_tools.pop(project_id, [])
    for name in tool_names:
        if deregister_tool(name):
            deregistered.append(name)

    graph_entry = service._project_graphs.pop(project_id, None)
    if graph_entry:
        if not isinstance(graph_entry, dict):
            raise ConfigurationError(
                message=(
                    f"Corrupted graph registry for project '{project_id}': expected dict, "
                    f"got {type(graph_entry).__name__}"
                )
            )
        from contextunity.router.core.registry import graph_registry

        unique_graphs = set(val for key, val in graph_entry.items() if key != "default")
        for item in unique_graphs:
            graph_registry.unregister(item)
            logger.info("Deregistered graph '%s' (project '%s')", item, project_id)
            deregistered.append(f"graph:{item}")

    if hasattr(service, "_project_router_callbacks"):
        service._project_router_callbacks.pop(project_id, None)

    return deregistered
