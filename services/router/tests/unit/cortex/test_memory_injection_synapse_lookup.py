"""Synapse lookup injection and compiler integration tests."""

import pytest
from contextunity.core.exceptions import ConfigurationError


class TestSynapseLookupAutoInjection:
    """synapse_lookup: true on a node auto-injects a Synapse-query node before it."""

    def test_synapse_lookup_true_injects_query_node(self):
        from contextunity.router.cortex.compiler.memory_injection import (
            inject_synapse_query_nodes,
        )

        nodes = [{"name": "planner", "type": "llm", "config": {"synapse_lookup": True}}]
        edges = [
            {"from_node": "__start__", "to_node": "planner"},
            {"from_node": "planner", "to_node": "__end__"},
        ]

        new_nodes, _ = inject_synapse_query_nodes(nodes, edges, {}, synapse_lookup_enabled=True)

        node_names = [n["name"] for n in new_nodes]
        assert "_planner_synapse_query" in node_names
        assert len(new_nodes) == 2

    def test_synapse_lookup_true_rewires_incoming_edge(self):
        from contextunity.router.cortex.compiler.memory_injection import (
            inject_synapse_query_nodes,
        )

        nodes = [{"name": "planner", "type": "llm", "config": {"synapse_lookup": True}}]
        edges = [
            {"from_node": "__start__", "to_node": "planner"},
            {"from_node": "planner", "to_node": "__end__"},
        ]

        _, new_edges = inject_synapse_query_nodes(nodes, edges, {}, synapse_lookup_enabled=True)

        start_edges = [e for e in new_edges if e.get("from_node") == "__start__"]
        assert len(start_edges) == 1
        assert start_edges[0]["to_node"] == "_planner_synapse_query"

        query_edges = [e for e in new_edges if e.get("from_node") == "_planner_synapse_query"]
        assert len(query_edges) == 1
        assert query_edges[0]["to_node"] == "planner"

        # Original edge target rewritten in place — no direct __start__ -> planner edge left.
        assert not any(
            e.get("from_node") == "__start__" and e.get("to_node") == "planner" for e in new_edges
        )

    def test_synapse_lookup_default_flag_false_no_injection(self):
        from contextunity.router.cortex.compiler.memory_injection import (
            inject_synapse_query_nodes,
        )

        nodes = [{"name": "planner", "type": "llm", "config": {"synapse_lookup": True}}]
        edges = [
            {"from_node": "__start__", "to_node": "planner"},
            {"from_node": "planner", "to_node": "__end__"},
        ]

        new_nodes, new_edges = inject_synapse_query_nodes(nodes, edges, {})

        assert new_nodes == nodes
        assert new_edges == edges

    def test_synapse_lookup_rewrites_condition_map_target(self):
        from contextunity.router.cortex.compiler.memory_injection import (
            inject_synapse_query_nodes,
        )

        nodes = [
            {"name": "router", "type": "llm", "config": {}},
            {"name": "planner", "type": "llm", "config": {"synapse_lookup": True}},
        ]
        edges = [
            {"from_node": "__start__", "to_node": "router"},
            {
                "from_node": "router",
                "condition_key": "route",
                "condition_map": {"plan": "planner", "done": "__end__"},
            },
            {"from_node": "planner", "to_node": "__end__"},
        ]

        _, new_edges = inject_synapse_query_nodes(nodes, edges, {}, synapse_lookup_enabled=True)

        conditional_edge = next(edge for edge in new_edges if edge.get("from_node") == "router")
        assert conditional_edge["condition_map"] == {
            "plan": "_planner_synapse_query",
            "done": "__end__",
        }
        assert {"from_node": "_planner_synapse_query", "to_node": "planner"} in new_edges

    def test_synapse_lookup_without_incoming_edge_fails_closed(self):
        from contextunity.router.cortex.compiler.memory_injection import (
            inject_synapse_query_nodes,
        )

        nodes = [{"name": "planner", "type": "llm", "config": {"synapse_lookup": True}}]

        with pytest.raises(ConfigurationError, match="no incoming edge"):
            inject_synapse_query_nodes(nodes, [], {}, synapse_lookup_enabled=True)

    def test_synapse_lookup_false_no_injection(self):
        from contextunity.router.cortex.compiler.memory_injection import (
            inject_synapse_query_nodes,
        )

        nodes = [{"name": "planner", "type": "llm", "config": {"synapse_lookup": False}}]
        edges = [
            {"from_node": "__start__", "to_node": "planner"},
            {"from_node": "planner", "to_node": "__end__"},
        ]

        new_nodes, new_edges = inject_synapse_query_nodes(nodes, edges, {})

        assert new_nodes == nodes
        assert new_edges == edges

    def test_synapse_lookup_absent_no_injection(self):
        from contextunity.router.cortex.compiler.memory_injection import (
            inject_synapse_query_nodes,
        )

        nodes = [{"name": "planner", "type": "llm", "config": {}}]
        edges = [
            {"from_node": "__start__", "to_node": "planner"},
            {"from_node": "planner", "to_node": "__end__"},
        ]

        new_nodes, _ = inject_synapse_query_nodes(nodes, edges, {}, synapse_lookup_enabled=True)
        assert new_nodes == nodes

    def test_injected_synapse_query_node_is_platform_type(self):
        from contextunity.router.cortex.compiler.memory_injection import (
            inject_synapse_query_nodes,
        )

        nodes = [{"name": "planner", "type": "llm", "config": {"synapse_lookup": True}}]
        edges = [
            {"from_node": "__start__", "to_node": "planner"},
            {"from_node": "planner", "to_node": "__end__"},
        ]

        new_nodes, _ = inject_synapse_query_nodes(nodes, edges, {}, synapse_lookup_enabled=True)

        query_node = next(n for n in new_nodes if n["name"] == "_planner_synapse_query")
        assert query_node["type"] == "tool"
        assert query_node["tool_binding"] == "brain_synapse_query"
        assert query_node["config"]["state_output_key"] == "dynamic"

    def test_synapse_query_config_propagates_min_q_and_limit(self):
        from contextunity.router.cortex.compiler.memory_injection import (
            inject_synapse_query_nodes,
        )

        nodes = [
            {
                "name": "planner",
                "type": "llm",
                "config": {
                    "synapse_lookup": True,
                    "synapse_min_q": 0.85,
                    "synapse_limit": 7,
                },
            }
        ]
        edges = [
            {"from_node": "__start__", "to_node": "planner"},
            {"from_node": "planner", "to_node": "__end__"},
        ]

        new_nodes, _ = inject_synapse_query_nodes(nodes, edges, {}, synapse_lookup_enabled=True)

        query_node = next(n for n in new_nodes if n["name"] == "_planner_synapse_query")
        assert query_node["config"]["tool_config"]["min_q"] == 0.85
        assert query_node["config"]["tool_config"]["limit"] == 7

    def test_multiple_nodes_each_get_own_query_node(self):
        from contextunity.router.cortex.compiler.memory_injection import (
            inject_synapse_query_nodes,
        )

        nodes = [
            {"name": "planner", "type": "llm", "config": {"synapse_lookup": True}},
            {"name": "worker", "type": "llm", "config": {"synapse_lookup": True}},
        ]
        edges = [
            {"from_node": "__start__", "to_node": "planner"},
            {"from_node": "planner", "to_node": "worker"},
            {"from_node": "worker", "to_node": "__end__"},
        ]

        new_nodes, new_edges = inject_synapse_query_nodes(
            nodes, edges, {}, synapse_lookup_enabled=True
        )

        node_names = {n["name"] for n in new_nodes}
        assert {"_planner_synapse_query", "_worker_synapse_query"} <= node_names

        worker_incoming = [e for e in new_edges if e.get("to_node") == "worker"]
        assert len(worker_incoming) == 1
        assert worker_incoming[0]["from_node"] == "_worker_synapse_query"


