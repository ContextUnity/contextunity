"""Public memory and synapse injection depth contracts."""

from __future__ import annotations

from typing import Literal

import pytest

from contextunity.router.cortex.compiler import node_config, types
from contextunity.router.cortex.compiler.memory_injection import config, graph
from contextunity.router.cortex.compiler.platform_tools import brain

type MemoryDepth = Literal["shallow", "standard", "deep", "research"]


def graph_nodes() -> list[types.CompilerNodeSpec]:
    return [{"name": "gen", "type": "llm", "config": {}}]


def graph_edges() -> list[types.CompilerEdgeSpec]:
    return [
        {"from_node": "__start__", "to_node": "gen"},
        {"from_node": "gen", "to_node": "__end__"},
    ]


def memory_manifest(memory: config.GraphMemoryConfig) -> types.ProjectManifest:
    return {"config": {"memory": memory.model_dump(exclude_none=True)}}


def named_node(nodes: list[types.CompilerNodeSpec], name: str) -> types.CompilerNodeSpec:
    return next(node for node in nodes if node.get("name") == name)


def injected_node_config(nodes: list[types.CompilerNodeSpec], name: str) -> node_config.NodeConfig:
    return node_config.NodeConfig.model_validate(named_node(nodes, name).get("config"))


class TestDepthTierSynapseInjection:
    @pytest.mark.parametrize(
        ("depth", "synapse_lookup_enabled"),
        [
            pytest.param("shallow", True, id="shallow-rollout-ignored"),
            pytest.param("standard", True, id="standard-rollout-ignored"),
            pytest.param("deep", False, id="deep-rollout-disabled"),
        ],
    )
    def test_depth_and_rollout_denial_do_not_inject_synapse_node(
        self, depth: MemoryDepth, synapse_lookup_enabled: bool
    ) -> None:
        memory = config.GraphMemoryConfig(inject=True, depth=depth)
        new_nodes, _ = graph.inject_memory_nodes(
            graph_nodes(),
            graph_edges(),
            memory_manifest(memory),
            synapse_lookup_enabled=synapse_lookup_enabled,
        )

        load_config = brain.BrainMemoryReadConfig.model_validate(
            injected_node_config(new_nodes, "_memory_load").tool_config
        )
        assert load_config.search_depth == depth
        assert "_memory_synapse_query" not in {node.get("name") for node in new_nodes}

    def test_deep_depth_injects_synapse_node_with_limit_10(self) -> None:
        new_nodes, _ = graph.inject_memory_nodes(
            graph_nodes(),
            graph_edges(),
            memory_manifest(config.GraphMemoryConfig(inject=True, depth="deep")),
            synapse_lookup_enabled=True,
        )

        synapse_node = named_node(new_nodes, "_memory_synapse_query")
        synapse_config = brain.BrainSynapseQueryConfig.model_validate(
            injected_node_config(new_nodes, "_memory_synapse_query").tool_config
        )
        assert synapse_node.get("type") == "tool"
        assert synapse_node.get("tool_binding") == "brain_synapse_query"
        assert (
            injected_node_config(new_nodes, "_memory_synapse_query").state_output_key
            == "memory_synapses"
        )
        assert synapse_config.limit == 10

    def test_research_depth_injects_synapse_node_with_limit_25(self) -> None:
        new_nodes, _ = graph.inject_memory_nodes(
            graph_nodes(),
            graph_edges(),
            memory_manifest(config.GraphMemoryConfig(inject=True, depth="research")),
            synapse_lookup_enabled=True,
        )

        synapse_config = brain.BrainSynapseQueryConfig.model_validate(
            injected_node_config(new_nodes, "_memory_synapse_query").tool_config
        )
        assert synapse_config.limit == 25

    def test_synapse_node_chained_after_memory_load(self) -> None:
        _, new_edges = graph.inject_memory_nodes(
            graph_nodes(),
            graph_edges(),
            memory_manifest(config.GraphMemoryConfig(inject=True, depth="deep")),
            synapse_lookup_enabled=True,
        )

        assert new_edges == [
            {"from_node": "__start__", "to_node": "_memory_load"},
            {"from_node": "_memory_save", "to_node": "__end__"},
            {"from_node": "_memory_load", "to_node": "_memory_synapse_query"},
            {"from_node": "_memory_synapse_query", "to_node": "gen"},
            {"from_node": "gen", "to_node": "_memory_save"},
        ]

    @pytest.mark.parametrize(
        ("memory", "expected_load_scope", "expected_synapse"),
        [
            pytest.param(
                config.GraphMemoryConfig(
                    inject=True,
                    depth="deep",
                    synapse_min_q=0.85,
                    synapse_node_role="worker",
                    synapse_action_type="tool_call",
                    synapse_scope_path="acme.support",
                ),
                None,
                brain.BrainSynapseQueryConfig(
                    limit=10,
                    min_q=0.85,
                    node_role="worker",
                    action_type="tool_call",
                    scope_path="acme.support",
                ),
                id="filter-overrides",
            ),
            pytest.param(
                config.GraphMemoryConfig(
                    inject=True, depth="deep", synapse_scope_path="acme.synapses.only"
                ),
                None,
                brain.BrainSynapseQueryConfig(limit=10, scope_path="acme.synapses.only"),
                id="synapse-scope-no-memory-leak",
            ),
            pytest.param(
                config.GraphMemoryConfig(
                    inject=True,
                    depth="deep",
                    scope_path="acme.cells",
                    synapse_scope_path="acme.synapses",
                ),
                "acme.cells",
                brain.BrainSynapseQueryConfig(limit=10, scope_path="acme.synapses"),
                id="cell-and-synapse-scope-isolation",
            ),
        ],
    )
    def test_synapse_filters_and_scopes_stay_at_their_public_boundaries(
        self,
        memory: config.GraphMemoryConfig,
        expected_load_scope: str | None,
        expected_synapse: brain.BrainSynapseQueryConfig,
    ) -> None:
        new_nodes, _ = graph.inject_memory_nodes(
            graph_nodes(),
            graph_edges(),
            memory_manifest(memory),
            synapse_lookup_enabled=True,
        )

        load_config = brain.BrainMemoryReadConfig.model_validate(
            injected_node_config(new_nodes, "_memory_load").tool_config
        )
        synapse_config = brain.BrainSynapseQueryConfig.model_validate(
            injected_node_config(new_nodes, "_memory_synapse_query").tool_config
        )
        assert load_config.scope_path == expected_load_scope
        assert synapse_config == expected_synapse

    def test_invalid_synapse_min_q_raises_validation_error(self) -> None:
        with pytest.raises(ValueError):
            config.GraphMemoryConfig.model_validate(
                {"inject": True, "depth": "deep", "synapse_min_q": 1.5}
            )


pytestmark = pytest.mark.ordinary
