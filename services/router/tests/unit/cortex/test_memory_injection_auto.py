"""Tests for Brain Phase C — compiler memory integration.

Tests: config.memory.inject auto-injection, retrieval depth tiers,
synapse_lookup on LLM nodes.
Memory chain: _memory_load → first_node ... last_node → _memory_save
PII scanning is internal to brain_memory_write (via Zero), not a graph node.
"""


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
        """config.memory.depth's conversation_records_limit propagates to _memory_load's last_n."""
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
        assert load_node["config"]["tool_config"]["include_conversation_history"] is True

    def test_shallow_depth_disables_conversation_records_on_load_node(self):
        """shallow tier's include_conversation_history: False must reach _memory_load's config
        so brain_memory_read_executor skips the conversation_records call entirely."""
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
        assert load_node["config"]["tool_config"]["include_conversation_history"] is False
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
