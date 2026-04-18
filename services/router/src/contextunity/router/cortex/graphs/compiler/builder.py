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
- Federated bindings: must exist in registered tools list
"""

import logging
import operator
from typing import Annotated, Any, TypedDict

from contextunity.core.exceptions import GraphBuilderError
from langgraph.graph import END, START, StateGraph

from contextunity.router.cortex.graphs.compiler.node_executors.llm import make_llm_node
from contextunity.router.cortex.graphs.compiler.node_executors.platform import (
    make_platform_node,
)
from contextunity.router.cortex.graphs.compiler.validation import (
    MAX_NODES_DEFAULT,
    validate_manifest_security,
)

logger = logging.getLogger(__name__)

# Re-export for backward-compat (tests import from builder)
_validate_manifest_security = validate_manifest_security


class CustomGraphState(TypedDict):
    """Generic State for Custom Graphs.

    Core fields used by the graph compiler. Node executors read/write to
    arbitrary state keys via state_input_key/state_output_key config.

    The 'dynamic' dict provides a flexible bucket for node I/O routing.
    Nodes read/write to dynamic[key] via state_input_key/state_output_key.
    Legacy keys (messages, final_output) remain for backward compatibility.
    """

    tenant_id: str
    messages: Annotated[list[Any], operator.add]
    intermediate_results: dict[str, Any]
    final_output: dict[str, Any]
    dynamic: dict[str, Any]


def _create_condition(condition_key: str, cond_map: dict[str, str] | None = None):
    def _condition_func(state: CustomGraphState) -> Any:
        val = state.get("intermediate_results", {}).get(condition_key)
        if not val:
            val = state.get(condition_key)

        if val == "selected_sources_fanout":
            from langgraph.types import Send

            selected = state.get("selected_sources") or state.get("intermediate_results", {}).get(
                "selected_sources", []
            )
            config = state.get("config") or state.get("intermediate_results", {}).get("config", {})
            data_sources = config.get("data_sources", [])

            from contextunity.router.cortex.graphs.compiler.template_loader import (
                DataSourceDefinition,
            )

            ds_type_map = {}
            for ds in data_sources:
                if isinstance(ds, dict):
                    try:
                        validated_ds = DataSourceDefinition.model_validate(ds)
                        ds_type_map[validated_ds.binding] = validated_ds.type
                    except Exception as e:
                        from contextunity.core import get_contextunit_logger

                        get_contextunit_logger(__name__).warning(
                            "Invalid data source skipped in fan-out: %s | error: %s", ds, e
                        )

            sends = []
            for src in selected:
                ds_type = ds_type_map.get(src, "vector")
                target_node = cond_map.get(ds_type) if cond_map else None
                if target_node:
                    sends.append(Send(target_node, {"__source_binding__": src}))

            return sends if sends else "no_results"

        return str(val) if val else "default"

    return _condition_func


def build_custom_graph(
    nodes: list[dict],
    edges: list[dict],
    config: dict,
    *,
    max_nodes: int = MAX_NODES_DEFAULT,
    router_defaults: dict | None = None,
) -> object:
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
    # ── Pre-compilation security validation ──
    _validate_manifest_security(nodes, edges, config, max_nodes=max_nodes)

    # ── Resolve Router defaults ──
    if router_defaults is None:
        from contextunity.router.cortex.graphs.compiler.config_resolver import (
            get_router_defaults,
        )

        router_defaults = get_router_defaults()

    # ── Brain Phase C: Memory injection ──
    from contextunity.router.cortex.graphs.compiler.memory_injection import (
        inject_memory_nodes,
    )

    nodes, edges = inject_memory_nodes(nodes, edges, config)

    # ── Phase 4: Trace injection (observability) ──
    from contextunity.router.cortex.graphs.compiler.trace_injection import (
        inject_trace_node,
    )

    nodes, edges = inject_trace_node(nodes, edges, config)

    logger.info("🔧 Compiling Dynamic Custom Graph (%d nodes)...", len(nodes))
    graph = StateGraph(CustomGraphState)

    # ── Config resolution imports ──
    from contextunity.router.cortex.graphs.compiler.config_resolver import (
        resolve_model,
        resolve_model_secret_ref,
        resolve_node_config,
    )

    # 1. Add Nodes — every node gets make_secure_node() unconditionally
    for node_spec in nodes:
        name = node_spec.get("name")
        type_ = node_spec.get("type", "llm")
        logger.info("Adding custom node: %s (type: %s)", name, type_)

        # ── Resolve config hierarchy ──
        resolved_config = resolve_node_config(node_spec, config, router_defaults)
        resolved_model = resolve_model(node_spec, config, router_defaults)
        resolved_secret_ref = resolve_model_secret_ref(node_spec, config, router_defaults)

        # Build resolved node_spec for executor
        resolved_node_spec = dict(node_spec)
        resolved_node_spec["config"] = resolved_config
        if resolved_model:
            resolved_node_spec["model"] = resolved_model
        if resolved_secret_ref:
            resolved_node_spec["model_secret_ref"] = resolved_secret_ref

        from contextunity.router.cortex.graphs.secure_node import make_secure_node

        model_ref = resolved_secret_ref
        pii = node_spec.get("pii_masking", False)

        # Collect tool bindings for secure_node scope resolution
        execute_tools = list(node_spec.get("tools", []))
        if type_ in ("tool", "federated") and node_spec.get("tool_binding"):
            binding = node_spec.get("tool_binding")
            if binding not in execute_tools:
                execute_tools.append(binding)

        if type_ == "llm":
            node_func = make_secure_node(
                name,
                make_llm_node(resolved_node_spec, config),
                pii_masking=pii,
                model_secret_ref=model_ref,
                execute_tools=execute_tools or None,
            )
            graph.add_node(name, node_func)
        elif type_ in ("tool", "federated"):
            # 'type: tool' is legacy alias for 'type: federated' — use the real executor
            from contextunity.router.cortex.graphs.compiler.node_executors.federated import (
                make_federated_node,
            )

            node_func = make_secure_node(
                name,
                make_federated_node(resolved_node_spec, config),
                pii_masking=pii,
                model_secret_ref=model_ref,
                requires_llm=False,
                execute_tools=execute_tools or None,
            )
            graph.add_node(name, node_func)
        elif type_ == "platform":
            node_func = make_secure_node(
                name,
                make_platform_node(resolved_node_spec, config),
                pii_masking=pii,
                requires_llm=False,
            )
            graph.add_node(name, node_func)
        else:
            raise GraphBuilderError(
                message=f"Unsupported node type '{type_}' on node '{name}'. "
                f"Supported types: llm, federated, platform."
            )

    # 2. Add Edges
    for edge in edges:
        from_node = edge.get("from")
        to_node = edge.get("to")
        cond_key = edge.get("condition_key")
        cond_map = edge.get("condition_map")

        if from_node == "__start__":
            from_node = START

        if cond_key and cond_map:
            logger.info("Adding custom conditional edge from %s (key: %s)", from_node, cond_key)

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
                from_node, _create_condition(cond_key, mapped_cond_map), mapped_cond_map
            )
        elif to_node:
            if to_node == "__end__":
                to_node = END
            logger.info("Adding custom edge: %s -> %s", from_node, to_node)
            graph.add_edge(from_node, to_node)
        else:
            raise GraphBuilderError(
                message=f"Edge from '{from_node}' missing both 'to' and 'condition_key'."
            )

    return graph.compile()


def build_from_template(
    template_name: str,
    overrides: dict | None = None,
    config: dict | None = None,
    *,
    max_nodes: int = MAX_NODES_DEFAULT,
    router_defaults: dict | None = None,
) -> object:
    """Build a compiled graph from a named template with optional overrides.

    Template expansion pipeline:
        load_template(name) → merge_overrides(tpl, overrides) → extract
        nodes/edges → build_custom_graph(nodes, edges, config)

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
    from contextunity.router.cortex.graphs.compiler.template_loader import (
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

    # Convert Pydantic models → dicts for build_custom_graph
    nodes: list[dict] = []
    for node in template.nodes:
        node_dict = node.model_dump(exclude_none=True)
        # Remove empty config dicts (they'd override defaults otherwise)
        if not node_dict.get("config"):
            node_dict.pop("config", None)
        nodes.append(node_dict)

    edges: list[dict] = []
    for edge in template.edges:
        edge_dict: dict = {}
        # Convert from_node/to_node back to from/to for build_custom_graph
        edge_dict["from"] = edge.from_node
        if edge.to_node is not None:
            edge_dict["to"] = edge.to_node
        if edge.condition_key is not None:
            edge_dict["condition_key"] = edge.condition_key
        if edge.condition_map is not None:
            edge_dict["condition_map"] = edge.condition_map
        edges.append(edge_dict)

    # Merge template defaults into config
    merged_config = dict(config or {})
    if template.defaults.model:
        merged_config.setdefault("model", template.defaults.model)
    if template.defaults.model_secret_ref:
        merged_config.setdefault("model_secret_ref", template.defaults.model_secret_ref)

    # Merge template graph-level configuration (e.g. max_retries for cycle detection)
    graph_config = merged_config.setdefault("config", {})
    for key, val in template.config.model_dump().items():
        if val is not None and key not in graph_config:
            graph_config[key] = val

    logger.info(
        "📋 Building graph from template '%s' v%s (%d nodes, %d edges)",
        template.name,
        template.version,
        len(nodes),
        len(edges),
    )

    return build_custom_graph(
        nodes,
        edges,
        merged_config,
        max_nodes=max_nodes,
        router_defaults=router_defaults,
    )
