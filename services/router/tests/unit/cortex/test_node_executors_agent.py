from unittest.mock import MagicMock, patch

import pytest
from contextunity.core.exceptions import SecurityError
from contextunity.core.types import is_object_list
from langchain_core.messages import AIMessage, ToolMessage

from contextunity.router.cortex.compiler.node_executors.agent import make_agent_node
from contextunity.router.cortex.compiler.types import CompilerNodeSpec, ProjectManifest
from contextunity.router.modules.models.pricing import get_default_model
from contextunity.router.modules.tools.secure import SecureTool

from .node_executor_test_support import (
    AgentChatModel,
    AgentChatProbe,
    agent_chat_registry,
    make_state,
    message_text,
)


class RecordingSecureTool(SecureTool):
    """Public SecureTool whose action list exposes real execution."""

    actions: list[str] = []

    async def _aexecute(self, *args: object, **kwargs: object) -> str:
        _ = args, kwargs
        self.actions.append("executed")
        return "external action complete"


@pytest.mark.asyncio
async def test_agent_node_global_goal_prompt_ref_injected():
    """Agent mode injects manifest goal as system prompt before tool calls."""
    node_spec: CompilerNodeSpec = {
        "name": "my_agent",
        "type": "agent",
        "model": get_default_model(),
        "tools": ["federated:medical_sql"],
        "prompt_ref": "yes",
        "config": {"state_output_key": "answer", "tool_choice": "auto"},
    }
    manifest: ProjectManifest = {
        "goal": "Solve the user's request using only approved tools.",
        "config": {"my_agent_prompt": "extra line from manifest"},
    }

    mock_tool = MagicMock()
    mock_tool.name = "medical_sql"

    registry, probe = agent_chat_registry(AIMessage(content="done"))

    with patch(
        "contextunity.router.modules.tools.discover_all_tools",
        return_value=[mock_tool],
    ):
        executor = make_agent_node(node_spec, manifest, registry=registry)
        await executor(
            make_state(tenant_id="spoofed_tenant", messages=[{"role": "user", "content": "hi"}]),
            {},
        )

    call_msgs = probe.requests[0]
    assert call_msgs[0].type == "system"
    assert "Preserve the operator's declared intent" in message_text(call_msgs[0])
    assert "Goal:" in message_text(call_msgs[1])
    assert "Solve the user's request using only approved tools." in message_text(call_msgs[1])
    assert "extra line from manifest" in message_text(call_msgs[1])


@pytest.mark.asyncio
async def test_agent_node_goal_overrides_graph_goal():
    node_spec: CompilerNodeSpec = {
        "name": "priority_agent",
        "type": "agent",
        "model": get_default_model(),
        "tools": ["federated:medical_sql"],
        "goal": "node-level goal",
        "config": {"state_output_key": "answer", "tool_choice": "auto"},
    }
    manifest: ProjectManifest = {"goal": "graph-level goal"}

    mock_tool = MagicMock()
    mock_tool.name = "medical_sql"
    registry, probe = agent_chat_registry(AIMessage(content="done"))

    with patch(
        "contextunity.router.modules.tools.discover_all_tools",
        return_value=[mock_tool],
    ):
        executor = make_agent_node(node_spec, manifest, registry=registry)
        await executor(make_state(messages=[{"role": "user", "content": "hi"}]), {})

    guidance_msg, sys_msg = probe.requests[0][:2]
    assert "Preserve the operator's declared intent" in message_text(guidance_msg)
    assert "node-level goal" in message_text(sys_msg)
    assert "graph-level goal" not in message_text(sys_msg)


@pytest.mark.asyncio
async def test_agent_node_default_goal_when_manifest_omits_goal():
    node_spec: CompilerNodeSpec = {
        "name": "default_goal_agent",
        "type": "agent",
        "model": get_default_model(),
        "tools": ["federated:medical_sql"],
        "config": {"state_output_key": "answer", "tool_choice": "auto"},
    }

    mock_tool = MagicMock()
    mock_tool.name = "medical_sql"
    registry, probe = agent_chat_registry(AIMessage(content="done"))

    with patch(
        "contextunity.router.modules.tools.discover_all_tools",
        return_value=[mock_tool],
    ):
        executor = make_agent_node(node_spec, {}, registry=registry)
        await executor(make_state(messages=[{"role": "user", "content": "hi"}]), {})

    guidance_msg, sys_msg = probe.requests[0][:2]
    assert "Preserve the operator's declared intent" in message_text(guidance_msg)
    assert sys_msg.type == "system"
    assert "Goal:" in message_text(sys_msg)
    assert "approved tools available to this agent" in message_text(sys_msg)


@pytest.mark.asyncio
async def test_agent_node_system_prompt_extends_goal_not_persona():
    node_spec: CompilerNodeSpec = {
        "name": "ov_agent",
        "type": "agent",
        "model": get_default_model(),
        "tools": ["federated:medical_sql"],
        "prompt_ref": "yes",
        "config": {
            "state_output_key": "answer",
            "tool_choice": "auto",
            "system_prompt": "explicit override",
        },
    }
    manifest: ProjectManifest = {
        "persona": "p1",
        "goal": "global goal",
        "config": {"ov_agent_prompt": "appended ref"},
    }

    mock_tool = MagicMock()
    mock_tool.name = "medical_sql"
    registry, probe = agent_chat_registry(AIMessage(content="done"))

    with patch(
        "contextunity.router.modules.tools.discover_all_tools",
        return_value=[mock_tool],
    ):
        executor = make_agent_node(node_spec, manifest, registry=registry)
        await executor(make_state(messages=[{"role": "user", "content": "hi"}]), {})

    guidance_msg, sys_msg = probe.requests[0][:2]
    assert "Preserve the operator's declared intent" in message_text(guidance_msg)
    assert "Goal:" in message_text(sys_msg)
    assert "global goal" in message_text(sys_msg)
    assert "explicit override" in message_text(sys_msg)
    assert "appended ref" in message_text(sys_msg)
    assert "p1" not in message_text(sys_msg)


