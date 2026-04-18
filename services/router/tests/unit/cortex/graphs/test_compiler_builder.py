"""Test edge integrity and service dependency validation for Graph Compiler.

RED phase: Tests define the contracts for edge validation, service dependency
checking, and federated binding cross-referencing in _validate_manifest_security().
"""

import pytest
from contextunity.core.exceptions import GraphBuilderError


class TestEdgeIntegrityValidation:
    """M3.8: Every from:/to: must reference an existing node name or __start__/__end__."""

    def _build(self, nodes, edges, config=None):
        from contextunity.router.cortex.graphs.compiler.builder import build_custom_graph

        return build_custom_graph(nodes, edges, config or {})

    def test_edge_to_nonexistent_node_rejected(self):
        nodes = [{"name": "classifier", "type": "llm", "model": "test/model"}]
        edges = [
            {"from": "__start__", "to": "classifier"},
            {"from": "classifier", "to": "phantom_node"},  # does not exist
        ]
        with pytest.raises(GraphBuilderError, match="phantom_node"):
            self._build(nodes, edges)

    def test_edge_from_nonexistent_node_rejected(self):
        nodes = [{"name": "classifier", "type": "llm", "model": "test/model"}]
        edges = [
            {"from": "phantom_node", "to": "classifier"},  # does not exist
        ]
        with pytest.raises(GraphBuilderError, match="phantom_node"):
            self._build(nodes, edges)

    def test_valid_edges_with_start_end_pass(self):
        nodes = [
            {"name": "step_a", "type": "llm", "model": "test/model"},
            {"name": "step_b", "type": "llm", "model": "test/model"},
        ]
        edges = [
            {"from": "__start__", "to": "step_a"},
            {"from": "step_a", "to": "step_b"},
            {"from": "step_b", "to": "__end__"},
        ]
        # Should compile without error
        graph = self._build(nodes, edges)
        assert graph is not None

    def test_conditional_edge_with_nonexistent_target_rejected(self):
        nodes = [{"name": "router_node", "type": "llm", "model": "test/model"}]
        edges = [
            {"from": "__start__", "to": "router_node"},
            {
                "from": "router_node",
                "condition_key": "route",
                "condition_map": {
                    "path_a": "phantom_a",  # does not exist
                    "default": "__end__",
                },
            },
        ]
        with pytest.raises(GraphBuilderError, match="phantom_a"):
            self._build(nodes, edges)

    def test_conditional_edge_with_all_valid_targets_pass(self):
        nodes = [
            {"name": "router_node", "type": "llm", "model": "test/model"},
            {"name": "path_a_node", "type": "llm", "model": "test/model"},
        ]
        edges = [
            {"from": "__start__", "to": "router_node"},
            {
                "from": "router_node",
                "condition_key": "route",
                "condition_map": {
                    "go_a": "path_a_node",
                    "done": "__end__",
                },
            },
            {"from": "path_a_node", "to": "__end__"},
        ]
        graph = self._build(nodes, edges)
        assert graph is not None


class TestServiceDependencyValidation:
    """M3.5: Platform nodes require their target service enabled in config."""

    def _build(self, nodes, edges, config=None):
        from contextunity.router.cortex.graphs.compiler.builder import build_custom_graph

        return build_custom_graph(nodes, edges, config or {})

    def test_brain_tool_without_brain_enabled_rejected(self):
        nodes = [
            {
                "name": "search_kb",
                "type": "platform",
                "tool_binding": "brain_search",
            }
        ]
        edges = [
            {"from": "__start__", "to": "search_kb"},
            {"from": "search_kb", "to": "__end__"},
        ]
        # No services config → brain not enabled → rejected
        with pytest.raises(GraphBuilderError, match="brain"):
            self._build(nodes, edges, config={})

    def test_brain_tool_with_brain_enabled_passes(self):
        nodes = [
            {
                "name": "search_kb",
                "type": "platform",
                "tool_binding": "brain_search",
            }
        ]
        edges = [
            {"from": "__start__", "to": "search_kb"},
            {"from": "search_kb", "to": "__end__"},
        ]
        config = {"services": {"brain": {"enabled": True}}}
        # Should compile
        graph = self._build(nodes, edges, config=config)
        assert graph is not None


class TestFederatedBindingCrossReference:
    """M3.6: Federated node's tool_binding must exist in router.tools[]."""

    def _build(self, nodes, edges, config=None):
        from contextunity.router.cortex.graphs.compiler.builder import build_custom_graph

        return build_custom_graph(nodes, edges, config or {})

    def test_federated_binding_not_in_tools_rejected(self):
        nodes = [
            {
                "name": "fetch_data",
                "type": "federated",
                "tool_binding": "export_products",
            }
        ]
        edges = [
            {"from": "__start__", "to": "fetch_data"},
            {"from": "fetch_data", "to": "__end__"},
        ]
        # No tools registered → binding unresolvable → rejected
        config = {"tools": []}
        with pytest.raises(GraphBuilderError, match="export_products"):
            self._build(nodes, edges, config=config)

    def test_federated_binding_in_tools_passes(self):
        nodes = [
            {
                "name": "fetch_data",
                "type": "federated",
                "tool_binding": "export_products",
            }
        ]
        edges = [
            {"from": "__start__", "to": "fetch_data"},
            {"from": "fetch_data", "to": "__end__"},
        ]
        config = {"tools": ["export_products"]}
        graph = self._build(nodes, edges, config=config)
        assert graph is not None
