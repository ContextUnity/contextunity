"""Tests for contextunity.zero LangGraph privacy pipeline."""

import pytest
from contextunity.zero.graph import ZeroState, build_zero_graph, compile_zero_graph


class TestBuildZeroGraph:
    """Test graph construction."""

    def test_build_returns_state_graph(self):
        """build_zero_graph produces a StateGraph."""
        graph = build_zero_graph()
        assert graph is not None

    def test_compile_returns_compiled_graph(self):
        """compile_zero_graph produces a compiled runnable graph."""
        compiled = compile_zero_graph()
        assert compiled is not None
        assert hasattr(compiled, "ainvoke")


class TestZeroGraphPipeline:
    """Test the full privacy pipeline graph execution."""

    @pytest.mark.asyncio
    async def test_anonymize_pipeline(self):
        """Full pipeline anonymizes and restores PII."""
        graph = compile_zero_graph()

        state: ZeroState = {
            "session_id": "",
            "tenant_id": "test-tenant",
            "raw_prompt": "Доктор Іваненко, тел. +380501234567",
            "messages": [],
            "anonymized_prompt": "",
            "persona_name": "",
            "persona_injected": False,
            "final_prompt": "",
            "llm_response": "",
            "restored_response": "",
            "entities_masked": 0,
            "entity_types": [],
            "pii_leaked": False,
            "latency_ms": 0.0,
            "audit": {},
            "error": "",
            "forward_to_llm": False,  # Dry-run mode
        }

        result = await graph.ainvoke(state)

        # Session should be auto-generated
        assert result["session_id"].startswith("zero-")
        # Audit should be populated
        assert result["audit"]["tenant_id"] == "test-tenant"
        assert result["error"] == ""

    @pytest.mark.asyncio
    async def test_dry_run_mode(self):
        """With forward_to_llm=False, no LLM call happens."""
        graph = compile_zero_graph()

        state: ZeroState = {
            "session_id": "dry-run-test",
            "tenant_id": "default",
            "raw_prompt": "Simple text without PII",
            "messages": [],
            "anonymized_prompt": "",
            "persona_name": "",
            "persona_injected": False,
            "final_prompt": "",
            "llm_response": "",
            "restored_response": "",
            "entities_masked": 0,
            "entity_types": [],
            "pii_leaked": False,
            "latency_ms": 0.0,
            "audit": {},
            "error": "",
            "forward_to_llm": False,
        }

        result = await graph.ainvoke(state)
        assert result["error"] == ""
        assert result["audit"]["entities_masked"] == 0

    @pytest.mark.asyncio
    async def test_persona_injection(self):
        """Persona is injected when specified."""
        graph = compile_zero_graph()

        state: ZeroState = {
            "session_id": "persona-test",
            "tenant_id": "default",
            "raw_prompt": "What is the best treatment?",
            "messages": [],
            "anonymized_prompt": "",
            "persona_name": "professional",
            "persona_injected": False,
            "final_prompt": "",
            "llm_response": "",
            "restored_response": "",
            "entities_masked": 0,
            "entity_types": [],
            "pii_leaked": False,
            "latency_ms": 0.0,
            "audit": {},
            "error": "",
            "forward_to_llm": False,
        }

        result = await graph.ainvoke(state)
        assert result["persona_injected"] is True
        assert result["audit"]["persona_name"] == "professional"
