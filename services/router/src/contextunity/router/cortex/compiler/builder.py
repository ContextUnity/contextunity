"""Custom Dynamic Graph Builder.

Constructs LangGraph StateGraph directly from manifest declarative nodes and edges.
Provides generic State and generic node executors (LLM, Tool).

Security by Construction:
- Every node is unconditionally wrapped with make_secure_node()
- Reserved node names are rejected at compile time
- Node count is limited to prevent graph bombs
- Node names are validated to prevent provenance forgery
- Edge integrity: dangling from:/to: references rejected
- Service dependencies: platform tools require their service enabled
- Tool bindings: namespaced for local graph tool nodes
"""

from contextunity.core import get_contextunit_logger
from contextunity.core.exceptions import GraphBuilderError
from langgraph.graph import END, START, StateGraph

from contextunity.router.cortex.compiler.node_config import NodeConfig
from contextunity.router.cortex.compiler.node_factory import add_compiled_node
from contextunity.router.cortex.compiler.state import create_condition
from contextunity.router.cortex.compiler.topology import (
    analyze_topology,
    auto_complete_entry_exit_edges,
)
from contextunity.router.cortex.compiler.types import (
    CompilerEdgeSpec,
    CompilerNodeSpec,
    ProjectManifest,
    TemplateBuildOverrides,
)
from contextunity.router.cortex.compiler.validation import (
    MAX_NODES_DEFAULT,
    validate_manifest_security,
)
from contextunity.router.cortex.types import CortexGraph, GraphState

logger = get_contextunit_logger(__name__)

# Re-export for existing compiler tests that validate the security gate directly.
_validate_manifest_security = validate_manifest_security


def build_local_graph(
    nodes: list[CompilerNodeSpec],
    edges: list[CompilerEdgeSpec],
    config: ProjectManifest,
    *,
    max_nodes: int = MAX_NODES_DEFAULT,
    router_defaults: NodeConfig | None = None,
) -> StateGraph:
    """Build LangGraph from manifest nodes and edges.

    Security by Construction:
    - _validate_manifest_security() runs BEFORE any node is created
    - Every node is wrapped with make_secure_node() — no exceptions
    - Reserved names, node limits, secret ref formats, edge integrity enforced

    Config Resolution:
    - Each node gets a resolved config via 3-level hierarchy:
      per-node → graph-wide → Router defaults
    - Model and secret ref resolution follows the same chain
    """
    # Auto-complete entry/exit edges for local manifests when omitted.
    edges = auto_complete_entry_exit_edges(nodes, edges)

    # ── Pre-compilation security validation ──
    _validate_manifest_security(nodes, edges, config, max_nodes=max_nodes)

    # ── Resolve Router defaults ──
    if router_defaults is None:
        from contextunity.router.cortex.compiler.config_resolver import (
            get_router_defaults,
        )

        router_defaults = get_router_defaults()

    # ── Brain Phase C: Memory injection ──
    from contextunity.router.cortex.compiler.memory_injection import (
        inject_memory_nodes,
    )

    nodes, edges = inject_memory_nodes(nodes, edges, config)

    # ── Phase 4: Trace injection (observability) ──
    # Note: _trace node injection is deprecated. Traces are now logged
    # automatically by StreamAgent at the end of the execution via BrainClient.log_trace.
    # nodes, edges = inject_trace_node(nodes, edges, config)

    logger.debug("🔧 Compiling Dynamic Local Graph (%d nodes)...", len(nodes))
    graph = CortexGraph(GraphState)

    entry_nodes, json_required_nodes = analyze_topology(edges)

    from contextunity.router.cortex.types import ProjectManifest

    manifest = ProjectManifest(**config) if isinstance(config, dict) else config

    # 1. Add Nodes — every node gets make_secure_node() unconditionally
    for node_spec in nodes:
        add_compiled_node(
            graph,
            node_spec,
            manifest=manifest,
            router_defaults=router_defaults,
            entry_nodes=entry_nodes,
            json_required_nodes=json_required_nodes,
        )

    # 2. Add Edges
    for edge in edges:
        from_node = edge.get("from_node")
        to_node = edge.get("to_node")
        cond_key = edge.get("condition_key")
        cond_map = edge.get("condition_map")

        if not from_node:
            raise GraphBuilderError(message="Edge missing 'from_node' field.")

        if from_node == "__start__":
            from_node = START

        if cond_key and cond_map:
            logger.debug("Adding custom conditional edge from %s (key: %s)", from_node, cond_key)

            # map internal __end__ and __start__ representation
            mapped_cond_map = {}
            for k, v in cond_map.items():
                if v == "__end__":
                    mapped_cond_map[k] = END
                elif v == "__start__":
                    mapped_cond_map[k] = START
                else:
                    mapped_cond_map[k] = v

            graph.add_conditional_edges(
                from_node, create_condition(cond_key, mapped_cond_map), mapped_cond_map
            )
        elif to_node:
            if to_node == "__end__":
                to_node = END
            logger.debug("Adding custom edge: %s -> %s", from_node, to_node)
            graph.add_edge(from_node, to_node)
        else:
            raise GraphBuilderError(
                message=f"Edge from '{from_node}' missing both 'to_node' and 'condition_key'."
            )

    return graph


