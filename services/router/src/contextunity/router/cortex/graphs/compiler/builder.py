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
import re
from typing import Annotated, Any, TypedDict

from contextunity.core.exceptions import GraphBuilderError, SecurityError
from langgraph.graph import END, START, StateGraph

from contextunity.router.cortex.graphs.compiler.node_executors.llm import make_llm_node
from contextunity.router.cortex.graphs.compiler.node_executors.platform import (
    make_platform_node,
)

logger = logging.getLogger(__name__)

# ── Security Constants ──────────────────────────────────────────────

# Reserved names that could be used for provenance forgery or confusion.
RESERVED_NODE_NAMES: frozenset[str] = frozenset(
    {
        "system",
        "admin",
        "root",
        "shield",
        "brain",
        "zero",
        "worker",
        "router",
        "dispatcher",
        "kernel",
        "__start__",
        "__end__",
    }
)

# Max nodes per compiled graph. Prevents graph bombs (exponential fan-out).
# Projects can request a higher limit via manifest policy, but this is the hard ceiling.
MAX_NODES_DEFAULT: int = 50

# Node name format: lowercase alphanumeric + underscores only.
_NODE_NAME_RE = re.compile(r"^[a-z][a-z0-9_]{0,63}$")

# Service prefix → required service key in config.services
_SERVICE_PREFIX_MAP: dict[str, str] = {
    "brain_": "brain",
    "shield_": "shield",
    "zero_": "zero",
    "worker_": "worker",
}


class CustomGraphState(TypedDict):
    """Generic State for Custom Graphs.

    Core fields used by the graph compiler. Node executors read/write to
    arbitrary state keys via state_input_key/state_output_key config.
    """

    tenant_id: str
    messages: Annotated[list[Any], operator.add]
    intermediate_results: dict[str, Any]
    final_output: dict[str, Any]


def _create_condition(condition_key: str):
    def _condition_func(state: CustomGraphState) -> str:
        val = state.get("intermediate_results", {}).get(condition_key)
        if not val:
            val = state.get(condition_key)
        return str(val) if val else "default"

    return _condition_func


# ── Security Validation ─────────────────────────────────────────────


def _validate_manifest_security(
    nodes: list[dict],
    edges: list[dict],
    config: dict,
    *,
    max_nodes: int = MAX_NODES_DEFAULT,
) -> None:
    """Validate manifest security invariants before compilation.

    Fail-closed: any violation raises immediately, graph is never compiled.
    """
    # M7.1: Node count limit — prevents graph bombs
    if len(nodes) > max_nodes:
        raise GraphBuilderError(
            message=(
                f"Graph exceeds max_nodes limit: {len(nodes)} > {max_nodes}. "
                "Reduce node count or request a higher limit via project policy."
            ),
        )

    seen_names: set[str] = set()
    for node_spec in nodes:
        name = node_spec.get("name")
        if not name:
            raise GraphBuilderError(message="Node is missing required 'name' field.")

        # M1.2: Reserved name check — prevents provenance forgery
        if name.lower() in RESERVED_NODE_NAMES:
            raise SecurityError(
                message=(
                    f"Node name '{name}' is reserved and cannot be used in manifests. "
                    f"Reserved names: {sorted(RESERVED_NODE_NAMES)}"
                ),
                node_name=name,
            )

        # Name format validation — prevents injection via special characters
        if not _NODE_NAME_RE.match(name):
            raise GraphBuilderError(
                message=(
                    f"Invalid node name '{name}'. "
                    "Node names must match ^[a-z][a-z0-9_]{0,63}$ "
                    "(lowercase, alphanumeric, underscores, max 64 chars)."
                ),
            )

        # Duplicate name check
        if name in seen_names:
            raise GraphBuilderError(
                message=f"Duplicate node name '{name}' in manifest.",
            )
        seen_names.add(name)

        # M3.1: model_secret_ref format — no path traversal
        secret_ref = node_spec.get("model_secret_ref")
        if secret_ref and not re.match(r"^[a-zA-Z0-9_-]+$", secret_ref):
            raise SecurityError(
                message=(
                    f"Invalid model_secret_ref '{secret_ref}' on node '{name}'. "
                    "Secret references must be alphanumeric with underscores/hyphens only. "
                    "Path separators are forbidden to prevent traversal attacks."
                ),
                node_name=name,
            )

        node_type = node_spec.get("type", "llm")

        # M3.5: Service dependency validation — platform nodes require service enabled
        if node_type == "platform":
            tool_binding = node_spec.get("tool_binding", "")
            _validate_service_dependency(tool_binding, name, config)

        # M3.6: Federated binding cross-reference — must exist in tools list
        if node_type == "federated":
            tool_binding = node_spec.get("tool_binding", "")
            _validate_federated_binding(tool_binding, name, config)

    # M3.8: Edge integrity — every from:/to: references existing node or __start__/__end__
    _validate_edge_integrity(edges, seen_names)


