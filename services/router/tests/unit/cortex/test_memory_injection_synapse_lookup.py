"""Synapse lookup injection and composed compiler seams."""

from copy import deepcopy

import pytest
from contextunity.core.exceptions import ConfigurationError
from pydantic import ValidationError

from contextunity.router.core.exceptions import RouterGraphBuilderError
from contextunity.router.cortex.compiler.builder import build_local_graph
from contextunity.router.cortex.compiler.memory_injection import inject_synapse_query_nodes
from contextunity.router.cortex.compiler.memory_injection.config import (
    build_synapse_lookup_config,
)
from contextunity.router.cortex.compiler.node_config import NodeConfig
from contextunity.router.cortex.compiler.platform_tools.brain import BrainSynapseQueryConfig
from contextunity.router.cortex.compiler.platform_tools.brain.read_common import (
    synapse_query_cache_key,
)
from contextunity.router.cortex.compiler.types import (
    CompilerEdgeSpec,
    CompilerNodeSpec,
    ProjectManifest,
)


class TestSynapseLookupAutoInjection:
    """Node opt-in injects a bounded Brain synapse query before the target."""

    @staticmethod
    def _edges(*names: str) -> list[CompilerEdgeSpec]:
        return [
            {"from_node": "__start__", "to_node": names[0]},
            *[{"from_node": source, "to_node": target} for source, target in zip(names, names[1:])],
            {"from_node": names[-1], "to_node": "__end__"},
        ]

    def test_synapse_lookup_true_injects_query_node(self) -> None:
        nodes: list[CompilerNodeSpec] = [
            {"name": "planner", "type": "llm", "config": {"synapse_lookup": True}}
        ]

        new_nodes, new_edges = inject_synapse_query_nodes(
            nodes, self._edges("planner"), {}, synapse_lookup_enabled=True
        )

        assert {node.get("name") for node in new_nodes} == {"planner", "_planner_synapse_query"}
        assert {"from_node": "__start__", "to_node": "_planner_synapse_query"} in new_edges
        assert {"from_node": "_planner_synapse_query", "to_node": "planner"} in new_edges

    def test_synapse_lookup_rewrites_condition_map_target(self) -> None:
        nodes: list[CompilerNodeSpec] = [
            {"name": "router", "type": "llm", "config": {}},
            {"name": "planner", "type": "llm", "config": {"synapse_lookup": True}},
        ]
        edges: list[CompilerEdgeSpec] = [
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
        assert conditional_edge.get("condition_map") == {
            "plan": "_planner_synapse_query",
            "done": "__end__",
        }

    def test_synapse_lookup_without_incoming_edge_fails_closed(self) -> None:
        nodes: list[CompilerNodeSpec] = [
            {"name": "planner", "type": "llm", "config": {"synapse_lookup": True}}
        ]

        with pytest.raises(ConfigurationError, match="no incoming edge"):
            inject_synapse_query_nodes(nodes, [], {}, synapse_lookup_enabled=True)

    def test_synapse_lookup_false_no_injection(self) -> None:
        nodes: list[CompilerNodeSpec] = [
            {"name": "planner", "type": "llm", "config": {"synapse_lookup": False}}
        ]
        edges = self._edges("planner")

        assert inject_synapse_query_nodes(nodes, edges, {}, synapse_lookup_enabled=True) == (
            nodes,
            edges,
        )

    def test_synapse_lookup_absent_no_injection(self) -> None:
        nodes: list[CompilerNodeSpec] = [{"name": "planner", "type": "llm", "config": {}}]
        edges = self._edges("planner")

        assert inject_synapse_query_nodes(nodes, edges, {}, synapse_lookup_enabled=True) == (
            nodes,
            edges,
        )

    def test_injected_synapse_query_node_is_platform_type(self) -> None:
        nodes: list[CompilerNodeSpec] = [
            {"name": "planner", "type": "llm", "config": {"synapse_lookup": True}}
        ]
        new_nodes, _ = inject_synapse_query_nodes(
            nodes, self._edges("planner"), {}, synapse_lookup_enabled=True
        )

        query_node = next(
            node for node in new_nodes if node.get("name") == "_planner_synapse_query"
        )
        config = NodeConfig.model_validate(query_node.get("config"))
        assert query_node.get("type") == "tool"
        assert query_node.get("tool_binding") == "brain_synapse_query"
        assert config.state_output_key == "dynamic"

    def test_synapse_query_config_propagates_min_q_and_limit(self) -> None:
        nodes: list[CompilerNodeSpec] = [
            {
                "name": "planner",
                "type": "llm",
                "config": {"synapse_lookup": True, "synapse_min_q": 0.85, "synapse_limit": 7},
            }
        ]
        new_nodes, _ = inject_synapse_query_nodes(
            nodes, self._edges("planner"), {}, synapse_lookup_enabled=True
        )

        query_node = next(
            node for node in new_nodes if node.get("name") == "_planner_synapse_query"
        )
        config = NodeConfig.model_validate(query_node.get("config"))
        assert config.tool_config == {"min_q": 0.85, "limit": 7}

    def test_synapse_query_config_preserves_defaults_and_omits_empty_filters(self) -> None:
        nodes: list[CompilerNodeSpec] = [
            {"name": "planner", "type": "llm", "config": {"synapse_lookup": True}}
        ]

        new_nodes, _ = inject_synapse_query_nodes(
            nodes, self._edges("planner"), {}, synapse_lookup_enabled=True
        )

        query_node = next(
            node for node in new_nodes if node.get("name") == "_planner_synapse_query"
        )
        config = NodeConfig.model_validate(query_node.get("config"))
        assert config.tool_config == {"min_q": 0.7, "limit": 3}
        assert (
            BrainSynapseQueryConfig.model_validate(config.tool_config).model_dump(exclude_none=True)
            == config.tool_config
        )

    @pytest.mark.parametrize(
        ("filter_name", "filter_value"),
        [
            ("action_type", "tool_call"),
            ("agent_id", "planner-agent"),
            ("node_role", "planner"),
            ("status", "active"),
            ("scope_path", "acme.support"),
        ],
    )
    def test_synapse_query_config_propagates_each_filter_without_swapping(
        self, filter_name: str, filter_value: str
    ) -> None:
        source_filters = {
            "synapse_action_type": "tool_call",
            "synapse_agent_id": "planner-agent",
            "synapse_node_role": "planner",
            "synapse_status": "active",
            "synapse_scope_path": "acme.support",
        }
        expected_filters = {
            "action_type": "tool_call",
            "agent_id": "planner-agent",
            "node_role": "planner",
            "status": "active",
            "scope_path": "acme.support",
        }
        node_config: dict[str, object] = {
            "synapse_lookup": True,
            "synapse_min_q": 0.85,
            "synapse_limit": 7,
            **source_filters,
        }
        original_config = deepcopy(node_config)

        new_nodes, _ = inject_synapse_query_nodes(
            [{"name": "planner", "type": "llm", "config": node_config}],
            self._edges("planner"),
            {},
            synapse_lookup_enabled=True,
        )

        query_node = next(
            node for node in new_nodes if node.get("name") == "_planner_synapse_query"
        )
        query_config = NodeConfig.model_validate(query_node.get("config"))
        assert query_config.tool_config[filter_name] == filter_value
        assert query_config.tool_config == {
            "min_q": 0.85,
            "limit": 7,
            **expected_filters,
        }
        assert (
            BrainSynapseQueryConfig.model_validate(query_config.tool_config).model_dump(
                exclude_none=True
            )
            == query_config.tool_config
        )
        assert node_config == original_config

    @pytest.mark.parametrize(
        "filter_name",
        ["action_type", "agent_id", "node_role", "status", "scope_path"],
    )
    def test_synapse_query_filter_participates_in_cache_identity(self, filter_name: str) -> None:
        base = {
            "synapse_lookup": True,
            "synapse_action_type": "tool_call",
            "synapse_agent_id": "planner-agent",
            "synapse_node_role": "planner",
            "synapse_status": "active",
            "synapse_scope_path": "acme.support",
        }
        changed = {**base, f"synapse_{filter_name}": f"other-{filter_name}"}

        first = BrainSynapseQueryConfig.model_validate(
            {
                key: value
                for key, value in build_synapse_lookup_config(base).items()
                if key != "enabled"
            }
        )
        second = BrainSynapseQueryConfig.model_validate(
            {
                key: value
                for key, value in build_synapse_lookup_config(changed).items()
                if key != "enabled"
            }
        )

        assert synapse_query_cache_key("tenant-1", first) != synapse_query_cache_key(
            "tenant-1", second
        )

    @pytest.mark.parametrize(
        ("filter_name", "malformed_value"),
        [
            ("synapse_action_type", ["tool_call"]),
            ("synapse_agent_id", {"id": "planner-agent"}),
            ("synapse_node_role", ["planner"]),
            ("synapse_status", {"status": "active"}),
            ("synapse_scope_path", ["acme.support"]),
        ],
    )
    def test_synapse_query_rejects_malformed_filter_values(
        self, filter_name: str, malformed_value: object
    ) -> None:
        with pytest.raises(ValidationError):
            build_synapse_lookup_config({"synapse_lookup": True, filter_name: malformed_value})

    def test_multiple_nodes_each_get_own_query_node(self) -> None:
        nodes: list[CompilerNodeSpec] = [
            {"name": "planner", "type": "llm", "config": {"synapse_lookup": True}},
            {"name": "worker", "type": "llm", "config": {"synapse_lookup": True}},
        ]

        new_nodes, new_edges = inject_synapse_query_nodes(
            nodes, self._edges("planner", "worker"), {}, synapse_lookup_enabled=True
        )

        assert {node.get("name") for node in new_nodes} >= {
            "_planner_synapse_query",
            "_worker_synapse_query",
        }
        assert {"from_node": "_worker_synapse_query", "to_node": "worker"} in new_edges


class TestSynapseQueryCompilerIntegration:
    """The public compiler seam accepts or rejects synapse lookup topology."""

    @staticmethod
    def _node_and_edges(
        node_config: dict[str, object],
    ) -> tuple[list[CompilerNodeSpec], list[CompilerEdgeSpec]]:
        return (
            [{"name": "planner", "type": "llm", "model": "test/model", "config": node_config}],
            [
                {"from_node": "__start__", "to_node": "planner"},
                {"from_node": "planner", "to_node": "__end__"},
            ],
        )

    @staticmethod
    def _manifest_config(enabled: bool) -> ProjectManifest:
        return {
            "config": {"memory": {"synapse_lookup": {"enabled": enabled}}},
            "services": {"brain": {"enabled": True}},
        }

    def test_injected_query_node_reaches_make_secure_node(self) -> None:
        nodes, edges = self._node_and_edges({"synapse_lookup": True})

        graph = build_local_graph(nodes, edges, self._manifest_config(True))

        assert {"planner", "_planner_synapse_query"} <= set(graph.nodes)

    def test_build_local_graph_accepts_synapse_filter_configuration(self) -> None:
        nodes, edges = self._node_and_edges(
            {
                "synapse_lookup": True,
                "synapse_action_type": "tool_call",
                "synapse_agent_id": "planner-agent",
                "synapse_node_role": "planner",
                "synapse_status": "active",
                "synapse_scope_path": "acme.support",
            }
        )

        graph = build_local_graph(nodes, edges, self._manifest_config(True))

        assert "_planner_synapse_query" in graph.nodes

    def test_no_synapse_lookup_no_injected_node(self) -> None:
        nodes, edges = self._node_and_edges({})

        graph = build_local_graph(nodes, edges, self._manifest_config(True))

        assert "planner" in graph.nodes
        assert "_planner_synapse_query" not in graph.nodes

    def test_synapse_lookup_disabled_fails_compile(self) -> None:
        nodes, edges = self._node_and_edges({"synapse_lookup": True})

        with pytest.raises(RouterGraphBuilderError, match="synapse_lookup"):
            build_local_graph(nodes, edges, self._manifest_config(False))

    def test_injected_query_node_counts_toward_max_nodes(self) -> None:
        nodes, edges = self._node_and_edges({"synapse_lookup": True})

        with pytest.raises(RouterGraphBuilderError, match="max_nodes"):
            build_local_graph(nodes, edges, self._manifest_config(True), max_nodes=1)


pytestmark = pytest.mark.ordinary
