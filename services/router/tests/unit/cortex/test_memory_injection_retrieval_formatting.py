"""Memory retrieval depth, experience lookup, and prompt formatting tests."""

import pytest
from contextunity.core.exceptions import ConfigurationError


class TestRetrievalDepthTiers:
    """Retrieval depth tier configuration for brain_memory_read."""

    def test_shallow_config(self):
        from contextunity.router.cortex.compiler.memory_injection import (
            get_retrieval_params,
        )

        params = get_retrieval_params("shallow")
        assert params["include_facts"] is True
        assert params["include_conversation_history"] is False
        assert params["facts_limit"] == 10

    def test_standard_config(self):
        from contextunity.router.cortex.compiler.memory_injection import (
            get_retrieval_params,
        )

        params = get_retrieval_params("standard")
        assert params["include_facts"] is True
        assert params["include_conversation_history"] is True
        assert params["conversation_records_limit"] == 5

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
        assert params["include_conversation_history"] is True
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

        state = self._state(
            memory={"facts": {"favorite_color": "blue"}, "conversation_records": []}
        )
        result = format_memory_context_for_prompt(state)
        assert result is not None
        assert "Known facts" in result
        assert "favorite_color: blue" in result

    def test_conversation_records_are_formatted(self):
        from contextunity.router.cortex.compiler.memory_injection import (
            format_memory_context_for_prompt,
        )

        state = self._state(
            memory={"facts": {}, "conversation_records": [{"content": "asked about billing"}]}
        )
        result = format_memory_context_for_prompt(state)
        assert result is not None
        assert "Recent conversation conversation_records" in result
        assert "asked about billing" in result

    def test_facts_capped_at_ten(self):
        from contextunity.router.cortex.compiler.memory_injection import (
            format_memory_context_for_prompt,
        )

        facts = {f"key{i}": f"value{i}" for i in range(20)}
        state = self._state(memory={"facts": facts, "conversation_records": []})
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
                "conversation_records": [{"content": "asked about billing"}],
            },
            memory_synapses={"synapses": [{"context_summary": "resolved a refund case"}]},
        )
        result = format_memory_context_for_prompt(state)
        assert result is not None
        assert "Known facts" in result
        assert "Recent conversation conversation_records" in result
        assert "BrainSynapse" in result

    def test_empty_facts_dict_produces_no_facts_section(self):
        from contextunity.router.cortex.compiler.memory_injection import (
            format_memory_context_for_prompt,
        )

        state = self._state(memory={"facts": {}, "conversation_records": []})
        assert format_memory_context_for_prompt(state) is None
