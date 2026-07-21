import warnings
from unittest.mock import AsyncMock, MagicMock, patch

import pytest
from contextunity.core.exceptions import SecurityError
from langchain_core.messages import AIMessage

from contextunity.router.cortex.compiler.node_executors.agent import make_agent_node

from .node_executor_test_support import _make_state


@pytest.mark.asyncio
async def test_agent_node_global_goal_prompt_ref_injected():
    """Agent mode injects manifest goal as system prompt before tool calls."""
    node_spec = {
        "name": "my_agent",
        "type": "agent",
        "model": "openai/gpt-5-mini",
        "tools": ["federated:medical_sql"],
        "prompt_ref": "yes",
        "config": {"state_output_key": "answer", "tool_choice": "auto"},
    }
    manifest = {
        "goal": "Solve the user's request using only approved tools.",
        "config": {"my_agent_prompt": "extra line from manifest"},
    }

    mock_tool = MagicMock()
    mock_tool.name = "medical_sql"

    mock_response = AIMessage(content="done")

    mock_bound = AsyncMock()
    mock_bound.ainvoke = AsyncMock(return_value=mock_response)

    from langchain_core.language_models.chat_models import BaseChatModel

    mock_model = MagicMock(spec=BaseChatModel)
    mock_model.bind_tools.return_value = mock_bound

    with (
        patch(
            "contextunity.router.modules.models.model_registry.create_llm",
            return_value=mock_model,
        ) as create_llm,
        patch(
            "contextunity.router.modules.tools.discover_all_tools",
            return_value=[mock_tool],
        ),
    ):
        executor = make_agent_node(node_spec, manifest)
        await executor(
            _make_state(tenant_id="spoofed_tenant", messages=[{"role": "user", "content": "hi"}]),
            {},
        )

    call_msgs = mock_bound.ainvoke.call_args[0][0]
    assert create_llm.call_args.kwargs["tenant_id"] == "test_tenant"
    assert call_msgs[0].type == "system"
    assert "Preserve the operator's declared intent" in call_msgs[0].content
    assert "Goal:" in call_msgs[1].content
    assert "Solve the user's request using only approved tools." in call_msgs[1].content
    assert "extra line from manifest" in call_msgs[1].content


@pytest.mark.asyncio
async def test_agent_node_goal_overrides_graph_goal():
    node_spec = {
        "name": "priority_agent",
        "type": "agent",
        "model": "openai/gpt-5-mini",
        "tools": ["federated:medical_sql"],
        "goal": "node-level goal",
        "config": {"state_output_key": "answer", "tool_choice": "auto"},
    }
    manifest = {"goal": "graph-level goal"}

    mock_tool = MagicMock()
    mock_tool.name = "medical_sql"
    mock_response = AIMessage(content="done")
    mock_bound = AsyncMock()
    mock_bound.ainvoke = AsyncMock(return_value=mock_response)
    from langchain_core.language_models.chat_models import BaseChatModel

    mock_model = MagicMock(spec=BaseChatModel)
    mock_model.bind_tools.return_value = mock_bound

    with (
        patch(
            "contextunity.router.modules.models.model_registry.create_llm",
            return_value=mock_model,
        ),
        patch(
            "contextunity.router.modules.tools.discover_all_tools",
            return_value=[mock_tool],
        ),
    ):
        executor = make_agent_node(node_spec, manifest)
        await executor(_make_state(messages=[{"role": "user", "content": "hi"}]), {})

    guidance_msg, sys_msg = mock_bound.ainvoke.call_args[0][0][:2]
    assert "Preserve the operator's declared intent" in guidance_msg.content
    assert "node-level goal" in sys_msg.content
    assert "graph-level goal" not in sys_msg.content


@pytest.mark.asyncio
async def test_agent_node_default_goal_when_manifest_omits_goal():
    node_spec = {
        "name": "default_goal_agent",
        "type": "agent",
        "model": "openai/gpt-5-mini",
        "tools": ["federated:medical_sql"],
        "config": {"state_output_key": "answer", "tool_choice": "auto"},
    }

    mock_tool = MagicMock()
    mock_tool.name = "medical_sql"
    mock_response = AIMessage(content="done")
    mock_bound = AsyncMock()
    mock_bound.ainvoke = AsyncMock(return_value=mock_response)
    from langchain_core.language_models.chat_models import BaseChatModel

    mock_model = MagicMock(spec=BaseChatModel)
    mock_model.bind_tools.return_value = mock_bound

    with (
        patch(
            "contextunity.router.modules.models.model_registry.create_llm",
            return_value=mock_model,
        ),
        patch(
            "contextunity.router.modules.tools.discover_all_tools",
            return_value=[mock_tool],
        ),
    ):
        executor = make_agent_node(node_spec, {})
        await executor(_make_state(messages=[{"role": "user", "content": "hi"}]), {})

    guidance_msg, sys_msg = mock_bound.ainvoke.call_args[0][0][:2]
    assert "Preserve the operator's declared intent" in guidance_msg.content
    assert sys_msg.type == "system"
    assert "Goal:" in sys_msg.content
    assert "approved tools available to this agent" in sys_msg.content


