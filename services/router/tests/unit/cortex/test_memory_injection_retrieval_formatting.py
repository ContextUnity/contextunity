"""Public memory-retrieval configuration and prompt-formatting contracts."""

import pytest
from contextunity.core import ContextToken
from contextunity.core.exceptions import ConfigurationError
from pydantic import ValidationError

from contextunity.router.cortex.compiler.memory_injection import (
    build_synapse_lookup_config,
    format_memory_context_for_prompt,
    get_retrieval_params,
)
from contextunity.router.cortex.types import GraphState


def _state(
    *,
    memory: dict[str, object] | None = None,
    memory_synapses: dict[str, object] | None = None,
    dynamic: dict[str, object] | None = None,
) -> GraphState:
    state: GraphState = {
        "messages": [],
        "metadata": {},
        "tenant_id": "tenant",
        "session_id": "session",
        "platform": "test",
        "access_token": ContextToken(token_id="test-token"),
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
        "dynamic": dynamic or {},
    }
    if memory is not None:
        state["memory"] = memory
    if memory_synapses is not None:
        state["memory_synapses"] = memory_synapses
    return state


class TestRetrievalConfiguration:
    @pytest.mark.parametrize(
        ("depth", "expected"),
        [
            (
                "shallow",
                {"include_facts": True, "include_conversation_history": False, "facts_limit": 10},
            ),
            (
                "standard",
                {
                    "include_facts": True,
                    "include_conversation_history": True,
                    "conversation_records_limit": 5,
                },
            ),
            ("deep", {"include_synapses": True, "synapses_limit": 10}),
            (
                "research",
                {"include_synapses": True, "synapses_limit": 25, "multi_query_expansion": True},
            ),
            (
                None,
                {
                    "include_conversation_history": True,
                    "include_synapses": False,
                    "facts_limit": 20,
                },
            ),
        ],
        ids=["shallow", "standard", "deep", "research", "default-standard"],
    )
    def test_depth_profiles_have_bounded_public_parameters(
        self, depth: str | None, expected: dict[str, bool | int]
    ) -> None:
        params = get_retrieval_params(depth)
        for key, value in expected.items():
            assert params[key] == value
        assert "full_history_scan" not in params

    @pytest.mark.parametrize("depth", ["../../malicious", "ultra_deep"], ids=["invalid", "unknown"])
    def test_invalid_depths_fail_closed(self, depth: str) -> None:
        with pytest.raises(ConfigurationError, match="Invalid memory depth"):
            get_retrieval_params(depth)

    @pytest.mark.parametrize(
        ("config", "expected"),
        [
            ({"synapse_lookup": True}, {"enabled": True, "min_q": 0.7, "limit": 3}),
            (
                {"synapse_lookup": True, "synapse_min_q": 0.8, "synapse_limit": 5},
                {"enabled": True, "min_q": 0.8, "limit": 5},
            ),
            ({"synapse_lookup": False}, {"enabled": False}),
        ],
        ids=["defaults", "explicit-bounds", "disabled"],
    )
    def test_synapse_lookup_defaults_bounds_and_disablement(
        self, config: dict[str, bool | float | int], expected: dict[str, bool | float | int]
    ) -> None:
        assert build_synapse_lookup_config(config) == expected

    @pytest.mark.parametrize(
        "config",
        [
            {"synapse_lookup": True, "synapse_min_q": 1.5},
            {"synapse_lookup": True, "synapse_limit": 999999},
            {"synapse_lookup": True, "synapse_limit": 0},
        ],
        ids=["min-q-above-one", "limit-above-max", "limit-zero"],
    )
    def test_synapse_lookup_rejects_out_of_bounds_values(
        self, config: dict[str, bool | float | int]
    ) -> None:
        with pytest.raises(ValidationError):
            build_synapse_lookup_config(config)