def build_from_template(
    template_name: str,
    overrides: TemplateBuildOverrides | None = None,
    config: ProjectManifest | None = None,
    *,
    max_nodes: int = MAX_NODES_DEFAULT,
    router_defaults: NodeConfig | None = None,
) -> StateGraph:
    """Build an uncompiled graph from a named template with optional overrides.

    Template expansion pipeline:
        load_template(name) → merge_overrides(tpl, overrides) → extract
        nodes/edges → build_local_graph(nodes, edges, config)

    This is the consumer-facing API. Projects declare ``template: yaml:gardener``
    in their manifest, and the compiler produces a fully wired, security-wrapped
    LangGraph StateGraph.

    Args:
        template_name: Template identifier (e.g., 'retrieval_augmented', 'gardener').
        overrides: Per-node override dict (keys = node names).
        config: Graph-level config (services, tools, pipeline, etc.).
        max_nodes: Max node limit.
        router_defaults: Router-level defaults for config resolution.

    Returns:
        Compiled LangGraph.

    Raises:
        ConfigurationError: Template not found, schema error, or invalid override.
    """
    from contextunity.router.cortex.compiler.template_loader import (
        load_template,
        merge_overrides,
    )

    # Apply deprecation aliases (Phase 6.8)
    if template_name in ("rag_retrieval", "sql_analytics"):
        logger.warning(
            "DEPRECATED: Template '%s' is deprecated. "
            "It will seamlessly alias to 'retrieval_augmented'. "
            "Please migrate to 'retrieval_augmented' with data_sources.",
            template_name,
        )
        # Ensure config provides legacy fallback data source
        config = config or {}
        inner_config = config.get("config", {})
        if "data_sources" not in inner_config:
            if template_name == "rag_retrieval":
                inner_config["data_sources"] = [{"type": "vector", "binding": "default_vector"}]
            else:
                inner_config["data_sources"] = [{"type": "sql", "binding": "default_sql"}]
            config["config"] = inner_config
        template_name = "retrieval_augmented"

    # Load + validate template
    template = load_template(template_name)

    # Apply consumer overrides
    if overrides:
        template = merge_overrides(template, overrides)

    # Convert Pydantic models → TypedDicts for build_local_graph
    nodes: list[CompilerNodeSpec] = [node.to_spec() for node in template.nodes]
    edges: list[CompilerEdgeSpec] = [edge.to_spec() for edge in template.edges]

    # Merge template defaults into config
    merged_config: ProjectManifest = {**config} if config else {}
    if template.defaults.model:
        merged_config.setdefault("model", template.defaults.model)
    if template.defaults.model_secret_ref:
        merged_config.setdefault("model_secret_ref", template.defaults.model_secret_ref)

    # Merge template graph-level configuration (e.g. max_retries for cycle detection)
    for key, val in template.config.model_dump().items():
        if val is not None and key not in merged_config:
            merged_config[key] = val

    logger.info(
        "📋 Building graph from template '%s' v%s (%d nodes, %d edges)",
        template.name,
        template.version,
        len(nodes),
        len(edges),
    )

    return build_local_graph(
        nodes,
        edges,
        merged_config,
        max_nodes=max_nodes,
        router_defaults=router_defaults,
    )
