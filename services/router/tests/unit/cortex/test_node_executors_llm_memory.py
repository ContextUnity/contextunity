from unittest.mock import patch

import pytest
from contextunity.core.tokens import ContextToken

from contextunity.router.cortex.compiler.node_executors.llm import make_llm_node

from .node_executor_test_support import _make_llm_mock, _make_state


@pytest.mark.asyncio
async def test_llm_node_executor():
    """Test LLM Node execution and output key routing."""
    node_spec = {
        "name": "analyze_intent",
        "type": "llm",
        "config": {
            "model": "gpt-4o",
            "prompt_ref": "some_prompt",
            "state_output_key": "classification",
        },
    }

    from contextunity.router.modules.models.types import ModelResponse, ProviderInfo

    with patch(
        "contextunity.router.cortex.compiler.node_executors.llm._get_model_registry"
    ) as mock_get_registry:
        mock_model = _make_llm_mock()
        mock_model.generate.return_value = ModelResponse(
            text="result_content",
            raw_provider=ProviderInfo(
                provider="openai", model_name="gpt-4o", model_key="openai/gpt-4o"
            ),
        )
        mock_get_registry.return_value.create_llm.return_value = mock_model

        executor = make_llm_node(node_spec, {})
        result = await executor(_make_state(messages=[{"role": "user", "content": "test"}]), {})

        # The output should route to the config-specified 'state_output_key'
        assert "classification" in result
        assert result["classification"] == "result_content"
        mock_get_registry.return_value.create_llm.assert_called_once()
        mock_model.generate.assert_called_once()


@pytest.mark.asyncio
async def test_llm_node_includes_injected_memory_facts_and_conversation_records_in_prompt():
    """state["memory"] (from the auto-injected _memory_load node) reaches
    the LLM's system prompt as a bounded, labeled summary."""
    node_spec = {"name": "planner", "type": "llm", "config": {"model": "gpt-4o"}}

    from contextunity.router.modules.models.types import ModelResponse, ProviderInfo

    with patch(
        "contextunity.router.cortex.compiler.node_executors.llm._get_model_registry"
    ) as mock_get_registry:
        mock_model = _make_llm_mock()
        mock_model.generate.return_value = ModelResponse(
            text="ok",
            raw_provider=ProviderInfo(
                provider="openai", model_name="gpt-4o", model_key="openai/gpt-4o"
            ),
        )
        mock_get_registry.return_value.create_llm.return_value = mock_model

        state = _make_state(
            messages=[{"role": "user", "content": "hi"}],
            memory={
                "facts": {"favorite_color": "blue"},
                "conversation_records": [{"content": "asked about refunds yesterday"}],
            },
        )
        executor = make_llm_node(node_spec, {})
        await executor(state, {})

    request = mock_model.generate.call_args.args[0]
    assert "favorite_color" in request.system
    assert "asked about refunds yesterday" in request.system


@pytest.mark.asyncio
async def test_llm_node_includes_injected_synapses_in_prompt():
    """state["memory_synapses"] (from the depth-tier _memory_synapse_query
    node) reaches the LLM's system prompt, separately from facts/conversation_records."""
    node_spec = {"name": "planner", "type": "llm", "config": {"model": "gpt-4o"}}

    from contextunity.router.modules.models.types import ModelResponse, ProviderInfo

    with patch(
        "contextunity.router.cortex.compiler.node_executors.llm._get_model_registry"
    ) as mock_get_registry:
        mock_model = _make_llm_mock()
        mock_model.generate.return_value = ModelResponse(
            text="ok",
            raw_provider=ProviderInfo(
                provider="openai", model_name="gpt-4o", model_key="openai/gpt-4o"
            ),
        )
        mock_get_registry.return_value.create_llm.return_value = mock_model

        state = _make_state(
            messages=[{"role": "user", "content": "hi"}],
            memory_synapses={
                "synapses": [
                    {"context_summary": "resolved a similar refund case", "q_composite": 0.91}
                ]
            },
        )
        executor = make_llm_node(node_spec, {})
        await executor(state, {})

    request = mock_model.generate.call_args.args[0]
    assert "resolved a similar refund case" in request.system
    assert "0.91" in request.system


@pytest.mark.asyncio
async def test_llm_node_without_injected_memory_has_no_memory_section():
    """No memory/memory_synapses/synapses in state → system prompt unchanged
    (no stray empty section appended)."""
    node_spec = {"name": "planner", "type": "llm", "config": {"model": "gpt-4o"}}

    from contextunity.router.modules.models.types import ModelResponse, ProviderInfo

    with patch(
        "contextunity.router.cortex.compiler.node_executors.llm._get_model_registry"
    ) as mock_get_registry:
        mock_model = _make_llm_mock()
        mock_model.generate.return_value = ModelResponse(
            text="ok",
            raw_provider=ProviderInfo(
                provider="openai", model_name="gpt-4o", model_key="openai/gpt-4o"
            ),
        )
        mock_get_registry.return_value.create_llm.return_value = mock_model

        executor = make_llm_node(node_spec, {})
        await executor(_make_state(messages=[{"role": "user", "content": "hi"}]), {})

    request = mock_model.generate.call_args.args[0]
    assert request.system is not None
    assert "Known facts" not in request.system
    assert "Relevant past experience" not in request.system
    assert "Recent conversation conversation_records" not in request.system


@pytest.mark.asyncio
async def test_llm_node_prompt_ref_uses_shield_prompt_when_enabled(monkeypatch):
    from contextunity.core.sdk.prompt_integrity import compute_prompt_version

    from contextunity.router.modules.models.types import ModelResponse, ProviderInfo

    node_spec = {
        "name": "planner",
        "type": "llm",
        "model": "openai/gpt-5-mini",
        "prompt_ref": "src/prompts.py::PLANNER_PROMPT",
        "config": {"state_output_key": "answer"},
    }
    manifest = {"config": {"planner_prompt": "Injected local prompt"}}

    shield_prompt = "Canonical Shield prompt"

    monkeypatch.setattr(
        "contextunity.router.service.shield_client.shield_get_secret",
        lambda path, *, tenant_id=None, shield_url=None: shield_prompt,
    )

    token = ContextToken(
        token_id="node-token",
        user_id="test-user",
        allowed_tenants=("tenant-b",),
        permissions=(
            "shield:secrets:read",
            "shield:secrets:read:tenant-b/api_keys/openai/gpt-5-mini",
        ),
    )
    state = _make_state(
        __token__=token,
        metadata={
            "project_id": "sample_project",
            "project_config": {
                "project_id": "sample_project",
                "allowed_tenants": ["tenant-a", "tenant-b"],
                "services": {"shield": {"enabled": True}},
                "nodes": [
                    {"name": "planner", "prompt_version": compute_prompt_version(shield_prompt)}
                ],
                "graph": {"default": {"config": {}, "nodes": []}},
            },
        },
        messages=[{"role": "user", "content": "test"}],
    )

    with patch(
        "contextunity.router.cortex.compiler.node_executors.llm._get_model_registry"
    ) as mock_get_registry:
        mock_model = _make_llm_mock()
        mock_model.generate.return_value = ModelResponse(
            text="done",
            raw_provider=ProviderInfo(
                provider="openai",
                model_name="gpt-5-mini",
                model_key="openai/gpt-5-mini",
            ),
        )
        mock_get_registry.return_value.create_llm.return_value = mock_model

        executor = make_llm_node(node_spec, manifest)
        await executor(state, {})

    request = mock_model.generate.call_args.args[0]
    assert "Canonical Shield prompt" in request.system
    assert "Injected local prompt" not in request.system
