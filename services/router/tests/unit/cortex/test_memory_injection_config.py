"""Memory injection pipeline and public configuration tests."""

import pytest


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
        assert tool_cfg["include_conversation_history"] is False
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

        state = {
            "messages": [],
            "memory": {"facts": {"favorite_color": "blue"}, "conversation_records": []},
        }
        result = format_memory_context_for_prompt(state)
        assert result is not None
        assert "favorite_color: blue" in result
        assert "[fact:" in result
