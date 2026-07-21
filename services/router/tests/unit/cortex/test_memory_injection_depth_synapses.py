"""Depth-tier synapse injection tests."""

import pytest


class TestDepthTierSynapseInjection:
    """deep/research depth tiers auto-inject a _memory_synapse_query node
    chained after _memory_load, on a separate state key from facts/conversation_records."""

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