@pytest.mark.asyncio
async def test_agent_node_executor_binds_allowed_tools():
    """Agent node uses explicit tools and keeps tool execution on SecureTool path."""
    node_spec: CompilerNodeSpec = {
        "name": "agent",
        "type": "agent",
        "model": get_default_model(),
        "tools": ["federated:medical_sql"],
        "config": {"state_output_key": "answer", "tool_choice": "auto"},
    }

    mock_tool = MagicMock()
    mock_tool.name = "medical_sql"

    registry, probe = agent_chat_registry(AIMessage(content="done"))

    with patch(
        "contextunity.router.modules.tools.discover_all_tools",
        return_value=[mock_tool],
    ):
        executor = make_agent_node(node_spec, {}, registry=registry)
        result = await executor(make_state(messages=[{"role": "user", "content": "hi"}]), {})

    assert result["answer"] == "done"
    assert probe.bound_tool_names == ["medical_sql"]


@pytest.mark.asyncio
async def test_agent_node_uses_global_anthropic_chat_factory_without_injection(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """The production singleton resolves a supported chat provider for agent execution."""
    node_spec: CompilerNodeSpec = {
        "name": "agent",
        "type": "agent",
        "model": "anthropic/claude-test",
        "tools": ["federated:medical_sql"],
        "config": {"state_output_key": "answer", "tool_choice": "auto"},
    }
    mock_tool = MagicMock()
    mock_tool.name = "medical_sql"
    probe = AgentChatProbe(responses=[AIMessage(content="global done")])

    def build_chat_model(**kwargs: object) -> AgentChatModel:
        _ = kwargs
        return AgentChatModel(probe=probe)

    def load_chat_factory() -> object:
        return build_chat_model

    monkeypatch.setattr(
        "contextunity.router.modules.models.llm.langchain_anthropic_boundary.load_chat_anthropic_factory",
        load_chat_factory,
    )
    with patch(
        "contextunity.router.modules.tools.discover_all_tools",
        return_value=[mock_tool],
    ):
        executor = make_agent_node(node_spec, {})
        result = await executor(make_state(messages=[{"role": "user", "content": "hi"}]), {})

    assert result["answer"] == "global done"
    assert probe.bound_tool_names == ["medical_sql"]


@pytest.mark.asyncio
async def test_agent_node_rejects_admin_tool_binding_without_admin_graph_flag():
    """A graph manifest that doesn't declare admin_graph=True cannot bind
    Brain admin observability tools, even if it lists one by name."""
    from contextunity.router.modules.tools.brain_admin_tools import query_traces
    from contextunity.router.modules.tools.secure import SecureTool

    admin_tool = SecureTool.wrap(query_traces, permission="admin:read")
    node_spec: CompilerNodeSpec = {
        "name": "agent",
        "type": "agent",
        "model": get_default_model(),
        "tools": ["query_traces"],
        "config": {"state_output_key": "answer"},
    }

    with patch(
        "contextunity.router.modules.tools.discover_all_tools",
        return_value=[admin_tool],
    ):
        executor = make_agent_node(node_spec, {})
        with pytest.raises(SecurityError, match="admin_graph"):
            await executor(make_state(messages=[{"role": "user", "content": "hi"}]), {})


@pytest.mark.asyncio
async def test_agent_node_allows_admin_tool_binding_with_admin_graph_flag():
    """A manifest explicitly opting into admin_graph=True may bind admin tools."""
    from contextunity.router.modules.tools.brain_admin_tools import query_traces
    from contextunity.router.modules.tools.secure import SecureTool

    admin_tool = SecureTool.wrap(query_traces, permission="admin:read")
    node_spec: CompilerNodeSpec = {
        "name": "agent",
        "type": "agent",
        "model": get_default_model(),
        "tools": ["query_traces"],
        "config": {"state_output_key": "answer", "tool_choice": "auto"},
    }

    registry, _probe = agent_chat_registry(AIMessage(content="done"))

    with patch(
        "contextunity.router.modules.tools.discover_all_tools",
        return_value=[admin_tool],
    ):
        executor = make_agent_node(node_spec, {"admin_graph": True}, registry=registry)
        result = await executor(make_state(messages=[{"role": "user", "content": "hi"}]), {})

    assert result["answer"] == "done"


@pytest.mark.asyncio
async def test_agent_node_rejects_malformed_tool_arguments_before_execution():
    """The agent must not repair malformed model arguments into executable input."""
    node_spec: CompilerNodeSpec = {
        "name": "agent",
        "type": "agent",
        "model": get_default_model(),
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
    secure_tool = RecordingSecureTool(
        name="medical_sql",
        description="Records an external action when the tool executes.",
        required_permission="tool:medical_sql",
        effect_policy="read_only",
    )

    registry, _probe = agent_chat_registry(malformed_response, corrected_response)

    with patch(
        "contextunity.router.modules.tools.discover_all_tools",
        return_value=[secure_tool],
    ):
        executor = make_agent_node(node_spec, {}, registry=registry)
        result = await executor(make_state(messages=[{"role": "user", "content": "hi"}]), {})

    assert result["answer"] == "done"
    assert secure_tool.actions == []
    messages = result["messages"]
    assert is_object_list(messages)
    tool_errors: list[ToolMessage] = []
    for message in messages:
        if isinstance(message, ToolMessage):
            tool_errors.append(message)
    assert len(tool_errors) == 1


pytestmark = pytest.mark.ordinary
