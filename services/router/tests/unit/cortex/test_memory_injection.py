"""Tests for Brain Phase C — compiler memory integration.

Tests: config.memory.inject auto-injection, retrieval depth tiers,
synapse_lookup on LLM nodes.
Memory chain: _memory_load → first_node ... last_node → _memory_save
PII scanning is internal to brain_memory_write (via Zero), not a graph node.
"""

import pytest
from contextunity.core.exceptions import ConfigurationError


class TestMemoryAutoInjection:
    """config.memory.inject: true auto-injects memory_load and memory_save nodes."""

    def test_memory_true_injects_two_nodes(self):
        """memory: true → 2 extra nodes (_memory_load, _memory_save)."""
        from contextunity.router.cortex.compiler.memory_injection import (
            inject_memory_nodes,
        )

        nodes = [
            {"name": "generator", "type": "llm", "config": {}},
            {"name": "reflector", "type": "llm", "config": {}},
        ]
        edges = [
            {"from_node": "__start__", "to_node": "generator"},
            {"from_node": "generator", "to_node": "reflector"},
            {"from_node": "reflector", "to_node": "__end__"},
        ]
        graph_config = {"config": {"memory": {"inject": True}}}

        new_nodes, new_edges = inject_memory_nodes(nodes, edges, graph_config)

        node_names = [n["name"] for n in new_nodes]
        assert "_memory_load" in node_names
        assert "_memory_save" in node_names
        assert len(new_nodes) == 4  # 2 original + 2 injected

    def test_memory_true_rewires_start_edge(self):
        """__start__ → first_node becomes __start__ → _memory_load → first_node."""
        from contextunity.router.cortex.compiler.memory_injection import (
            inject_memory_nodes,
        )

        nodes = [{"name": "generator", "type": "llm", "config": {}}]
        edges = [
            {"from_node": "__start__", "to_node": "generator"},
            {"from_node": "generator", "to_node": "__end__"},
        ]
        graph_config = {"config": {"memory": {"inject": True}}}

        _, new_edges = inject_memory_nodes(nodes, edges, graph_config)

        start_edges = [e for e in new_edges if e.get("from_node") == "__start__"]
        assert len(start_edges) == 1
        assert start_edges[0]["to_node"] == "_memory_load"

        load_edges = [e for e in new_edges if e.get("from_node") == "_memory_load"]
        assert len(load_edges) == 1
        assert load_edges[0]["to_node"] == "generator"

    def test_memory_true_rewires_end_edge(self):
        """last_node → __end__ becomes last_node → _memory_save → __end__."""
        from contextunity.router.cortex.compiler.memory_injection import (
            inject_memory_nodes,
        )

        nodes = [{"name": "generator", "type": "llm", "config": {}}]
        edges = [
            {"from_node": "__start__", "to_node": "generator"},
            {"from_node": "generator", "to_node": "__end__"},
        ]
        graph_config = {"config": {"memory": {"inject": True}}}

        _, new_edges = inject_memory_nodes(nodes, edges, graph_config)

        gen_edges = [e for e in new_edges if e.get("from_node") == "generator"]
        assert len(gen_edges) == 1
        assert gen_edges[0]["to_node"] == "_memory_save"

        save_edges = [e for e in new_edges if e.get("from_node") == "_memory_save"]
        assert len(save_edges) == 1
        assert save_edges[0]["to_node"] == "__end__"

    def test_memory_false_no_injection(self):
        """memory: false → no changes."""
        from contextunity.router.cortex.compiler.memory_injection import (
            inject_memory_nodes,
        )

        nodes = [{"name": "generator", "type": "llm", "config": {}}]
        edges = [
            {"from_node": "__start__", "to_node": "generator"},
            {"from_node": "generator", "to_node": "__end__"},
        ]
        graph_config = {"config": {"memory": {"inject": False}}}

        new_nodes, new_edges = inject_memory_nodes(nodes, edges, graph_config)

        assert len(new_nodes) == 1
        assert new_nodes == nodes

    def test_memory_absent_no_injection(self):
        """No config.memory → no changes."""
        from contextunity.router.cortex.compiler.memory_injection import (
            inject_memory_nodes,
        )

        nodes = [{"name": "gen", "type": "llm", "config": {}}]
        edges = [
            {"from_node": "__start__", "to_node": "gen"},
            {"from_node": "gen", "to_node": "__end__"},
        ]
        graph_config = {"config": {}}

        new_nodes, new_edges = inject_memory_nodes(nodes, edges, graph_config)
        assert len(new_nodes) == 1

    def test_injected_nodes_are_platform_type(self):
        """Injected memory nodes must be tool type with brain bindings."""
        from contextunity.router.cortex.compiler.memory_injection import (
            inject_memory_nodes,
        )

        nodes = [{"name": "gen", "type": "llm", "config": {}}]
        edges = [
            {"from_node": "__start__", "to_node": "gen"},
            {"from_node": "gen", "to_node": "__end__"},
        ]
        graph_config = {"config": {"memory": {"inject": True}}}

        new_nodes, _ = inject_memory_nodes(nodes, edges, graph_config)

        load_node = next(n for n in new_nodes if n["name"] == "_memory_load")
        save_node = next(n for n in new_nodes if n["name"] == "_memory_save")

        assert load_node["type"] == "tool"
        assert load_node["tool_binding"] == "brain_memory_read"
        assert save_node["type"] == "tool"
        assert save_node["tool_binding"] == "brain_memory_write"

    def test_memory_save_has_pii_scan_flag(self):
        """_memory_save config includes pii_scan: true for executor-level PII via Zero."""
        from contextunity.router.cortex.compiler.memory_injection import (
            inject_memory_nodes,
        )

        nodes = [{"name": "gen", "type": "llm", "config": {}}]
        edges = [
            {"from_node": "__start__", "to_node": "gen"},
            {"from_node": "gen", "to_node": "__end__"},
        ]
        graph_config = {"config": {"memory": {"inject": True}}}

        new_nodes, _ = inject_memory_nodes(nodes, edges, graph_config, synapse_lookup_enabled=True)

        save_node = next(n for n in new_nodes if n["name"] == "_memory_save")
        assert save_node["config"]["tool_config"]["pii_scan"] is True

    def test_memory_depth_propagated_to_load_node(self):
        """config.memory.depth's episodes_limit propagates to _memory_load's last_n."""
        from contextunity.router.cortex.compiler.memory_injection import (
            inject_memory_nodes,
        )

        nodes = [{"name": "gen", "type": "llm", "config": {}}]
        edges = [
            {"from_node": "__start__", "to_node": "gen"},
            {"from_node": "gen", "to_node": "__end__"},
        ]
        graph_config = {
            "config": {"memory": {"inject": True, "depth": "deep"}},
        }

        new_nodes, _ = inject_memory_nodes(nodes, edges, graph_config, synapse_lookup_enabled=True)

        load_node = next(n for n in new_nodes if n["name"] == "_memory_load")
        assert load_node["config"]["tool_config"]["last_n"] == 10
        assert load_node["config"]["tool_config"]["include_facts"] is True
        assert load_node["config"]["tool_config"]["include_episodes"] is True

    def test_shallow_depth_disables_episodes_on_load_node(self):
        """shallow tier's include_episodes: False must reach _memory_load's config
        so brain_memory_read_executor skips the episodes call entirely."""
        from contextunity.router.cortex.compiler.memory_injection import (
            inject_memory_nodes,
        )

        nodes = [{"name": "gen", "type": "llm", "config": {}}]
        edges = [
            {"from_node": "__start__", "to_node": "gen"},
            {"from_node": "gen", "to_node": "__end__"},
        ]
        graph_config = {"config": {"memory": {"inject": True, "depth": "shallow"}}}

        new_nodes, _ = inject_memory_nodes(nodes, edges, graph_config, synapse_lookup_enabled=True)

        load_node = next(n for n in new_nodes if n["name"] == "_memory_load")
        assert load_node["config"]["tool_config"]["include_episodes"] is False
        assert load_node["config"]["tool_config"]["include_facts"] is True
        assert load_node["config"]["tool_config"]["facts_limit"] == 10

    def test_memory_load_config_validates_against_real_schema(self):
        """The node's tool_config must actually validate against
        BrainMemoryReadConfig — this is the exact contract the compiled
        graph enforces at dispatch time via PlatformToolRegistry."""
        from contextunity.router.cortex.compiler.memory_injection import (
            inject_memory_nodes,
        )
        from contextunity.router.cortex.compiler.platform_tools.brain import (
            BrainMemoryReadConfig,
        )

        nodes = [{"name": "gen", "type": "llm", "config": {}}]
        edges = [
            {"from_node": "__start__", "to_node": "gen"},
            {"from_node": "gen", "to_node": "__end__"},
        ]
        for depth in ("shallow", "standard", "deep", "research"):
            graph_config = {"config": {"memory": {"inject": True, "depth": depth}}}
            new_nodes, _ = inject_memory_nodes(nodes, edges, graph_config)
            load_node = next(n for n in new_nodes if n["name"] == "_memory_load")
            BrainMemoryReadConfig(**load_node["config"]["tool_config"])


