"""Public manifest-parser and security-validator contracts."""

from __future__ import annotations

import pytest
from contextunity.core.exceptions import ConfigurationError, SecurityError
from contextunity.core.types import JsonDict, JsonValue
from pydantic import TypeAdapter, ValidationError

from contextunity.router.core.exceptions import RouterGraphBuilderError
from contextunity.router.cortex.compiler.builder import build_local_graph
from contextunity.router.cortex.compiler.types import (
    CompilerEdgeSpec,
    CompilerNodeSpec,
    ProjectManifest,
    ServiceDependencyConfig,
    coerce_compiler_node_spec,
)
from contextunity.router.cortex.compiler.validation import (
    MAX_NODES_DEFAULT,
    RESERVED_NODE_NAMES,
    validate_manifest_security,
)


def _node(
    name: str,
    *,
    prompt_ref: str | None = None,
    prompt_version: str | None = None,
    model_secret_ref: str | None = None,
) -> CompilerNodeSpec:
    node: CompilerNodeSpec = {"name": name, "type": "llm"}
    if prompt_ref is not None:
        node["prompt_ref"] = prompt_ref
    if prompt_version is not None:
        node["prompt_version"] = prompt_version
    if model_secret_ref is not None:
        node["model_secret_ref"] = model_secret_ref
    return node


def _tool_node(name: str, binding: str) -> CompilerNodeSpec:
    return {"name": name, "type": "tool", "tool_binding": binding}


def _agent_node(name: str, tools: list[str] | None = None) -> CompilerNodeSpec:
    return {"name": name, "type": "agent", "tools": tools or []}


def _edge(from_node: str, to_node: str) -> CompilerEdgeSpec:
    return {"from_node": from_node, "to_node": to_node}


def _conditional_edge(from_node: str, condition_map: dict[str, str]) -> CompilerEdgeSpec:
    return {"from_node": from_node, "condition_map": condition_map}


def _manifest(
    *,
    services: dict[str, ServiceDependencyConfig] | None = None,
    config: dict[str, object] | None = None,
    max_retries: int | None = None,
) -> ProjectManifest:
    manifest: ProjectManifest = {}
    if services is not None:
        manifest["services"] = services
    if config is not None:
        manifest["config"] = config
    if max_retries is not None:
        manifest["max_retries"] = max_retries
    return manifest


def _validate(
    nodes: list[CompilerNodeSpec],
    edges: list[CompilerEdgeSpec] | None = None,
    manifest: ProjectManifest | None = None,
    *,
    max_nodes: int = MAX_NODES_DEFAULT,
    allow_generated_nodes: bool = False,
) -> None:
    validate_manifest_security(
        nodes,
        edges or [],
        manifest or _manifest(),
        max_nodes=max_nodes,
        allow_generated_nodes=allow_generated_nodes,
    )


@pytest.mark.parametrize(
    ("count", "limit", "raises"),
    [
        (5, MAX_NODES_DEFAULT, False),
        (MAX_NODES_DEFAULT, MAX_NODES_DEFAULT, False),
        (MAX_NODES_DEFAULT + 1, MAX_NODES_DEFAULT, True),
        (3, 2, True),
    ],
)
def test_node_count_boundary(count: int, limit: int, raises: bool) -> None:
    nodes = [_node(f"node_{index}") for index in range(count)]
    if raises:
        with pytest.raises(RouterGraphBuilderError, match="exceeds max_nodes"):
            _validate(nodes, max_nodes=limit)
    else:
        _validate(nodes, max_nodes=limit)


@pytest.mark.parametrize(
    ("candidate_name", "expected_error"),
    [
        ("openai/gpt-6-luna", "does not match catalog type"),
        ("catalog/missing-classifier", "missing from the model catalog"),
    ],
)
def test_build_local_graph_rejects_invalid_model_pool_catalog_before_compilation(
    candidate_name: str,
    expected_error: str,
) -> None:
    manifest = _manifest(
        config={
            "model_pools": {
                "native_classifier": {
                    "type": "classifier",
                    "strategy": "fallback",
                    "models": [{"name": candidate_name}],
                }
            }
        }
    )

    with pytest.raises(ConfigurationError, match=expected_error):
        build_local_graph([], [], manifest)


def test_build_local_graph_rejects_classifier_tool_bound_to_llm_pool() -> None:
    manifest = _manifest(
        config={
            "model_pools": {
                "text_generation": {
                    "type": "llm",
                    "strategy": "fallback",
                    "models": [{"name": "openai/gpt-6-luna"}],
                }
            },
            "standalone_tools": {
                "classify": {"tool": "platform:classify", "pool": "text_generation"}
            },
        }
    )

    with pytest.raises(ConfigurationError, match="platform:classify.*classifier pool"):
        build_local_graph([], [], manifest)


