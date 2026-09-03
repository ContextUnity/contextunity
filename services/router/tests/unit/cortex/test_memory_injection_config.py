"""Public memory-injection configuration seams."""

from dataclasses import dataclass

import pytest
from contextunity.core.exceptions import ConfigurationError
from contextunity.core.sdk.types import BrainReadDepth
from contextunity.core.tokens import ContextToken
from contextunity.core.types import is_object_dict

from contextunity.router.core.config import get_core_config, reset_core_config
from contextunity.router.cortex.compiler.memory_injection import (
    get_retrieval_params,
    inject_memory_nodes,
    inject_synapse_query_nodes,
    resolve_synapse_lookup_enabled,
)
from contextunity.router.cortex.compiler.platform_tools.brain import BrainMemoryReadConfig
from contextunity.router.cortex.compiler.types import (
    CompilerEdgeSpec,
    CompilerNodeSpec,
    ProjectManifest,
)
from contextunity.router.cortex.types import GraphState


@dataclass(frozen=True)
class MemoryInjectionCase:
    """One public config-to-injected-topology contract."""

    inject: bool
    depth: BrainReadDepth
    scope_path: str | None
    synapse_lookup_enabled: bool
    expected_nodes: frozenset[str]
    include_conversation_history: bool | None


MEMORY_INJECTION_CASES = (
    pytest.param(
        MemoryInjectionCase(False, "standard", None, False, frozenset(), None),
        id="inject-disabled",
    ),
    pytest.param(
        MemoryInjectionCase(
            True,
            "standard",
            None,
            False,
            frozenset({"_memory_load", "_memory_save"}),
            True,
        ),
        id="inject-standard",
    ),
    pytest.param(
        MemoryInjectionCase(
            True,
            "shallow",
            None,
            False,
            frozenset({"_memory_load", "_memory_save"}),
            False,
        ),
        id="authoritative-shallow-depth",
    ),
    pytest.param(
        MemoryInjectionCase(
            True,
            "deep",
            None,
            True,
            frozenset({"_memory_load", "_memory_save", "_memory_synapse_query"}),
            True,
        ),
        id="deep-synapse-node",
    ),
    pytest.param(
        MemoryInjectionCase(
            True,
            "standard",
            "acme.session",
            False,
            frozenset({"_memory_load", "_memory_save"}),
            True,
        ),
        id="emitted-depth-and-scope",
    ),
)


def _nodes_and_edges() -> tuple[list[CompilerNodeSpec], list[CompilerEdgeSpec]]:
    return (
        [{"name": "gen", "type": "llm", "config": {}}],
        [
            {"from_node": "__start__", "to_node": "gen"},
            {"from_node": "gen", "to_node": "__end__"},
        ],
    )


def _public_memory_config(case: MemoryInjectionCase) -> ProjectManifest:
    memory: dict[str, object] = {"inject": case.inject, "depth": case.depth}
    if case.scope_path is not None:
        memory["scope_path"] = case.scope_path
    return {"config": {"memory": memory}}


def _tool_config(nodes: list[CompilerNodeSpec], name: str) -> dict[str, object]:
    node = next(node for node in nodes if node.get("name") == name)
    config = node.get("config")
    assert is_object_dict(config)
    tool_config = config.get("tool_config")
    assert is_object_dict(tool_config)
    return tool_config


def _memory_prompt_state() -> GraphState:
    return {
        "messages": [],
        "metadata": {},
        "tenant_id": "tenant-1",
        "session_id": "session-1",
        "platform": "test",
        "access_token": ContextToken(
            token_id="memory-injection-config",
            user_id="test-user",
            allowed_tenants=("tenant-1",),
            permissions=("tool:*",),
        ),
        "iteration": 0,
        "max_iterations": 1,
        "allowed_tools": [],
        "denied_tools": [],
        "trace_id": None,
        "_start_ts": 0.0,
        "final_output": {},
        "structured_output": "",
        "intermediate_results": {},
        "_last_node": "",
        "_raw_output": "",
        "dynamic": {},
        "memory": {"facts": {"favorite_color": "blue"}, "conversation_records": []},
    }


class TestSynapseLookupPipelineConfig:
    def test_graph_memory_synapse_lookup_overrides_router_default(self) -> None:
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
    @pytest.mark.parametrize("case", MEMORY_INJECTION_CASES)
    def test_public_memory_config_injects_typed_topology(self, case: MemoryInjectionCase) -> None:
        nodes, edges = _nodes_and_edges()

        new_nodes, _ = inject_memory_nodes(
            nodes,
            edges,
            _public_memory_config(case),
            synapse_lookup_enabled=case.synapse_lookup_enabled,
        )

        injected_names = {
            name
            for node in new_nodes
            if (name := node.get("name"))
            in {"_memory_load", "_memory_save", "_memory_synapse_query"}
        }
        assert injected_names == case.expected_nodes
        if not case.inject:
            return

        tool_config = _tool_config(new_nodes, "_memory_load")
        assert tool_config["search_depth"] == case.depth
        assert tool_config.get("scope_path") == case.scope_path
        assert tool_config["include_conversation_history"] is case.include_conversation_history
        BrainMemoryReadConfig.model_validate(tool_config)
        if case.depth == "deep":
            synapse = next(
                node for node in new_nodes if node.get("name") == "_memory_synapse_query"
            )
            assert synapse.get("tool_binding") == "brain_synapse_query"
            assert _tool_config(new_nodes, "_memory_synapse_query")["limit"] == 10

    def test_synapse_lookup_node_flag_injects_query_node(self) -> None:
        nodes: list[CompilerNodeSpec] = [
            {"name": "planner", "type": "llm", "config": {"synapse_lookup": True}}
        ]
        edges: list[CompilerEdgeSpec] = [
            {"from_node": "__start__", "to_node": "planner"},
            {"from_node": "planner", "to_node": "__end__"},
        ]

        new_nodes, new_edges = inject_synapse_query_nodes(
            nodes, edges, {}, synapse_lookup_enabled=True
        )

        assert any(node.get("name") == "_planner_synapse_query" for node in new_nodes)
        assert any(edge.get("to_node") == "_planner_synapse_query" for edge in new_edges)

    def test_get_retrieval_params_uses_synapse_keys(self) -> None:
        params = get_retrieval_params("deep")
        assert params["include_synapses"] is True
        assert params["synapses_limit"] == 10

    def test_invalid_public_depth_fails_closed(self) -> None:
        nodes, edges = _nodes_and_edges()
        with pytest.raises(ConfigurationError, match="Invalid memory depth"):
            inject_memory_nodes(
                nodes, edges, {"config": {"memory": {"inject": True, "depth": "ultra"}}}
            )

    def test_facts_prompt_includes_provenance_tag(self) -> None:
        from contextunity.router.cortex.compiler.memory_injection import (
            format_memory_context_for_prompt as format_context,
        )

        result = format_context(_memory_prompt_state())
        assert result is not None
        assert "favorite_color: blue" in result
        assert "[fact:" in result


pytestmark = pytest.mark.ordinary