class TestDepthTierSynapseInjection:
    """deep/research depth tiers auto-inject a _memory_synapse_query node
    chained after _memory_load, on a separate state key from facts/episodes."""

    def _nodes_and_edges(self):
        return (
            [{"name": "gen", "type": "llm", "config": {}}],
            [
                {"from_node": "__start__", "to_node": "gen"},
                {"from_node": "gen", "to_node": "__end__"},
            ],
        )

    def test_shallow_depth_does_not_inject_synapse_node(self):
        from contextunity.router.cortex.compiler.memory_injection import (
            inject_memory_nodes,
        )

        nodes, edges = self._nodes_and_edges()
        graph_config = {"config": {"memory": {"inject": True, "depth": "shallow"}}}

        new_nodes, _ = inject_memory_nodes(nodes, edges, graph_config, synapse_lookup_enabled=True)
        assert not any(n["name"] == "_memory_synapse_query" for n in new_nodes)

    def test_standard_depth_does_not_inject_synapse_node(self):
        from contextunity.router.cortex.compiler.memory_injection import (
            inject_memory_nodes,
        )

        nodes, edges = self._nodes_and_edges()
        graph_config = {"config": {"memory": {"inject": True, "depth": "standard"}}}

        new_nodes, _ = inject_memory_nodes(nodes, edges, graph_config)
        assert not any(n["name"] == "_memory_synapse_query" for n in new_nodes)

    def test_deep_depth_without_rollout_flag_does_not_inject_synapse_node(self):
        from contextunity.router.cortex.compiler.memory_injection import (
            inject_memory_nodes,
        )

        nodes, edges = self._nodes_and_edges()
        graph_config = {"config": {"memory": {"inject": True, "depth": "deep"}}}

        new_nodes, _ = inject_memory_nodes(nodes, edges, graph_config)
        assert not any(n["name"] == "_memory_synapse_query" for n in new_nodes)

    def test_deep_depth_injects_synapse_node_with_limit_10(self):
        from contextunity.router.cortex.compiler.memory_injection import (
            inject_memory_nodes,
        )

        nodes, edges = self._nodes_and_edges()
        graph_config = {"config": {"memory": {"inject": True, "depth": "deep"}}}

        new_nodes, _ = inject_memory_nodes(nodes, edges, graph_config, synapse_lookup_enabled=True)

        synapse_node = next(n for n in new_nodes if n["name"] == "_memory_synapse_query")
        assert synapse_node["type"] == "tool"
        assert synapse_node["tool_binding"] == "brain_synapse_query"
        assert synapse_node["config"]["state_output_key"] == "memory_synapses"
        assert synapse_node["config"]["tool_config"]["limit"] == 10

    def test_research_depth_injects_synapse_node_with_limit_25(self):
        from contextunity.router.cortex.compiler.memory_injection import (
            inject_memory_nodes,
        )

        nodes, edges = self._nodes_and_edges()
        graph_config = {"config": {"memory": {"inject": True, "depth": "research"}}}

        new_nodes, _ = inject_memory_nodes(nodes, edges, graph_config, synapse_lookup_enabled=True)

        synapse_node = next(n for n in new_nodes if n["name"] == "_memory_synapse_query")
        assert synapse_node["config"]["tool_config"]["limit"] == 25

    def test_synapse_node_chained_after_memory_load(self):
        from contextunity.router.cortex.compiler.memory_injection import (
            inject_memory_nodes,
        )

        nodes, edges = self._nodes_and_edges()
        graph_config = {"config": {"memory": {"inject": True, "depth": "deep"}}}

        _, new_edges = inject_memory_nodes(nodes, edges, graph_config, synapse_lookup_enabled=True)

        start_edges = [e for e in new_edges if e.get("from_node") == "__start__"]
        assert start_edges[0]["to_node"] == "_memory_load"

        load_edges = [e for e in new_edges if e.get("from_node") == "_memory_load"]
        assert len(load_edges) == 1
        assert load_edges[0]["to_node"] == "_memory_synapse_query"

        synapse_edges = [e for e in new_edges if e.get("from_node") == "_memory_synapse_query"]
        assert len(synapse_edges) == 1
        assert synapse_edges[0]["to_node"] == "gen"

    def test_synapse_filter_overrides_propagate(self):
        from contextunity.router.cortex.compiler.memory_injection import (
            inject_memory_nodes,
        )

        nodes, edges = self._nodes_and_edges()
        graph_config = {
            "config": {
                "memory": {
                    "inject": True,
                    "depth": "deep",
                    "synapse_min_q": 0.85,
                    "synapse_node_role": "worker",
                    "synapse_action_type": "tool_call",
                    "synapse_scope_path": "acme.support",
                }
            }
        }

        new_nodes, _ = inject_memory_nodes(nodes, edges, graph_config, synapse_lookup_enabled=True)

        synapse_node = next(n for n in new_nodes if n["name"] == "_memory_synapse_query")
        tool_cfg = synapse_node["config"]["tool_config"]
        assert tool_cfg["min_q"] == 0.85
        assert tool_cfg["node_role"] == "worker"
        assert tool_cfg["action_type"] == "tool_call"
        assert tool_cfg["scope_path"] == "acme.support"

    def test_synapse_scope_path_does_not_leak_into_memory_load(self):
        """synapse_scope_path filters only _memory_synapse_query, never BrainCell reads."""
        from contextunity.router.cortex.compiler.memory_injection import (
            inject_memory_nodes,
        )
        from contextunity.router.cortex.compiler.platform_tools.brain import (
            BrainMemoryReadConfig,
        )

        nodes, edges = self._nodes_and_edges()
        graph_config = {
            "config": {
                "memory": {
                    "inject": True,
                    "depth": "deep",
                    "synapse_scope_path": "acme.synapses.only",
                }
            }
        }

        new_nodes, _ = inject_memory_nodes(nodes, edges, graph_config, synapse_lookup_enabled=True)

        load_node = next(n for n in new_nodes if n["name"] == "_memory_load")
        load_cfg = load_node["config"]["tool_config"]
        assert "scope_path" not in load_cfg
        BrainMemoryReadConfig(**load_cfg)

        synapse_node = next(n for n in new_nodes if n["name"] == "_memory_synapse_query")
        synapse_cfg = synapse_node["config"]["tool_config"]
        assert synapse_cfg["scope_path"] == "acme.synapses.only"

    def test_cell_scope_and_synapse_scope_are_independent(self):
        """scope_path (cells) and synapse_scope_path (synapses) must not cross-apply."""
        from contextunity.router.cortex.compiler.memory_injection import (
            inject_memory_nodes,
        )

        nodes, edges = self._nodes_and_edges()
        graph_config = {
            "config": {
                "memory": {
                    "inject": True,
                    "depth": "deep",
                    "scope_path": "acme.cells",
                    "synapse_scope_path": "acme.synapses",
                }
            }
        }

        new_nodes, _ = inject_memory_nodes(nodes, edges, graph_config, synapse_lookup_enabled=True)

        load_cfg = next(n for n in new_nodes if n["name"] == "_memory_load")["config"][
            "tool_config"
        ]
        synapse_cfg = next(n for n in new_nodes if n["name"] == "_memory_synapse_query")["config"][
            "tool_config"
        ]
        assert load_cfg["scope_path"] == "acme.cells"
        assert synapse_cfg["scope_path"] == "acme.synapses"

    def test_invalid_synapse_min_q_raises_validation_error(self):
        from contextunity.core.exceptions import ConfigurationError

        from contextunity.router.cortex.compiler.memory_injection import (
            inject_memory_nodes,
        )

        nodes, edges = self._nodes_and_edges()
        graph_config = {
            "config": {"memory": {"inject": True, "depth": "deep", "synapse_min_q": 1.5}}
        }

        # resolve_graph_memory_settings fail-closes as ConfigurationError
        with pytest.raises(ConfigurationError, match="Invalid memory config"):
            inject_memory_nodes(nodes, edges, graph_config, synapse_lookup_enabled=True)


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


