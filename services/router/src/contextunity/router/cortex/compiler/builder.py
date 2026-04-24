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
- Tool bindings: namespaced for local graph tool/federated nodes
"""

import logging
import operator
from typing import Annotated, Any, TypedDict

from contextunity.core.exceptions import GraphBuilderError
from langchain_core.runnables.config import RunnableConfig
from langgraph.graph import END, START, StateGraph

from contextunity.router.cortex.compiler.node_executors.llm import make_llm_node
from contextunity.router.cortex.compiler.node_executors.platform import (
    make_platform_node,
)
from contextunity.router.cortex.compiler.validation import (
    MAX_NODES_DEFAULT,
    validate_manifest_security,
)

logger = logging.getLogger(__name__)

# Re-export for backward-compat (tests import from builder)
_validate_manifest_security = validate_manifest_security


def _parse_binding(binding: str) -> tuple[str, str]:
    value = binding.strip()
    if value.startswith("federated:"):
        return "federated", value[len("federated:") :]
    if value.startswith("platform:"):
        return "platform", value[len("platform:") :]
    return "", value


def _auto_complete_entry_exit_edges(nodes: list[dict], edges: list[dict]) -> list[dict]:
    """Auto-inject __start__/__end__ edges for local graphs when omitted."""
    if not nodes:
        return edges
    updated_edges = [dict(edge) for edge in edges]
    node_names = [str(node.get("name")) for node in nodes if node.get("name")]
    if not node_names:
        return updated_edges

    has_start = any(edge.get("from") == "__start__" for edge in updated_edges)
    if not has_start:
        updated_edges.insert(0, {"from": "__start__", "to": node_names[0]})

    has_end = any(edge.get("to") == "__end__" for edge in updated_edges)
    if has_end:
        return updated_edges

    outgoing: set[str] = set()
    for edge in updated_edges:
        from_node = edge.get("from")
        if isinstance(from_node, str):
            outgoing.add(from_node)
        cond_map = edge.get("condition_map")
        if isinstance(cond_map, dict):
            # conditional edges still originate from "from"
            pass

    terminals = [name for name in node_names if name not in outgoing]
    if not terminals:
        terminals = [node_names[-1]]
    for terminal in terminals:
        updated_edges.append({"from": terminal, "to": "__end__"})
    return updated_edges


def _merge_dicts(a: dict[str, Any], b: dict[str, Any]) -> dict[str, Any]:
    """Shallow merge reducer for intermediate_results accumulation."""
    return {**a, **b}


class CustomGraphState(TypedDict):
    """Generic State for Custom Graphs.

    Data flow:
      ``final_output``          — current node result (overwritten each step).
      ``intermediate_results``  — accumulated pipeline history (merge reducer).
                                  Used for conditional routing and explicit access.
      ``_last_node``            — which node last wrote the result.
      ``messages``              — user input (append-only).

    Builder auto-resolves state_input_key from topology:
      - Entry nodes (from __start__)   → read ``messages``
      - Downstream nodes (all types)   → read ``final_output``
      Nodes can explicitly set ``state_input_key: intermediate_results``
      in manifest config when they need full pipeline history.
    """

    tenant_id: str
    metadata: dict[str, Any]
    messages: Annotated[list[Any], operator.add]
    intermediate_results: Annotated[dict[str, Any], _merge_dicts]
    final_output: dict[str, Any]
    _last_node: str
    dynamic: dict[str, Any]


def _create_condition(condition_key: str, cond_map: dict[str, str] | None = None):
    def _condition_func(state: CustomGraphState) -> Any:
        # SPOT: condition value comes from final_output only.
        # The predecessor node writes its output to final_output,
        # and the edge condition reads the key from there.
        final = state.get("final_output")
        val = final.get(condition_key) if isinstance(final, dict) else None

        if val == "selected_sources_fanout":
            from langgraph.types import Send

            selected = state.get("selected_sources") or state.get("intermediate_results", {}).get(
                "selected_sources", []
            )
            config = state.get("config") or state.get("intermediate_results", {}).get("config", {})
            data_sources = config.get("data_sources", [])

            from contextunity.router.cortex.compiler.template_loader import (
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

        # Normalize: bool True/False → "true"/"false" (lowercase, matches YAML keys)
        if isinstance(val, bool):
            resolved: str | None = str(val).lower()
        elif val is not None:
            resolved = str(val)
        else:
            resolved = None

        # Validate that resolved value exists in condition_map.
        # LangGraph raises KeyError if the returned value is not a valid key.
        if cond_map and resolved and resolved in cond_map:
            return resolved

        # Fallback strategy when condition_key is missing or unknown:
        # 1. Explicit 'default' key in condition_map (consumer-declared fallback)
        # 2. 'success' key (forward-path convention, avoids retry loops)
        # 3. Last key in condition_map (least likely to be a back-edge)
        if cond_map:
            fallback = (
                "default"
                if "default" in cond_map
                else "success"
                if "success" in cond_map
                else list(cond_map.keys())[-1]
            )
            logger.warning(
                "Condition '%s' resolved to '%s' which is not in condition_map %s. "
                "Falling back to '%s'.",
                condition_key,
                resolved,
                list(cond_map.keys()),
                fallback,
            )
            return fallback

        return resolved or "default"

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
    # Auto-complete entry/exit edges for local manifests when omitted.
    edges = _auto_complete_entry_exit_edges(nodes, edges)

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
    graph = StateGraph(CustomGraphState)

    # ── Config resolution imports ──
    from contextunity.router.cortex.compiler.config_resolver import (
        resolve_model,
        resolve_model_secret_ref,
        resolve_node_config,
    )

    # ── Auto-resolve from topology ──
    # Entry nodes (direct successors of __start__) read "messages" (user input).
    # Nodes with conditional outgoing edges must produce JSON (for condition_key).
    entry_nodes: set[str] = set()
    json_required_nodes: set[str] = set()
    for edge in edges:
        if edge.get("from") == "__start__":
            target = edge.get("to")
            if isinstance(target, str):
                entry_nodes.add(target)
        if edge.get("condition_key"):
            source = edge.get("from")
            if isinstance(source, str) and source != "__start__":
                json_required_nodes.add(source)

    # 1. Add Nodes — every node gets make_secure_node() unconditionally
    for node_spec in nodes:
        name = node_spec.get("name")
        type_ = node_spec.get("type", "llm")
        logger.debug("Adding custom node: %s (type: %s)", name, type_)

        # ── Resolve config hierarchy ──
        resolved_config = resolve_node_config(node_spec, config, router_defaults)
        resolved_model = resolve_model(node_spec, config, router_defaults)
        resolved_secret_ref = resolve_model_secret_ref(node_spec, config, router_defaults)

        # Build resolved node_spec for executor
        resolved_node_spec = dict(node_spec)
        resolved_node_spec["config"] = resolved_config

        # Auto-resolve state_input_key from topology:
        #   - Entry nodes keep default "messages" (user input)
        #   - Downstream nodes → "final_output" (direct predecessor output)
        # Edges define data flow. Each node receives its predecessor's output,
        # not the entire pipeline history. intermediate_results is for
        # conditional routing and explicit access only.
        if name not in entry_nodes and "state_input_key" not in resolved_config:
            resolved_config["state_input_key"] = "final_output"

        # Nodes with conditional outgoing edges must produce JSON
        if name in json_required_nodes and "output_format" not in resolved_config:
            resolved_config["output_format"] = "json"

        if resolved_model:
            resolved_node_spec["model"] = resolved_model
        if resolved_secret_ref:
            resolved_node_spec["model_secret_ref"] = resolved_secret_ref

        binding_kind = ""
        binding_name = ""
        if type_ in ("tool", "federated", "platform"):
            binding_value = resolved_node_spec.get("tool_binding")
            if isinstance(binding_value, str) and binding_value:
                parsed_kind, parsed_name = _parse_binding(binding_value)
                if type_ == "platform":
                    binding_kind = "platform"
                    binding_name = parsed_name or binding_value
                elif parsed_kind == "platform":
                    binding_kind = "platform"
                    binding_name = parsed_name
                else:
                    binding_kind = "federated"
                    binding_name = parsed_name or binding_value
                resolved_node_spec["tool_binding"] = f"{binding_kind}:{binding_name}"
                resolved_node_spec["tool_name"] = binding_name
                resolved_node_spec["tool_kind"] = binding_kind

        from contextunity.router.cortex.secure_node import make_secure_node

        model_ref = resolved_secret_ref
        pii = node_spec.get("pii_masking", False)

        # Collect tool bindings for secure_node scope resolution.
        # Platform-injected nodes (prefixed with '_', e.g. _trace, _memory_load)
        # are internal infrastructure — they use service-level scopes (brain:write,
        # memory:read) not tool-level scopes (tool:brain_upsert). Projects never
        # have tool:* permissions for internal platform tools.
        is_injected_node = isinstance(name, str) and name.startswith("_")
        execute_tools = list(node_spec.get("tools", []))
        if (
            not is_injected_node
            and type_ in ("tool", "federated", "platform")
            and isinstance(binding_name, str)
            and binding_name
        ):
            if binding_name not in execute_tools:
                execute_tools.append(binding_name)

        if type_ == "llm":
            # Check if this node uses parallel sub-prompts (visualizer pattern).
            # The SDK resolves prompt_variants_ref → config["{node_name}_sub_prompts"]
            # at registration time.  When present, we route to the dedicated
            # make_visualizer_node() factory which runs concurrent LLM calls for
            # report/table/chart instead of a single-call make_llm_node().
            inner_config = config.get("config", config)
            sub_prompts = inner_config.get(f"{name}_sub_prompts")
            single_prompt = inner_config.get(f"{name}_prompt")

            if sub_prompts and isinstance(sub_prompts, dict):
                from contextunity.router.cortex.compiler.platform_tools.visualize import (
                    make_visualizer_node,
                )

                # Resolve PII tools if pii_masking is enabled
                anonymize_tool = None
                deanonymize_tool = None
                if pii:
                    from contextunity.router.modules.tools import (
                        ensure_privacy_tools,
                        get_tool,
                    )

                    ensure_privacy_tools()
                    anonymize_tool = get_tool("anonymize_text")
                    deanonymize_tool = get_tool("deanonymize_text")

                # Resolve Shield key path
                _shield_key = f"{name}/model_secret_ref" if model_ref else None

                _raw_viz = make_visualizer_node(
                    visualizer_prompt=single_prompt,
                    visualizer_sub_prompts=sub_prompts,
                    default_model_key=resolved_model,
                    shield_key_name=_shield_key,
                    pii_masking=pii,
                    anonymize_tool=anonymize_tool,
                    deanonymize_tool=deanonymize_tool,
                )

                # Wrap in a type-neutral adapter.  make_visualizer_node returns
                # a closure typed SqlAnalyticsState → SqlAnalyticsStateUpdate.
                # LangGraph reads those annotations and tries to register
                # 'messages' with add_messages reducer — conflicting with
                # CustomGraphState's operator.add.  Plain dict annotations
                # avoid the channel collision.
                def _make_viz_wrapper(_inner_fn):
                    async def viz_node(
                        state: dict[str, Any], config: RunnableConfig
                    ) -> dict[str, Any]:
                        return await _inner_fn(state, config)

                    return viz_node

                viz_node = _make_viz_wrapper(_raw_viz)
                node_func = make_secure_node(
                    name,
                    viz_node,
                    pii_masking=pii,
                    model_secret_ref=model_ref,
                    execute_tools=execute_tools or None,
                )
                logger.debug(
                    "Node '%s': using visualizer parallel mode (sub-prompts: %s)",
                    name,
                    list(sub_prompts.keys()),
                )
            else:
                node_func = make_secure_node(
                    name,
                    make_llm_node(resolved_node_spec, config),
                    pii_masking=pii,
                    model_secret_ref=model_ref,
                    execute_tools=execute_tools or None,
                )
            graph.add_node(name, node_func)
        elif type_ in ("tool", "federated", "platform"):
            if binding_kind == "platform":
                platform_executor = make_platform_node(resolved_node_spec, config)
                if is_injected_node:
                    # Injected nodes (_trace, _memory_*) are trusted platform
                    # infrastructure — skip capability stripping but wrap in
                    # SecureNode to ensure token context propagates.
                    node_func = make_secure_node(
                        name,
                        platform_executor,
                        requires_llm=False,
                        pass_through_token=True,
                    )
                    graph.add_node(name, node_func)
                else:
                    node_func = make_secure_node(
                        name,
                        platform_executor,
                        pii_masking=pii,
                        model_secret_ref=model_ref,
                        requires_llm=False,
                        execute_tools=execute_tools or None,
                    )
                    graph.add_node(name, node_func)
                continue

            from contextunity.router.cortex.compiler.node_executors.federated import (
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
                from_node, _create_condition(cond_key, mapped_cond_map), mapped_cond_map
            )
        elif to_node:
            if to_node == "__end__":
                to_node = END
            logger.debug("Adding custom edge: %s -> %s", from_node, to_node)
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