def test_build_local_graph_reserves_virtual_pool_ids_for_compiler() -> None:
    manifest = _manifest(
        config={
            "model_pools": {
                "__virtual__/classify": {
                    "type": "classifier",
                    "strategy": "fallback",
                    "models": [{"name": "subq/classifier"}],
                }
            }
        }
    )

    with pytest.raises(ConfigurationError, match="reserved for compiler-created model pools"):
        build_local_graph([], [], manifest)


@pytest.mark.parametrize(
    "name", [*sorted(RESERVED_NODE_NAMES)[:6], "System", "_planner_synapse_query"]
)
def test_manifest_rejects_reserved_or_generated_node_names(name: str) -> None:
    with pytest.raises(SecurityError, match="reserved"):
        _validate([_node(name)])


def test_generated_node_is_admitted_only_by_post_injection_pass() -> None:
    _validate(
        [_tool_node("_planner_synapse_query", "brain_synapse_query")],
        manifest=_manifest(services={"brain": {"enabled": True}}),
        allow_generated_nodes=True,
    )


@pytest.mark.parametrize("name", ["my_agent", "_private", "a" * 64])
def test_node_name_boundaries_are_accepted(name: str) -> None:
    _validate([_node(name)])


@pytest.mark.parametrize("name", ["MyAgent", "my-agent", "a" * 65])
def test_node_name_malformed_values_are_rejected(name: str) -> None:
    with pytest.raises(RouterGraphBuilderError, match="Invalid node name"):
        _validate([_node(name)])


def test_public_parser_rejects_missing_name_and_unsupported_type() -> None:
    raw_nodes: list[JsonDict] = [{"type": "llm"}, {"name": "bad", "type": "workflow"}]
    for raw in raw_nodes:
        with pytest.raises(ConfigurationError):
            coerce_compiler_node_spec(raw)


def test_duplicate_node_name_is_rejected() -> None:
    with pytest.raises(RouterGraphBuilderError, match="Duplicate node name"):
        _validate([_node("dup"), _node("dup")])


def test_public_parser_normalizes_all_admitted_node_types() -> None:
    raw_nodes: list[JsonDict] = [
        {"name": "llm", "type": "llm"},
        {"name": "agent", "type": "agent", "tools": []},
        {"name": "tool", "type": "tool", "tool_binding": "platform:brain_search"},
    ]
    nodes = [coerce_compiler_node_spec(raw) for raw in raw_nodes]
    _validate(nodes, manifest=_manifest(services={"brain": {"enabled": True}}))


@pytest.mark.parametrize("secret_ref", ["my-key_v2"])
def test_model_secret_ref_accepts_safe_reference(secret_ref: str) -> None:
    _validate([_node("node", model_secret_ref=secret_ref)])


@pytest.mark.parametrize("secret_ref", ["../../etc/passwd", "keys/openai"])
def test_model_secret_ref_rejects_path_traversal(secret_ref: str) -> None:
    with pytest.raises(SecurityError, match="Invalid model_secret_ref|Path separators"):
        _validate([_node("node", model_secret_ref=secret_ref)])


@pytest.mark.parametrize(
    ("node", "manifest", "error"),
    [
        (
            _node("planner", prompt_ref="src/chat/prompts.py::PLANNER_PROMPT"),
            _manifest(config={}),
            "no resolved 'planner_prompt'",
        ),
        (_agent_node("agent_node"), _manifest(config={}), ""),
        (
            _node("planner", prompt_ref="src/chat/prompts.py::PLANNER_PROMPT"),
            _manifest(config={}, services={"shield": {"enabled": True}}),
            "no prompt_version",
        ),
    ],
)
def test_prompt_resolution_rejects_unresolved_or_unversioned_declarations(
    node: CompilerNodeSpec, manifest: ProjectManifest, error: str
) -> None:
    if not error:
        node["prompt_ref"] = "src/chat/prompts.py::AGENT_PROMPT"
    with pytest.raises(RouterGraphBuilderError, match=error or "no resolved 'agent_node_prompt'"):
        _validate([node], manifest=manifest)


@pytest.mark.parametrize(
    ("node", "manifest"),
    [
        (
            _node("planner", prompt_ref="src/chat/prompts.py::PLANNER_PROMPT"),
            _manifest(config={"planner_prompt": "Respond with JSON."}),
        ),
        (
            _node(
                "planner",
                prompt_ref="src/chat/prompts.py::PLANNER_PROMPT",
                prompt_version="1234abcd",
            ),
            _manifest(config={}, services={"shield": {"enabled": True}}),
        ),
    ],
)
def test_prompt_resolution_accepts_resolved_or_shield_versioned_prompt(
    node: CompilerNodeSpec, manifest: ProjectManifest
) -> None:
    _validate([node], manifest=manifest)