class TestRetrievalDepthTiers:
    """Retrieval depth tier configuration for brain_memory_read."""

    def test_shallow_config(self):
        from contextunity.router.cortex.compiler.memory_injection import (
            get_retrieval_params,
        )

        params = get_retrieval_params("shallow")
        assert params["include_facts"] is True
        assert params["include_episodes"] is False
        assert params["facts_limit"] == 10

    def test_standard_config(self):
        from contextunity.router.cortex.compiler.memory_injection import (
            get_retrieval_params,
        )

        params = get_retrieval_params("standard")
        assert params["include_facts"] is True
        assert params["include_episodes"] is True
        assert params["episodes_limit"] == 5

    def test_deep_config(self):
        from contextunity.router.cortex.compiler.memory_injection import (
            get_retrieval_params,
        )

        params = get_retrieval_params("deep")
        assert params["include_synapses"] is True

    def test_research_config_is_bounded_without_full_scan_flag(self):
        from contextunity.router.cortex.compiler.memory_injection import (
            get_retrieval_params,
        )

        params = get_retrieval_params("research")
        assert params["include_synapses"] is True
        assert params["synapses_limit"] == 25
        unsupported_key = "full_history" + "_scan"
        assert unsupported_key not in params

    def test_default_is_standard(self):
        from contextunity.router.cortex.compiler.memory_injection import (
            get_retrieval_params,
        )

        params = get_retrieval_params(None)
        assert params["include_episodes"] is True
        assert params["include_synapses"] is False

    def test_invalid_depth_raises_configuration_error(self):
        """Invalid depth tier → ConfigurationError, not silent fallback."""
        from contextunity.router.cortex.compiler.memory_injection import (
            get_retrieval_params,
        )

        with pytest.raises(ConfigurationError, match="Invalid memory depth"):
            get_retrieval_params("../../malicious")

    def test_unknown_depth_raises_configuration_error(self):
        """Unknown depth tier name → ConfigurationError."""
        from contextunity.router.cortex.compiler.memory_injection import (
            get_retrieval_params,
        )

        with pytest.raises(ConfigurationError, match="Invalid memory depth"):
            get_retrieval_params("ultra_deep")


