import pytest
from contextunity.core.tokens import ContextToken

from contextunity.router.core.context import reset_current_access_token, set_current_access_token
from contextunity.router.cortex.compiler.node_executors.llm import (
    LLMNodeRuntimePorts,
    default_llm_node_runtime_ports,
    make_llm_node,
)
from contextunity.router.cortex.compiler.types import CompilerNodeSpec, ProjectManifest
from contextunity.router.modules.models.pricing import get_default_model
from contextunity.router.modules.models.types import ModelRequest

from .node_executor_test_support import make_state, model_registry_for, model_response


def _llm_runtime_ports(
    model_key: str,
    response_text: str,
    requests: list[ModelRequest],
    creation_calls: list[str] | None = None,
) -> LLMNodeRuntimePorts:
    registry = model_registry_for(
        (model_key,),
        response=model_response(response_text, model_key=model_key),
        requests=requests,
        creation_calls=creation_calls,
    )
    return LLMNodeRuntimePorts(
        registry=registry,
        events=default_llm_node_runtime_ports().events,
    )


@pytest.mark.asyncio
async def test_llm_node_executor():
    """Test LLM Node execution and output key routing."""
    node_spec: CompilerNodeSpec = {
        "name": "analyze_intent",
        "type": "llm",
        "config": {
            "model": "gpt-4o",
            "prompt_ref": "some_prompt",
            "state_output_key": "classification",
        },
    }

    requests: list[ModelRequest] = []
    creation_calls: list[str] = []
    node_spec["model"] = "fixture/gpt-4o"
    executor = make_llm_node(
        node_spec,
        {},
        ports=_llm_runtime_ports("fixture/gpt-4o", "result_content", requests, creation_calls),
    )
    result = await executor(make_state(messages=[{"role": "user", "content": "test"}]), {})

    # The output should route to the config-specified 'state_output_key'
    assert "classification" in result
    assert result["classification"] == "result_content"
    assert creation_calls == ["gpt-4o"]
    assert len(requests) == 1


@pytest.mark.asyncio
async def test_llm_node_includes_injected_memory_facts_and_conversation_records_in_prompt():
    """state["memory"] (from the auto-injected _memory_load node) reaches
    the LLM's system prompt as a bounded, labeled summary."""
    node_spec: CompilerNodeSpec = {
        "name": "planner",
        "type": "llm",
        "model": "fixture/gpt-4o",
        "config": {"model": "gpt-4o"},
    }

    requests: list[ModelRequest] = []
    state = make_state(
        messages=[{"role": "user", "content": "hi"}],
        memory={
            "facts": {"favorite_color": "blue"},
            "conversation_records": [{"content": "asked about refunds yesterday"}],
        },
    )
    executor = make_llm_node(
        node_spec,
        {},
        ports=_llm_runtime_ports("fixture/gpt-4o", "ok", requests),
    )
    await executor(state, {})

    assert len(requests) == 1
    request = requests[0]
    assert request.system is not None
    assert "favorite_color" in request.system
    assert "asked about refunds yesterday" in request.system


@pytest.mark.asyncio
async def test_llm_node_includes_injected_synapses_in_prompt():
    """state["memory_synapses"] (from the depth-tier _memory_synapse_query
    node) reaches the LLM's system prompt, separately from facts/conversation_records."""
    node_spec: CompilerNodeSpec = {
        "name": "planner",
        "type": "llm",
        "model": "fixture/gpt-4o",
        "config": {"model": "gpt-4o"},
    }

    requests: list[ModelRequest] = []
    state = make_state(
        messages=[{"role": "user", "content": "hi"}],
        memory_synapses={
            "synapses": [{"context_summary": "resolved a similar refund case", "q_composite": 0.91}]
        },
    )
    executor = make_llm_node(
        node_spec,
        {},
        ports=_llm_runtime_ports("fixture/gpt-4o", "ok", requests),
    )
    await executor(state, {})

    assert len(requests) == 1
    request = requests[0]
    assert request.system is not None
    assert "resolved a similar refund case" in request.system
    assert "0.91" in request.system


@pytest.mark.asyncio
async def test_llm_node_without_injected_memory_has_no_memory_section():
    """No memory/memory_synapses/synapses in state → system prompt unchanged
    (no stray empty section appended)."""
    node_spec: CompilerNodeSpec = {
        "name": "planner",
        "type": "llm",
        "model": "fixture/gpt-4o",
        "config": {"model": "gpt-4o"},
    }

    requests: list[ModelRequest] = []
    executor = make_llm_node(
        node_spec,
        {},
        ports=_llm_runtime_ports("fixture/gpt-4o", "ok", requests),
    )
    await executor(make_state(messages=[{"role": "user", "content": "hi"}]), {})

    assert len(requests) == 1
    request = requests[0]
    assert request.system is not None
    assert "Known facts" not in request.system
    assert "Relevant past experience" not in request.system
    assert "Recent conversation conversation_records" not in request.system


@pytest.mark.asyncio
async def test_llm_node_prompt_ref_uses_shield_prompt_when_enabled(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    from contextunity.core.sdk.prompt_integrity import compute_prompt_version

    from contextunity.router.core.config import RouterConfig, reset_core_config, set_core_config

    model_key = get_default_model()
    node_spec: CompilerNodeSpec = {
        "name": "planner",
        "type": "llm",
        "model": model_key,
        "prompt_ref": "src/prompts.py::PLANNER_PROMPT",
        "config": {"state_output_key": "answer"},
    }
    manifest: ProjectManifest = {"config": {"planner_prompt": "Injected local prompt"}}

    shield_prompt = "Canonical Shield prompt"

    def shield_get_secret(
        path: str,
        *,
        tenant_id: str | None = None,
        shield_url: str | None = None,
    ) -> str:
        _ = path, tenant_id, shield_url
        return shield_prompt

    monkeypatch.setattr(
        "contextunity.router.service.shield_client.shield_get_secret", shield_get_secret
    )

    token = ContextToken(
        token_id="node-token",
        user_id="test-user",
        allowed_tenants=("tenant-b",),
        permissions=(
            "shield:secrets:read",
            f"shield:secrets:read:tenant-b/api_keys/{model_key}",
        ),
    )
    state = make_state(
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

    requests: list[ModelRequest] = []
    executor = make_llm_node(
        node_spec,
        manifest,
        ports=_llm_runtime_ports(model_key, "done", requests),
    )
    token_ref = set_current_access_token(token)
    set_core_config(RouterConfig(shield_url="test-shield"))
    try:
        await executor(state, {})
    finally:
        reset_core_config()
        reset_current_access_token(token_ref)

    assert len(requests) == 1
    request = requests[0]
    assert request.system is not None
    assert "Canonical Shield prompt" in request.system
    assert "Injected local prompt" not in request.system


pytestmark = pytest.mark.ordinary