def _validate_service_dependency(tool_binding: str, node_name: str, config: dict) -> None:
    """M3.5: Platform nodes require their target service enabled in config."""
    services_config = config.get("services", {})

    for prefix, service_key in _SERVICE_PREFIX_MAP.items():
        if tool_binding.startswith(prefix):
            service_conf = services_config.get(service_key, {})
            if not (isinstance(service_conf, dict) and service_conf.get("enabled")):
                raise GraphBuilderError(
                    message=(
                        f"Node '{node_name}' uses platform tool '{tool_binding}' which requires "
                        f"service '{service_key}' to be enabled. Add "
                        f"'services.{service_key}.enabled: true' to project manifest."
                    ),
                )
            return

    # Unknown prefix — no service match
    raise GraphBuilderError(
        message=(
            f"Unknown platform tool prefix in '{tool_binding}' on node '{node_name}'. "
            f"Expected prefixes: {sorted(_SERVICE_PREFIX_MAP.keys())}"
        ),
    )


def _validate_federated_binding(tool_binding: str, node_name: str, config: dict) -> None:
    """M3.6: Federated node's tool_binding must exist in router.tools[]."""
    registered_tools = config.get("tools", [])
    if tool_binding not in registered_tools:
        raise GraphBuilderError(
            message=(
                f"Federated node '{node_name}' references tool '{tool_binding}' "
                f"which is not registered in the project tools list. "
                f"Available tools: {registered_tools}"
            ),
        )


def _validate_edge_integrity(edges: list[dict], node_names: set[str]) -> None:
    """M3.8: Every from:/to: must reference existing node name or __start__/__end__."""
    valid_refs = node_names | {"__start__", "__end__"}

    for edge in edges:
        from_node = edge.get("from")
        to_node = edge.get("to")
        cond_map = edge.get("condition_map")

        # Validate 'from' — must exist
        if from_node and from_node not in valid_refs:
            raise GraphBuilderError(
                message=(
                    f"Edge references non-existent source node '{from_node}'. "
                    f"Valid nodes: {sorted(valid_refs)}"
                ),
            )

        # Validate 'to' — must exist (unless conditional edge)
        if to_node and to_node not in valid_refs:
            raise GraphBuilderError(
                message=(
                    f"Edge references non-existent target node '{to_node}'. "
                    f"Valid nodes: {sorted(valid_refs)}"
                ),
            )

        # Validate condition_map targets
        if cond_map:
            for cond_val, target in cond_map.items():
                if target not in valid_refs:
                    raise GraphBuilderError(
                        message=(
                            f"Conditional edge target '{target}' (condition='{cond_val}') "
                            f"references non-existent node. "
                            f"Valid nodes: {sorted(valid_refs)}"
                        ),
                    )


def build_custom_graph(
    nodes: list[dict],
    edges: list[dict],
    config: dict,
    *,
    max_nodes: int = MAX_NODES_DEFAULT,
) -> object:
    """Build LangGraph from manifest nodes and edges.

    Security by Construction:
    - _validate_manifest_security() runs BEFORE any node is created
    - Every node is wrapped with make_secure_node() — no exceptions
    - Reserved names, node limits, secret ref formats, edge integrity enforced
    """
    # ── Pre-compilation security validation ──
    _validate_manifest_security(nodes, edges, config, max_nodes=max_nodes)

    logger.info("🔧 Compiling Dynamic Custom Graph (%d nodes)...", len(nodes))
    graph = StateGraph(CustomGraphState)

    # 1. Add Nodes — every node gets make_secure_node() unconditionally
    for node_spec in nodes:
        name = node_spec.get("name")
        type_ = node_spec.get("type", "llm")
        logger.info("Adding custom node: %s (type: %s)", name, type_)

        from contextunity.router.cortex.graphs.secure_node import make_secure_node

        model_ref = node_spec.get("model_secret_ref")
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
                make_llm_node(node_spec, config),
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
                make_federated_node(node_spec, config),
                pii_masking=pii,
                model_secret_ref=model_ref,
                requires_llm=False,
                execute_tools=execute_tools or None,
            )
            graph.add_node(name, node_func)
        elif type_ == "platform":
            node_func = make_secure_node(
                name,
                make_platform_node(node_spec, config),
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

            graph.add_conditional_edges(from_node, _create_condition(cond_key), mapped_cond_map)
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