@pytest.mark.asyncio
async def test_agent_node_system_prompt_extends_goal_not_persona():
    node_spec = {
        "name": "ov_agent",
        "type": "agent",
        "model": "openai/gpt-5-mini",
        "tools": ["federated:medical_sql"],
        "prompt_ref": "yes",
        "config": {
            "state_output_key": "answer",
            "tool_choice": "auto",
            "system_prompt": "explicit override",
        },
    }
    manifest = {
        "persona": "p1",
        "goal": "global goal",
        "config": {"ov_agent_prompt": "appended ref"},
    }

    mock_tool = MagicMock()
    mock_tool.name = "medical_sql"
    mock_response = AIMessage(content="done")
    mock_bound = AsyncMock()
    mock_bound.ainvoke = AsyncMock(return_value=mock_response)
    from langchain_core.language_models.chat_models import BaseChatModel

    mock_model = MagicMock(spec=BaseChatModel)
    mock_model.bind_tools.return_value = mock_bound

    with (
        patch(
            "contextunity.router.modules.models.model_registry.create_llm",
            return_value=mock_model,
        ),
        patch(
            "contextunity.router.modules.tools.discover_all_tools",
            return_value=[mock_tool],
        ),
    ):
        executor = make_agent_node(node_spec, manifest)
        await executor(_make_state(messages=[{"role": "user", "content": "hi"}]), {})

    guidance_msg, sys_msg = mock_bound.ainvoke.call_args[0][0][:2]
    assert "Preserve the operator's declared intent" in guidance_msg.content
    assert "Goal:" in sys_msg.content
    assert "global goal" in sys_msg.content
    assert "explicit override" in sys_msg.content
    assert "appended ref" in sys_msg.content
    assert "p1" not in sys_msg.content


@pytest.mark.asyncio
async def test_agent_node_ignores_persona_in_agent_mode():
    """Agent mode uses goal; persona remains LLM-node behavior only."""
    node_spec = {
        "name": "agent_no_persona",
        "type": "agent",
        "model": "openai/gpt-5-mini",
        "tools": ["federated:medical_sql"],
        "config": {"state_output_key": "answer", "tool_choice": "auto"},
    }
    manifest = {"persona": "legacy-persona", "goal": "agent goal"}

    mock_tool = MagicMock()
    mock_tool.name = "medical_sql"
    mock_response = AIMessage(content="done")
    mock_bound = AsyncMock()
    mock_bound.ainvoke = AsyncMock(return_value=mock_response)
    from langchain_core.language_models.chat_models import BaseChatModel

    mock_model = MagicMock(spec=BaseChatModel)
    mock_model.bind_tools.return_value = mock_bound

    with (
        patch(
            "contextunity.router.modules.models.model_registry.create_llm",
            return_value=mock_model,
        ),
        patch(
            "contextunity.router.modules.tools.discover_all_tools",
            return_value=[mock_tool],
        ),
    ):
        executor = make_agent_node(node_spec, manifest)
        await executor(_make_state(messages=[{"role": "user", "content": "hi"}]), {})

    guidance_msg, sys_msg = mock_bound.ainvoke.call_args[0][0][:2]
    assert "Preserve the operator's declared intent" in guidance_msg.content
    assert "agent goal" in sys_msg.content
    assert "legacy-persona" not in sys_msg.content


@pytest.mark.asyncio
async def test_agent_node_executor_binds_allowed_tools():
    """Agent node uses explicit tools and keeps tool execution on SecureTool path."""
    node_spec = {
        "name": "agent",
        "type": "agent",
        "model": "openai/gpt-5-mini",
        "tools": ["federated:medical_sql"],
        "config": {"state_output_key": "answer", "tool_choice": "auto"},
    }

    mock_tool = MagicMock()
    mock_tool.name = "medical_sql"

    mock_response = AIMessage(content="done")

    mock_bound = AsyncMock()
    mock_bound.ainvoke.return_value = mock_response

    from langchain_core.language_models.chat_models import BaseChatModel

    mock_model = MagicMock(spec=BaseChatModel)
    mock_model.bind_tools.return_value = mock_bound

    with (
        patch(
            "contextunity.router.modules.models.model_registry.create_llm",
            return_value=mock_model,
        ),
        patch(
            "contextunity.router.modules.tools.discover_all_tools",
            return_value=[mock_tool],
        ),
    ):
        executor = make_agent_node(node_spec, {})
        result = await executor(_make_state(messages=[{"role": "user", "content": "hi"}]), {})

    assert result["answer"] == "done"
    mock_model.bind_tools.assert_called_once_with([mock_tool], tool_choice="auto")


