"""Public compiler validation and built-in graph contracts."""

from __future__ import annotations

from typing import TYPE_CHECKING

import pytest

if TYPE_CHECKING:
    from contextunity.core.types import JsonDict

if TYPE_CHECKING:
    from contextunity.router.cortex.compiler.types import (
        CompilerEdgeSpec,
        CompilerNodeSpec,
        ProjectManifest,
    )


EMPTY_MANIFEST: ProjectManifest = {}
BRAIN_ENABLED_MANIFEST: ProjectManifest = {"services": {"brain": {"enabled": True}}}

SINGLE_LLM_NODE: list[CompilerNodeSpec] = [{"name": "classifier", "type": "llm"}]
EDGE_REJECTION_CASES: list[tuple[list[CompilerNodeSpec], list[CompilerEdgeSpec], str]] = [
    (
        SINGLE_LLM_NODE,
        [
            {"from_node": "__start__", "to_node": "classifier"},
            {"from_node": "classifier", "to_node": "phantom_node"},
        ],
        "phantom_node",
    ),
    (
        SINGLE_LLM_NODE,
        [{"from_node": "phantom_node", "to_node": "classifier"}],
        "phantom_node",
    ),
    (
        [{"name": "router_node", "type": "llm"}],
        [
            {"from_node": "__start__", "to_node": "router_node"},
            {
                "from_node": "router_node",
                "condition_key": "route",
                "condition_map": {"path_a": "phantom_a", "default": "__end__"},
            },
        ],
        "phantom_a",
    ),
]
VALID_EDGE_CASES: list[tuple[list[CompilerNodeSpec], list[CompilerEdgeSpec]]] = [
    (
        [{"name": "step_a", "type": "llm"}, {"name": "step_b", "type": "llm"}],
        [
            {"from_node": "__start__", "to_node": "step_a"},
            {"from_node": "step_a", "to_node": "step_b"},
            {"from_node": "step_b", "to_node": "__end__"},
        ],
    ),
    (
        [
            {"name": "router_node", "type": "llm"},
            {"name": "path_a_node", "type": "llm"},
        ],
        [
            {"from_node": "__start__", "to_node": "router_node"},
            {
                "from_node": "router_node",
                "condition_key": "route",
                "condition_map": {"go_a": "path_a_node", "done": "__end__"},
            },
            {"from_node": "path_a_node", "to_node": "__end__"},
        ],
    ),
]


class TestEdgeIntegrityValidation:
    """Every edge endpoint must be a declared node or graph sentinel."""

    def test_rejects_unknown_edge_reference(self) -> None:
        from contextunity.router.cortex.compiler.validation import validate_manifest_security

        for nodes, edges, target in EDGE_REJECTION_CASES:
            try:
                validate_manifest_security(nodes, edges, EMPTY_MANIFEST)
            except Exception as error:
                assert type(error).__name__ == "RouterGraphBuilderError"
                assert target in str(error)
            else:
                raise AssertionError(f"Expected unknown edge target {target!r} to be rejected")

    def test_accepts_declared_edge_references(self) -> None:
        from contextunity.router.cortex.compiler.validation import validate_manifest_security

        for nodes, edges in VALID_EDGE_CASES:
            validate_manifest_security(nodes, edges, EMPTY_MANIFEST)


class TestServiceDependencyValidation:
    """Platform nodes require their target service enabled in the manifest."""

    def test_public_brain_tool_without_brain_enabled_rejected(self) -> None:
        from contextunity.router.cortex.compiler.validation import validate_manifest_security

        nodes: list[CompilerNodeSpec] = [
            {"name": "search_kb", "type": "tool", "tool_binding": "brain_search"}
        ]
        edges: list[CompilerEdgeSpec] = [
            {"from_node": "__start__", "to_node": "search_kb"},
            {"from_node": "search_kb", "to_node": "__end__"},
        ]

        try:
            validate_manifest_security(nodes, edges, EMPTY_MANIFEST)
        except Exception as error:
            assert type(error).__name__ == "RouterGraphBuilderError"
            assert "brain" in str(error)
        else:
            raise AssertionError("Expected disabled Brain service to reject brain_search")

    def test_public_brain_tool_with_brain_enabled_passes(self) -> None:
        from contextunity.router.cortex.compiler.validation import validate_manifest_security

        nodes: list[CompilerNodeSpec] = [
            {"name": "search_kb", "type": "tool", "tool_binding": "brain_search"}
        ]
        edges: list[CompilerEdgeSpec] = [
            {"from_node": "__start__", "to_node": "search_kb"},
            {"from_node": "search_kb", "to_node": "__end__"},
        ]

        validate_manifest_security(nodes, edges, BRAIN_ENABLED_MANIFEST)


class TestToolBindingNamespace:
    """Tool bindings distinguish platform shorthand and federated namespaces."""

    def test_public_bare_unknown_binding_is_rejected(self) -> None:
        from contextunity.router.cortex.compiler.validation import validate_manifest_security

        nodes: list[CompilerNodeSpec] = [
            {"name": "fetch_data", "type": "tool", "tool_binding": "export_products"}
        ]
        edges: list[CompilerEdgeSpec] = [
            {"from_node": "__start__", "to_node": "fetch_data"},
            {"from_node": "fetch_data", "to_node": "__end__"},
        ]

        try:
            validate_manifest_security(nodes, edges, EMPTY_MANIFEST)
        except Exception as error:
            assert type(error).__name__ == "RouterGraphBuilderError"
            assert "Unknown platform tool prefix" in str(error)
        else:
            raise AssertionError("Expected unknown bare binding to be rejected")

    def test_public_parser_rejects_platform_node_type(self) -> None:
        from contextunity.router.cortex.compiler import types as compiler_types

        raw_node: JsonDict = {
            "name": "extract",
            "type": "platform",
            "tool_binding": "router_extract_query",
        }

        try:
            compiler_types.coerce_compiler_node_spec(raw_node)
        except Exception as error:
            assert type(error).__name__ == "ConfigurationError"
            assert "Invalid node type" in str(error)
        else:
            raise AssertionError("Expected public parser to reject type='platform'")

    def test_public_bare_platform_binding_passes(self) -> None:
        from contextunity.router.cortex.compiler.validation import validate_manifest_security

        nodes: list[CompilerNodeSpec] = [
            {"name": "extract", "type": "tool", "tool_binding": "router_extract_query"}
        ]
        edges: list[CompilerEdgeSpec] = [
            {"from_node": "__start__", "to_node": "extract"},
            {"from_node": "extract", "to_node": "__end__"},
        ]

        validate_manifest_security(nodes, edges, EMPTY_MANIFEST)

    def test_public_namespace_binding_passes(self) -> None:
        from contextunity.router.cortex.compiler.validation import validate_manifest_security

        nodes: list[CompilerNodeSpec] = [
            {"name": "fetch_data", "type": "tool", "tool_binding": "federated:export_products"}
        ]
        edges: list[CompilerEdgeSpec] = [
            {"from_node": "__start__", "to_node": "fetch_data"},
            {"from_node": "fetch_data", "to_node": "__end__"},
        ]

        validate_manifest_security(nodes, edges, EMPTY_MANIFEST)


class TestBuildGraphOrchestrator:
    """The public graph builder exposes supported templates only."""

    def test_public_build_graph_resolves_rlm_bulk_matcher_template(self) -> None:
        from contextunity.router.cortex.builder import build_graph

        graph = build_graph("rlm_bulk_matcher")

        assert {"fetch_brands", "iterate_brands", "aggregate_results"} <= set(graph.nodes)


pytestmark = pytest.mark.ordinary