class TestExperienceLookupConfig:
    """synapse_lookup: true on LLM node config."""

    def test_build_synapse_lookup_config(self):
        from contextunity.router.cortex.compiler.memory_injection import (
            build_synapse_lookup_config,
        )

        config = {
            "synapse_lookup": True,
            "synapse_min_q": 0.8,
            "synapse_limit": 5,
        }
        result = build_synapse_lookup_config(config)
        assert result["enabled"] is True
        assert result["min_q"] == 0.8
        assert result["limit"] == 5

    def test_synapse_lookup_defaults(self):
        from contextunity.router.cortex.compiler.memory_injection import (
            build_synapse_lookup_config,
        )

        config = {"synapse_lookup": True}
        result = build_synapse_lookup_config(config)
        assert result["min_q"] == 0.7
        assert result["limit"] == 3

    def test_synapse_lookup_false(self):
        from contextunity.router.cortex.compiler.memory_injection import (
            build_synapse_lookup_config,
        )

        result = build_synapse_lookup_config({"synapse_lookup": False})
        assert result["enabled"] is False

    def test_synapse_min_q_out_of_bounds_raises(self):
        """min_q > 1.0 → Pydantic validation error."""
        from pydantic import ValidationError

        from contextunity.router.cortex.compiler.memory_injection import (
            build_synapse_lookup_config,
        )

        with pytest.raises(ValidationError):
            build_synapse_lookup_config({"synapse_lookup": True, "synapse_min_q": 1.5})

    def test_synapse_limit_out_of_bounds_raises(self):
        """limit > 100 → Pydantic validation error."""
        from pydantic import ValidationError

        from contextunity.router.cortex.compiler.memory_injection import (
            build_synapse_lookup_config,
        )

        with pytest.raises(ValidationError):
            build_synapse_lookup_config({"synapse_lookup": True, "synapse_limit": 999999})

    def test_synapse_limit_zero_raises(self):
        """limit = 0 → Pydantic validation error (must be >= 1)."""
        from pydantic import ValidationError

        from contextunity.router.cortex.compiler.memory_injection import (
            build_synapse_lookup_config,
        )

        with pytest.raises(ValidationError):
            build_synapse_lookup_config({"synapse_lookup": True, "synapse_limit": 0})