class TestSynapseQueryCompilerIntegration:
    """synapse_lookup: true wired through the real build_local_graph()
    compiler (not just the standalone inject_synapse_query_nodes helper) —
    proves the injected node reaches make_secure_node with the same
    invariants as any other injected node (_memory_load, _memory_save)."""

    def _node_and_edges(self, node_config: dict) -> tuple[list[dict], list[dict]]:
        return (
            [{"name": "planner", "type": "llm", "model": "test/model", "config": node_config}],
            [
                {"from_node": "__start__", "to_node": "planner"},
                {"from_node": "planner", "to_node": "__end__"},
            ],
        )

    def _manifest_config(self) -> dict[str, object]:
        return {"services": {"brain": {"enabled": True}}}

    def test_injected_query_node_reaches_make_secure_node(self):
        from unittest.mock import patch

        from contextunity.router.cortex.compiler.builder import build_local_graph

        with (
            patch(
                "contextunity.router.cortex.compiler.memory_injection.resolve_synapse_lookup_enabled",
                return_value=True,
            ),
            patch("contextunity.router.cortex.secure_node.make_secure_node") as mock_secure,
        ):
            mock_secure.side_effect = lambda name, fn, spec=None, **kwargs: fn
            nodes, edges = self._node_and_edges({"synapse_lookup": True})

            build_local_graph(nodes, edges, self._manifest_config())

            wrapped_names = {call.args[0] for call in mock_secure.call_args_list}
            assert {"planner", "_planner_synapse_query"} <= wrapped_names

    def test_injected_query_node_is_pass_through_token(self):
        """Injected nodes (leading underscore) skip the manifest-level scope
        check and use pass_through_token, same as _memory_load/_memory_save —
        the actual scope enforcement happens inside the platform dispatch
        itself via PlatformToolRegistry.check_scopes()."""
        from unittest.mock import patch

        from contextunity.router.cortex.compiler.builder import build_local_graph

        with (
            patch(
                "contextunity.router.cortex.compiler.memory_injection.resolve_synapse_lookup_enabled",
                return_value=True,
            ),
            patch("contextunity.router.cortex.secure_node.make_secure_node") as mock_secure,
        ):
            mock_secure.side_effect = lambda name, fn, spec=None, **kwargs: fn
            nodes, edges = self._node_and_edges({"synapse_lookup": True})

            build_local_graph(nodes, edges, self._manifest_config())

            query_call = next(
                call
                for call in mock_secure.call_args_list
                if call.args[0] == "_planner_synapse_query"
            )
            assert query_call.kwargs.get("pass_through_token") is True
            assert query_call.kwargs.get("requires_llm") is False

    def test_no_synapse_lookup_no_injected_node(self):
        from unittest.mock import patch

        from contextunity.router.cortex.compiler.builder import build_local_graph

        with patch("contextunity.router.cortex.secure_node.make_secure_node") as mock_secure:
            mock_secure.side_effect = lambda name, fn, spec=None, **kwargs: fn
            nodes, edges = self._node_and_edges({})

            build_local_graph(nodes, edges, {})

            wrapped_names = {call.args[0] for call in mock_secure.call_args_list}
            assert wrapped_names == {"planner"}

    def test_synapse_lookup_disabled_fails_compile(self):
        from unittest.mock import patch

        from contextunity.router.core.exceptions import RouterGraphBuilderError
        from contextunity.router.cortex.compiler.builder import build_local_graph

        nodes, edges = self._node_and_edges({"synapse_lookup": True})
        with (
            patch(
                "contextunity.router.cortex.compiler.memory_injection.resolve_synapse_lookup_enabled",
                return_value=False,
            ),
            pytest.raises(RouterGraphBuilderError, match="synapse_lookup"),
        ):
            build_local_graph(nodes, edges, self._manifest_config())

    def test_injected_query_node_counts_toward_max_nodes(self):
        from unittest.mock import patch

        from contextunity.router.core.exceptions import RouterGraphBuilderError
        from contextunity.router.cortex.compiler.builder import build_local_graph

        nodes, edges = self._node_and_edges({"synapse_lookup": True})
        with (
            patch(
                "contextunity.router.cortex.compiler.memory_injection.resolve_synapse_lookup_enabled",
                return_value=True,
            ),
            pytest.raises(RouterGraphBuilderError, match="max_nodes"),
        ):
            build_local_graph(nodes, edges, self._manifest_config(), max_nodes=1)