@pytest.mark.parametrize(
    ("edges", "error"),
    [
        ([_edge("nonexistent", "a")], "non-existent source"),
        ([_edge("a", "nonexistent")], "non-existent target"),
        ([_conditional_edge("a", {"yes": "nonexistent", "no": "__end__"})], "non-existent node"),
    ],
)
def test_edges_reject_dangling_references(edges: list[CompilerEdgeSpec], error: str) -> None:
    with pytest.raises(RouterGraphBuilderError, match=error):
        _validate([_node("a")], edges)


def test_edges_accept_terminal_and_conditional_targets() -> None:
    _validate(
        [_node("a"), _node("b")],
        [_edge("__start__", "a"), _edge("a", "b"), _conditional_edge("b", {"done": "__end__"})],
    )


@pytest.mark.parametrize(
    "edges",
    [
        [_edge("a", "b"), _edge("b", "a")],
        [_edge("a", "a")],
        [_edge("a", "b"), _conditional_edge("b", {"retry": "a", "done": "__end__"})],
    ],
)
def test_cycles_require_max_retries(edges: list[CompilerEdgeSpec]) -> None:
    with pytest.raises(RouterGraphBuilderError, match="cycle"):
        _validate([_node("a"), _node("b")], edges)


def test_cycle_with_max_retries_and_acyclic_graph_are_accepted() -> None:
    _validate(
        [_node("a"), _node("b")], [_edge("a", "b"), _edge("b", "a")], _manifest(max_retries=3)
    )
    _validate([_node("a"), _node("b"), _node("c")], [_edge("a", "b"), _edge("b", "c")])


@pytest.mark.parametrize(
    ("binding", "services", "error"),
    [
        ("platform:brain_search", None, "service 'brain'"),
        ("platform:shield_check", None, "service 'shield'"),
        ("platform:unknown_tool", None, "Unknown platform tool prefix"),
    ],
)
def test_platform_tools_fail_closed_without_enabled_dependency(
    binding: str, services: dict[str, ServiceDependencyConfig] | None, error: str
) -> None:
    with pytest.raises(RouterGraphBuilderError, match=error):
        _validate([_tool_node("tool", binding)], manifest=_manifest(services=services))


def test_service_config_parser_rejects_truthy_enabled_value() -> None:
    raw_enabled: JsonValue = "true"
    raw_services: JsonDict = {"brain": {"enabled": raw_enabled}}

    with pytest.raises(ValidationError):
        TypeAdapter(dict[str, ServiceDependencyConfig]).validate_python(raw_services, strict=True)


def test_platform_tools_accept_enabled_and_self_hosted_bindings() -> None:
    _validate(
        [_tool_node("brain_tool", "platform:brain_search")],
        manifest=_manifest(services={"brain": {"enabled": True}}),
    )
    _validate(
        [
            _tool_node("router_tool", "router_sql"),
            _tool_node("language_tool", "language_detect"),
            _tool_node("classify_tool", "platform:classify"),
        ]
    )


@pytest.mark.parametrize("binding", ["", "not a valid ref!!!"])
def test_tool_binding_rejects_empty_or_malformed_value(binding: str) -> None:
    with pytest.raises(RouterGraphBuilderError, match="invalid tool_binding|is invalid"):
        _validate([_tool_node("tool", binding)])


def test_public_parser_and_validator_reject_missing_tool_binding() -> None:
    raw_node: JsonDict = {"name": "tool", "type": "tool"}
    node = coerce_compiler_node_spec(raw_node)

    with pytest.raises(RouterGraphBuilderError, match="invalid tool_binding"):
        _validate([node])


def test_public_parser_rejects_malformed_agent_tools() -> None:
    malformed_nodes: list[JsonDict] = [
        {"name": "agent", "type": "agent", "tools": [123]},
        {"name": "agent", "type": "agent", "tools": {"platform:brain_search": True}},
    ]
    for raw in malformed_nodes:
        with pytest.raises(ConfigurationError):
            coerce_compiler_node_spec(raw)


def test_agent_tool_reference_accepts_valid_platform_reference() -> None:
    _validate(
        [_agent_node("agent", ["platform:brain_search"])],
        manifest=_manifest(services={"brain": {"enabled": True}}),
    )


def test_agent_tool_reference_rejects_invalid_format() -> None:
    with pytest.raises(RouterGraphBuilderError, match="invalid"):
        _validate([_agent_node("agent", ["not a valid ref!!!"])])


pytestmark = pytest.mark.contract