class TestFormatMemoryContextForPrompt:
    """format_memory_context_for_prompt() builds the bounded, labeled
    summary consumed by the LLM node — separate sections per source,
    capped item counts, None when nothing was injected."""

    def _state(self, **kwargs):
        state = {"messages": []}
        state.update(kwargs)
        return state

    def test_no_sources_returns_none(self):
        from contextunity.router.cortex.compiler.memory_injection import (
            format_memory_context_for_prompt,
        )

        assert format_memory_context_for_prompt(self._state()) is None

    def test_facts_are_formatted(self):
        from contextunity.router.cortex.compiler.memory_injection import (
            format_memory_context_for_prompt,
        )

        state = self._state(memory={"facts": {"favorite_color": "blue"}, "episodes": []})
        result = format_memory_context_for_prompt(state)
        assert result is not None
        assert "Known facts" in result
        assert "favorite_color: blue" in result

    def test_episodes_are_formatted(self):
        from contextunity.router.cortex.compiler.memory_injection import (
            format_memory_context_for_prompt,
        )

        state = self._state(memory={"facts": {}, "episodes": [{"content": "asked about billing"}]})
        result = format_memory_context_for_prompt(state)
        assert result is not None
        assert "Recent conversation episodes" in result
        assert "asked about billing" in result

    def test_facts_capped_at_ten(self):
        from contextunity.router.cortex.compiler.memory_injection import (
            format_memory_context_for_prompt,
        )

        facts = {f"key{i}": f"value{i}" for i in range(20)}
        state = self._state(memory={"facts": facts, "episodes": []})
        result = format_memory_context_for_prompt(state)
        assert result is not None
        assert result.count("- key") == 10

    def test_memory_synapses_are_formatted(self):
        from contextunity.router.cortex.compiler.memory_injection import (
            format_memory_context_for_prompt,
        )

        state = self._state(
            memory_synapses={
                "synapses": [{"context_summary": "resolved a refund case", "q_composite": 0.82}]
            }
        )
        result = format_memory_context_for_prompt(state)
        assert result is not None
        assert "BrainSynapse" in result
        assert "resolved a refund case" in result
        assert "0.82" in result

    def test_per_node_synapse_lookup_synapses_are_formatted(self):
        """The M08 per-node synapse_lookup path (state["dynamic"]["synapses"])
        is also read when state["memory_synapses"] isn't present."""
        from contextunity.router.cortex.compiler.memory_injection import (
            format_memory_context_for_prompt,
        )

        state = self._state(
            dynamic={"synapses": [{"action_type": "tool_call", "q_composite": 0.7}]}
        )
        result = format_memory_context_for_prompt(state)
        assert result is not None
        assert "tool_call" in result

    def test_memory_synapses_takes_precedence_over_dynamic_synapses(self):
        from contextunity.router.cortex.compiler.memory_injection import (
            format_memory_context_for_prompt,
        )

        state = self._state(
            memory_synapses={"synapses": [{"context_summary": "from memory_synapses"}]},
            dynamic={"synapses": [{"context_summary": "from dynamic"}]},
        )
        result = format_memory_context_for_prompt(state)
        assert result is not None
        assert "from memory_synapses" in result
        assert "from dynamic" not in result

    def test_all_three_sections_combine(self):
        from contextunity.router.cortex.compiler.memory_injection import (
            format_memory_context_for_prompt,
        )

        state = self._state(
            memory={
                "facts": {"favorite_color": "blue"},
                "episodes": [{"content": "asked about billing"}],
            },
            memory_synapses={"synapses": [{"context_summary": "resolved a refund case"}]},
        )
        result = format_memory_context_for_prompt(state)
        assert result is not None
        assert "Known facts" in result
        assert "Recent conversation episodes" in result
        assert "BrainSynapse" in result

    def test_empty_facts_dict_produces_no_facts_section(self):
        from contextunity.router.cortex.compiler.memory_injection import (
            format_memory_context_for_prompt,
        )

        state = self._state(memory={"facts": {}, "episodes": []})
        assert format_memory_context_for_prompt(state) is None


