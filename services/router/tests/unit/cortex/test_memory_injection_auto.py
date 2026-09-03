"""Tests for automatic compiler memory-node injection."""

import pytest
from contextunity.core.types import is_object_dict

from contextunity.router.cortex.compiler.memory_injection import inject_memory_nodes
from contextunity.router.cortex.compiler.types import (
    CompilerEdgeSpec,
    CompilerNodeSpec,
    ProjectManifest,
)


def _linear_llm_graph(*names: str) -> tuple[list[CompilerNodeSpec], list[CompilerEdgeSpec]]:
    nodes: list[CompilerNodeSpec] = []
    edges: list[CompilerEdgeSpec] = []
    previous = "__start__"
    for name in names:
        nodes.append({"name": name, "type": "llm", "config": {}})
        edges.append({"from_node": previous, "to_node": name})
        previous = name
    edges.append({"from_node": previous, "to_node": "__end__"})
    return nodes, edges


def _memory_config(*, inject: bool, depth: str | None = None) -> ProjectManifest:
    memory: dict[str, object] = {"inject": inject}
    if depth is not None:
        memory["depth"] = depth
    return {"config": {"memory": memory}}


def _injected_node(nodes: list[CompilerNodeSpec], name: str) -> CompilerNodeSpec:
    for node in nodes:
        if node.get("name") == name:
            return node
    raise AssertionError(f"Expected injected node {name!r}")


def _tool_config(node: CompilerNodeSpec) -> dict[str, object]:
    config = node.get("config")
    assert is_object_dict(config)
    tool_config = config.get("tool_config")
    assert is_object_dict(tool_config)
    return tool_config


class TestMemoryAutoInjection:
    """config.memory.inject auto-injects typed memory load and save nodes."""

    def test_memory_true_injects_two_nodes(self) -> None:
        nodes, edges = _linear_llm_graph("generator", "reflector")

        new_nodes, _ = inject_memory_nodes(nodes, edges, _memory_config(inject=True))

        node_names = [node.get("name") for node in new_nodes]
        assert "_memory_load" in node_names
        assert "_memory_save" in node_names
        assert len(new_nodes) == 4

    def test_memory_true_rewires_start_edge(self) -> None:
        nodes, edges = _linear_llm_graph("generator")
        _, new_edges = inject_memory_nodes(nodes, edges, _memory_config(inject=True))

        start_edges = [edge for edge in new_edges if edge.get("from_node") == "__start__"]
        assert start_edges == [{"from_node": "__start__", "to_node": "_memory_load"}]
        assert {"from_node": "_memory_load", "to_node": "generator"} in new_edges

    def test_memory_true_rewires_end_edge(self) -> None:
        nodes, edges = _linear_llm_graph("generator")
        _, new_edges = inject_memory_nodes(nodes, edges, _memory_config(inject=True))

        assert {"from_node": "generator", "to_node": "_memory_save"} in new_edges
        assert {"from_node": "_memory_save", "to_node": "__end__"} in new_edges

    def test_memory_false_no_injection(self) -> None:
        nodes, edges = _linear_llm_graph("generator")
        new_nodes, new_edges = inject_memory_nodes(nodes, edges, _memory_config(inject=False))

        assert new_nodes == nodes
        assert new_edges == edges

    def test_memory_absent_no_injection(self) -> None:
        nodes, edges = _linear_llm_graph("gen")
        graph_config: ProjectManifest = {"config": {}}
        new_nodes, new_edges = inject_memory_nodes(nodes, edges, graph_config)

        assert new_nodes == nodes
        assert new_edges == edges

    def test_injected_nodes_are_platform_type(self) -> None:
        nodes, edges = _linear_llm_graph("gen")
        new_nodes, _ = inject_memory_nodes(nodes, edges, _memory_config(inject=True))

        load_node = _injected_node(new_nodes, "_memory_load")
        save_node = _injected_node(new_nodes, "_memory_save")
        assert load_node.get("type") == "tool"
        assert load_node.get("tool_binding") == "brain_memory_read"
        assert save_node.get("type") == "tool"
        assert save_node.get("tool_binding") == "brain_memory_write"

    def test_memory_depth_propagated_to_load_node(self) -> None:
        nodes, edges = _linear_llm_graph("gen")
        new_nodes, _ = inject_memory_nodes(
            nodes,
            edges,
            _memory_config(inject=True, depth="deep"),
            synapse_lookup_enabled=True,
        )

        tool_config = _tool_config(_injected_node(new_nodes, "_memory_load"))
        assert tool_config.get("last_n") == 10
        assert tool_config.get("include_facts") is True
        assert tool_config.get("include_conversation_history") is True

    def test_shallow_depth_disables_conversation_records_on_load_node(self) -> None:
        nodes, edges = _linear_llm_graph("gen")
        new_nodes, _ = inject_memory_nodes(
            nodes,
            edges,
            _memory_config(inject=True, depth="shallow"),
            synapse_lookup_enabled=True,
        )

        tool_config = _tool_config(_injected_node(new_nodes, "_memory_load"))
        assert tool_config.get("include_conversation_history") is False
        assert tool_config.get("include_facts") is True
        assert tool_config.get("facts_limit") == 10

    def test_memory_load_config_validates_against_real_schema(self) -> None:
        from contextunity.router.cortex.compiler.platform_tools.brain import BrainMemoryReadConfig

        nodes, edges = _linear_llm_graph("gen")
        for depth in ("shallow", "standard", "deep", "research"):
            new_nodes, _ = inject_memory_nodes(
                nodes,
                edges,
                _memory_config(inject=True, depth=depth),
            )
            BrainMemoryReadConfig.model_validate(
                _tool_config(_injected_node(new_nodes, "_memory_load"))
            )


pytestmark = pytest.mark.ordinary