@pytest.mark.asyncio
async def test_agent_node_rejects_admin_tool_binding_without_admin_graph_flag():
    """A graph manifest that doesn't declare admin_graph=True cannot bind
    Brain admin observability tools, even if it lists one by name."""
    from contextunity.router.modules.tools.brain_admin_tools import query_traces
    from contextunity.router.modules.tools.secure import SecureTool

    admin_tool = SecureTool.wrap(query_traces, permission="admin:read")
    node_spec = {
        "name": "agent",
        "type": "agent",
        "model": "openai/gpt-5-mini",
        "tools": ["query_traces"],
        "config": {"state_output_key": "answer"},
    }

    with patch(
        "contextunity.router.modules.tools.discover_all_tools",
        return_value=[admin_tool],
    ):
        executor = make_agent_node(node_spec, {})
        with pytest.raises(SecurityError, match="admin_graph"):
            await executor(_make_state(messages=[{"role": "user", "content": "hi"}]), {})


@pytest.mark.asyncio
async def test_agent_node_allows_admin_tool_binding_with_admin_graph_flag():
    """A manifest explicitly opting into admin_graph=True may bind admin tools."""
    from contextunity.router.modules.tools.brain_admin_tools import query_traces
    from contextunity.router.modules.tools.secure import SecureTool

    admin_tool = SecureTool.wrap(query_traces, permission="admin:read")
    node_spec = {
        "name": "agent",
        "type": "agent",
        "model": "openai/gpt-5-mini",
        "tools": ["query_traces"],
        "config": {"state_output_key": "answer", "tool_choice": "auto"},
    }

    mock_response = AIMessage(content="done")

    mock_bound = AsyncMock()
    mock_bound.ainvoke.return_value = mock_response

    from langchain_core.language_models.chat_models import BaseChatModel

    mock_model = MagicMock(spec=BaseChatModel)
    mock_model.bind_tools.return_value = mock_bound

    with (
        patch(
            "contextunity.router.modules.models.model_registry.create_llm",
            return_value=mock_model,
        ),
        patch(
            "contextunity.router.modules.tools.discover_all_tools",
            return_value=[admin_tool],
        ),
    ):
        executor = make_agent_node(node_spec, {"admin_graph": True})
        result = await executor(_make_state(messages=[{"role": "user", "content": "hi"}]), {})

    assert result["answer"] == "done"
    mock_model.bind_tools.assert_called_once_with([admin_tool], tool_choice="auto")


@pytest.mark.asyncio
async def test_agent_node_rejects_malformed_tool_arguments_before_execution():
    """The agent must not repair malformed model arguments into executable input."""
    node_spec = {
        "name": "agent",
        "type": "agent",
        "model": "openai/gpt-5-mini",
        "tools": ["federated:medical_sql"],
        "config": {"state_output_key": "answer"},
    }
    mock_tool = MagicMock()
    mock_tool.name = "medical_sql"
    malformed_response = AIMessage.model_construct(
        content="",
        tool_calls=[{"name": "medical_sql", "args": "not-an-object", "id": "call-malformed"}],
    )
    corrected_response = AIMessage(content="done")
    mock_bound = AsyncMock()
    mock_bound.ainvoke.side_effect = [malformed_response, corrected_response]

    from langchain_core.language_models.chat_models import BaseChatModel

    mock_model = MagicMock(spec=BaseChatModel)
    mock_model.bind_tools.return_value = mock_bound
    invoke_tool = AsyncMock()

    with (
        patch(
            "contextunity.router.modules.models.model_registry.create_llm",
            return_value=mock_model,
        ),
        patch(
            "contextunity.router.modules.tools.discover_all_tools",
            return_value=[mock_tool],
        ),
        patch("contextunity.router.langchain_boundaries.invoke_tool_arun", invoke_tool),
    ):
        executor = make_agent_node(node_spec, {})
        with warnings.catch_warnings():
            warnings.filterwarnings("error", message="Pydantic serializer warnings.*")
            result = await executor(_make_state(messages=[{"role": "user", "content": "hi"}]), {})

    invoke_tool.assert_not_awaited()
    assert result["answer"] == "done"
    assert any(
        "malformed tool call arguments" in str(message.content) for message in result["messages"]
    )