class TestSynapseLookupPipelineConfig:
    def test_graph_memory_synapse_lookup_overrides_router_default(self, monkeypatch):
        from contextunity.router.core.config import get_core_config, reset_core_config
        from contextunity.router.cortex.compiler.memory_injection import (
            resolve_synapse_lookup_enabled,
        )

        reset_core_config()
        get_core_config().memory.synapse_lookup.enabled = False
        assert (
            resolve_synapse_lookup_enabled(
                {"config": {"memory": {"synapse_lookup": {"enabled": True}}}}
            )
            is True
        )
        assert (
            resolve_synapse_lookup_enabled({"config": {"memory": {"synapse_lookup": True}}}) is True
        )
        assert (
            resolve_synapse_lookup_enabled({"config": {"memory": {"synapse_lookup": False}}})
            is False
        )
        assert resolve_synapse_lookup_enabled({}) is False
        reset_core_config()


class TestPhase3M04PublicMemoryConfig:
    """Phase 3 M04: public config.memory.inject/depth + Synapse naming."""

    def _nodes_and_edges(self):
        return (
            [{"name": "gen", "type": "llm", "config": {}}],
            [
                {"from_node": "__start__", "to_node": "gen"},
                {"from_node": "gen", "to_node": "__end__"},
            ],
        )

    def test_public_config_memory_inject_enables_injection(self):
        from contextunity.router.cortex.compiler.memory_injection import inject_memory_nodes

        nodes, edges = self._nodes_and_edges()
        graph_config = {"config": {"memory": {"inject": True, "depth": "standard"}}}
        new_nodes, _ = inject_memory_nodes(nodes, edges, graph_config)
        assert any(n["name"] == "_memory_load" for n in new_nodes)
        assert any(n["name"] == "_memory_save" for n in new_nodes)

    def test_public_config_depth_is_authoritative(self):
        from contextunity.router.cortex.compiler.memory_injection import inject_memory_nodes
        from contextunity.router.cortex.compiler.platform_tools.brain import (
            BrainMemoryReadConfig,
        )

        nodes, edges = self._nodes_and_edges()
        graph_config = {
            "config": {"memory": {"inject": True, "depth": "shallow"}},
        }
        new_nodes, _ = inject_memory_nodes(nodes, edges, graph_config)
        load_node = next(n for n in new_nodes if n["name"] == "_memory_load")
        tool_cfg = load_node["config"]["tool_config"]
        assert tool_cfg["include_episodes"] is False
        assert tool_cfg["search_depth"] == "shallow"
        BrainMemoryReadConfig(**tool_cfg)

    def test_public_deep_injects_synapse_node_when_enabled(self):
        from contextunity.router.cortex.compiler.memory_injection import inject_memory_nodes

        nodes, edges = self._nodes_and_edges()
        graph_config = {"config": {"memory": {"inject": True, "depth": "deep"}}}
        new_nodes, _ = inject_memory_nodes(nodes, edges, graph_config, synapse_lookup_enabled=True)
        synapse = next(n for n in new_nodes if n["name"] == "_memory_synapse_query")
        assert synapse["tool_binding"] == "brain_synapse_query"
        assert synapse["config"]["tool_config"]["limit"] == 10

    def test_memory_load_emits_search_depth_and_scope_path(self):
        from contextunity.router.cortex.compiler.memory_injection import inject_memory_nodes
        from contextunity.router.cortex.compiler.platform_tools.brain import (
            BrainMemoryReadConfig,
        )

        nodes, edges = self._nodes_and_edges()
        graph_config = {
            "config": {
                "memory": {
                    "inject": True,
                    "depth": "standard",
                    "scope_path": "acme.session",
                }
            }
        }
        new_nodes, _ = inject_memory_nodes(nodes, edges, graph_config)
        load_node = next(n for n in new_nodes if n["name"] == "_memory_load")
        tool_cfg = load_node["config"]["tool_config"]
        assert tool_cfg["search_depth"] == "standard"
        assert tool_cfg["scope_path"] == "acme.session"
        BrainMemoryReadConfig(**tool_cfg)

    def test_synapse_lookup_node_flag_injects_query_node(self):
        from contextunity.router.cortex.compiler.memory_injection import (
            inject_synapse_query_nodes,
        )

        nodes = [{"name": "planner", "type": "llm", "config": {"synapse_lookup": True}}]
        edges = [
            {"from_node": "__start__", "to_node": "planner"},
            {"from_node": "planner", "to_node": "__end__"},
        ]
        new_nodes, new_edges = inject_synapse_query_nodes(
            nodes, edges, {}, synapse_lookup_enabled=True
        )
        assert any(n["name"] == "_planner_synapse_query" for n in new_nodes)
        assert any(e.get("to_node") == "_planner_synapse_query" for e in new_edges)

    def test_get_retrieval_params_uses_synapse_keys(self):
        from contextunity.router.cortex.compiler.memory_injection import get_retrieval_params

        params = get_retrieval_params("deep")
        assert params["include_synapses"] is True
        assert params["synapses_limit"] == 10

    def test_invalid_public_depth_fails_closed(self):
        from contextunity.core.exceptions import ConfigurationError

        from contextunity.router.cortex.compiler.memory_injection import inject_memory_nodes

        nodes, edges = self._nodes_and_edges()
        graph_config = {"config": {"memory": {"inject": True, "depth": "ultra"}}}
        with pytest.raises(ConfigurationError, match="Invalid memory depth"):
            inject_memory_nodes(nodes, edges, graph_config)

    def test_facts_prompt_includes_provenance_tag(self):
        from contextunity.router.cortex.compiler.memory_injection import (
            format_memory_context_for_prompt,
        )

        state = {"messages": [], "memory": {"facts": {"favorite_color": "blue"}, "episodes": []}}
        result = format_memory_context_for_prompt(state)
        assert result is not None
        assert "favorite_color: blue" in result
        assert "[fact:" in result