class TestMemoryPromptFormatting:
    @pytest.mark.parametrize(
        ("memory", "memory_synapses", "dynamic", "section", "line"),
        [
            (
                {"facts": {"favorite_color": "blue"}, "conversation_records": []},
                None,
                None,
                "Known facts about the user",
                "favorite_color: blue",
            ),
            (
                {"facts": {}, "conversation_records": [{"content": "asked about billing"}]},
                None,
                None,
                "Recent conversation conversation_records",
                "asked about billing",
            ),
            (
                None,
                {"synapses": [{"context_summary": "resolved a refund case", "q_composite": 0.82}]},
                None,
                "Relevant past experience (BrainSynapse)",
                "resolved a refund case (quality 0.82)",
            ),
            (
                None,
                None,
                {"synapses": [{"action_type": "tool_call", "q_composite": 0.7}]},
                "Relevant past experience (BrainSynapse)",
                "tool_call (quality 0.70)",
            ),
        ],
        ids=["facts", "conversations", "memory-synapses", "dynamic-synapses"],
    )
    def test_formats_each_supported_prompt_source(
        self,
        memory: dict[str, object] | None,
        memory_synapses: dict[str, object] | None,
        dynamic: dict[str, object] | None,
        section: str,
        line: str,
    ) -> None:
        result = format_memory_context_for_prompt(
            _state(memory=memory, memory_synapses=memory_synapses, dynamic=dynamic)
        )
        assert result is not None
        assert section in result
        assert line in result

    @pytest.mark.parametrize(
        ("memory", "memory_synapses", "dynamic"),
        [
            (None, None, None),
            ({"facts": {}, "conversation_records": []}, None, None),
        ],
        ids=["missing", "empty"],
    )
    def test_missing_or_empty_memory_has_no_prompt_section(
        self,
        memory: dict[str, object] | None,
        memory_synapses: dict[str, object] | None,
        dynamic: dict[str, object] | None,
    ) -> None:
        assert (
            format_memory_context_for_prompt(
                _state(memory=memory, memory_synapses=memory_synapses, dynamic=dynamic)
            )
            is None
        )

    def test_prompt_sections_are_ordered_bounded_and_prefer_memory_synapses(self) -> None:
        state = _state(
            memory={
                "facts": {f"fact{index}": f"value{index}" for index in range(11)},
                "conversation_records": [{"content": f"conversation{index}"} for index in range(6)],
            },
            memory_synapses={
                "synapses": [{"context_summary": f"memory{index}"} for index in range(11)]
            },
            dynamic={"synapses": [{"context_summary": "dynamic-must-not-win"}]},
        )

        result = format_memory_context_for_prompt(state)

        assert result is not None
        facts, conversations, synapses = result.split("\n\n")
        assert facts.startswith("Known facts about the user:")
        assert conversations.startswith("Recent conversation conversation_records:")
        assert synapses.startswith("Relevant past experience (BrainSynapse):")
        assert facts.count("\n") == 10
        assert conversations.count("\n") == 5
        assert synapses.count("\n") == 10
        assert "fact10" not in facts
        assert "conversation5" not in conversations
        assert "memory10" not in synapses
        assert "dynamic-must-not-win" not in result

    def test_graph_first_prompt_projection_allowlists_safe_state_and_enforces_engram_bound(
        self,
    ) -> None:
        """F5: graph-first control/raw/cache state must never enter the prompt.

        This is supplemental ``local-projection`` evidence. The paired
        ``tests/integration_inproc/test_graph_first_retrieval_contract.py``
        contract seam proves the compiled Router C0-on read; this test makes
        the explicit prompt whitelist and its fixed Engram bound observable.

        Mutation detected: widening the prompt projection to consume a
        graph-first control/cache/raw key, or raising the 4,096-character
        Engram bound, breaks this assertion.
        """
        first_engram = "# Authorized Engram"
        engram_tail = "m" * 5_000
        poisoned_values = (
            "raw-cell-content-must-not-project",
            "raw-query-must-not-project",
            "graph-control-must-not-project",
            "evidence-ref-must-not-project",
            "cache-must-not-project",
        )
        result = format_memory_context_for_prompt(
            _state(
                memory={
                    "facts": {f"safe-fact-{index}": f"safe-value-{index}" for index in range(11)},
                    "conversation_records": [
                        {"content": f"safe-conversation-{index}"} for index in range(6)
                    ],
                    "engram_markdown": [first_engram, engram_tail, "sixth-engram-must-not-project"],
                    "_graph_first_retrieval_explanation": {
                        "query": poisoned_values[1],
                        "control": poisoned_values[2],
                    },
                    "_memory_read_cache": {"raw": poisoned_values[4]},
                    "evidence_refs": [poisoned_values[3]],
                    "raw_content": poisoned_values[0],
                    "query": poisoned_values[1],
                    "control": poisoned_values[2],
                },
                dynamic={
                    "raw_content": poisoned_values[0],
                    "query": poisoned_values[1],
                    "control": poisoned_values[2],
                    "evidence_refs": [poisoned_values[3]],
                },
            )
        )

        assert result is not None
        assert "safe-fact-0: safe-value-0" in result
        assert "safe-fact-9: safe-value-9" in result
        assert "safe-fact-10" not in result
        assert "safe-conversation-0" in result
        assert "safe-conversation-4" in result
        assert "safe-conversation-5" not in result
        expected_engram_section = (
            "Relevant verified Engram context:\n"
            f"{first_engram}\n\n{engram_tail[: 4_096 - len(first_engram)]}"
        )
        engram_section = result[result.index("Relevant verified Engram context:") :]
        assert engram_section == expected_engram_section
        assert len(engram_section) == 4_132
        assert "sixth-engram-must-not-project" not in result
        for value in poisoned_values:
            assert value not in result


pytestmark = pytest.mark.ordinary
