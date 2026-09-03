"""Compiled dispatcher-agent runtime and routing regressions."""

from __future__ import annotations

import pytest
from contextunity.core.types import is_object_dict, is_object_list
from langchain_core.messages import AIMessage, ToolMessage

from contextunity.router.core.context import reset_current_access_token, set_current_access_token
from contextunity.router.cortex.dispatcher_agent.runtime_ports import DispatcherRuntimePorts

from .dispatcher_agent_test_support import (
    DeterministicModelPort,
    DeterministicToolPort,
    DispatcherTestModelFailure,
    dispatcher_state,
    lookup_tool,
)


class TestShouldExecuteTools:
    """Tests routing outcomes independently from graph composition."""

    def _make_state(self, last_message: AIMessage):
        return dispatcher_state(messages=[last_message])

    def test_returns_execute_when_tool_calls_present(self):
        from contextunity.router.cortex.dispatcher_agent.routing import should_execute_tools

        message = AIMessage(
            content="Using search tool", tool_calls=[{"name": "search", "args": {}, "id": "1"}]
        )
        assert should_execute_tools(self._make_state(message)) == "execute"

    def test_returns_blocked_on_security_violation(self):
        from contextunity.router.cortex.dispatcher_agent.routing import should_execute_tools

        assert (
            should_execute_tools(
                self._make_state(
                    AIMessage(content="Security Violation: Access to tool 'dangerous' is denied.")
                )
            )
            == "blocked"
        )

    def test_returns_blocked_on_tool_error(self):
        from contextunity.router.cortex.dispatcher_agent.routing import should_execute_tools

        assert (
            should_execute_tools(
                self._make_state(AIMessage(content="Error: Tool 'missing_tool' is not available."))
            )
            == "blocked"
        )

    def test_returns_end_when_no_tool_calls(self):
        from contextunity.router.cortex.dispatcher_agent.routing import should_execute_tools

        assert (
            should_execute_tools(self._make_state(AIMessage(content="Here is your answer.")))
            == "end"
        )


@pytest.mark.asyncio
async def test_compiled_dispatcher_graph_uses_sanitized_model_selection_and_default_iteration() -> (
    None
):
    from contextunity.router.cortex.dispatcher_agent.builder import compile_dispatcher_graph

    model = DeterministicModelPort(responses=[AIMessage(content="done")])
    tools = DeterministicToolPort(tools=[lookup_tool()])
    state = dispatcher_state(allowed_tools=["lookup"], system_prompt="tenant-safe prompt")
    token_ref = set_current_access_token(state["access_token"])
    try:
        result = await compile_dispatcher_graph(
            runtime_ports=DispatcherRuntimePorts(model=model, tools=tools)
        ).ainvoke(state)
    finally:
        reset_current_access_token(token_ref)

    assert is_object_dict(result)
    assert result["iteration"] == 1
    assert is_object_list(result["messages"])
    last_message = result["messages"][-1]
    assert isinstance(last_message, AIMessage)
    assert last_message.content == "done"
    selection = model.selections[0]
    assert selection.tenant_id == "token-tenant"
    assert selection.session_id == "session-1"
    assert selection.trace_id == "trace-1"
    assert selection.iteration == 0


@pytest.mark.asyncio
async def test_compiled_dispatcher_graph_routes_tool_result_with_sanitized_tool_selection() -> None:
    from contextunity.router.cortex.dispatcher_agent.builder import compile_dispatcher_graph

    state = dispatcher_state(allowed_tools=["lookup"])
    token_ref = set_current_access_token(state["access_token"])
    model = DeterministicModelPort(
        responses=[
            AIMessage(
                content="using lookup",
                tool_calls=[{"name": "lookup", "args": {"query": "record"}, "id": "call-1"}],
            ),
            AIMessage(content="done"),
        ]
    )
    tools = DeterministicToolPort(tools=[lookup_tool()])
    try:
        result = await compile_dispatcher_graph(
            runtime_ports=DispatcherRuntimePorts(model=model, tools=tools)
        ).ainvoke(state)
    finally:
        reset_current_access_token(token_ref)

    assert is_object_dict(result)
    assert result["iteration"] == 2
    assert tools.executable_requests[0].tenant_id == "token-tenant"
    assert tools.executable_requests[0].allowed_tools == ("lookup",)
    assert tools.executable_requests[0].denied_tools == ()
    assert tools.executable_requests[0].hitl_approved is False
    assert tools.executable_requests[0].iteration == 0
    assert tools.available_requests[0].tenant_id == "token-tenant"
    assert tools.invocations[0].tenant_id == "token-tenant"
    assert tools.invocations[0].tool_name == "lookup"
    assert tools.invocations[0].args == {"query": "record"}
    assert is_object_list(result["messages"])
    assert any(
        isinstance(message, ToolMessage) and message.content == "lookup:record"
        for message in result["messages"]
    )


@pytest.mark.asyncio
async def test_compiled_dispatcher_graph_propagates_typed_model_failure() -> None:
    from contextunity.router.cortex.dispatcher_agent.builder import compile_dispatcher_graph

    state = dispatcher_state(allowed_tools=["lookup"])
    token_ref = set_current_access_token(state["access_token"])
    model = DeterministicModelPort(
        responses=[], failure=DispatcherTestModelFailure("provider unavailable")
    )
    tools = DeterministicToolPort(tools=[lookup_tool()])
    try:
        with pytest.raises(DispatcherTestModelFailure, match="provider unavailable"):
            await compile_dispatcher_graph(
                runtime_ports=DispatcherRuntimePorts(model=model, tools=tools)
            ).ainvoke(state)
    finally:
        reset_current_access_token(token_ref)


@pytest.mark.asyncio
async def test_production_dispatcher_defaults_compile_and_route_local_tool() -> None:
    """Exercise the default dispatcher composition through a local tool run."""
    from ast import literal_eval
    from hashlib import sha256
    from uuid import uuid4

    from contextunity.core import ContextToken, ProjectBound
    from contextunity.core.parsing import json_dumps
    from langchain_core.messages import ToolMessage
    from langchain_core.runnables import RunnableConfig

    from contextunity.router.core import RouterConfig
    from contextunity.router.core.config.providers import OpenAIConfig
    from contextunity.router.cortex.dispatcher_agent.builder import compile_dispatcher_graph
    from contextunity.router.cortex.dispatcher_agent.nodes.tools import tools_executor_node
    from contextunity.router.cortex.dispatcher_agent.runtime_ports import (
        DispatcherModelRequest,
        DispatcherProviderModel,
        default_dispatcher_runtime_ports,
    )
    from contextunity.router.modules.models import model_registry
    from contextunity.router.modules.models.llm.openai import OpenAILLM
    from contextunity.router.modules.observability.auto_tracer import BrainAutoTracer
    from contextunity.router.modules.observability.run_evidence import TerminalReason
    from contextunity.router.modules.tools import (
        deregister_tool,
        get_tool,
        list_tools,
        register_tool,
    )
    from contextunity.router.service.mixins.execution.runtime_evidence_setup import (
        get_active_run_recorder,
        get_active_runtime_evidence_identity,
        reset_runtime_evidence,
        setup_runtime_evidence,
    )

    registered_before = {name: get_tool(name) for name in list_tools()}
    registered_names = set(registered_before)
    local_tool_name = "dispatcher_contract_lookup"
    setup = None
    token_ref = None
    try:
        _ = compile_dispatcher_graph()

        config = RouterConfig(openai=OpenAIConfig(api_key="dispatcher-contract-test"))
        model_key = config.models.default_llm
        model = model_registry.create_llm(model_key, config=config)
        assert isinstance(model, OpenAILLM)
        assert model.model_key == model_key

        ports = default_dispatcher_runtime_ports()
        selection = ports.model.select(
            DispatcherModelRequest(
                model_name=model_key,
                tenant_id="token-tenant",
                session_id="session-1",
                trace_id="trace-1",
                iteration=0,
            )
        )
        assert isinstance(selection, DispatcherProviderModel)
        assert any(tool.name == "shield_scan" for tool in ports.tools.all_tools())

        register_tool(lookup_tool(name=local_tool_name))
        state = dispatcher_state(allowed_tools=[local_tool_name])
        token = ContextToken(
            token_id="dispatcher-contract-test",
            user_id="dispatcher-contract-user",
            project_binding=ProjectBound("test-project"),
            allowed_tenants=("token-tenant",),
            permissions=(f"tool:{local_tool_name}",),
        )
        state["access_token"] = token
        state["__token__"] = token
        state["messages"] = [
            AIMessage(
                content="",
                tool_calls=[
                    {
                        "name": local_tool_name,
                        "args": {"query": "safe local contract input"},
                        "id": "call-1",
                    }
                ],
            )
        ]
        graph_id = "project:test-project:dispatcher"
        trace_id = uuid4()
        tracer = BrainAutoTracer()
        setup = setup_runtime_evidence(
            token=token,
            tenant_id="token-tenant",
            graph_id=graph_id,
            trace_id=trace_id,
            project_config={
                "project_id": "test-project",
                "registration_hash": "a" * 64,
            },
            metadata={
                "project_id": "test-project",
                "graph_name": graph_id,
                "trace_id": str(trace_id),
            },
            callbacks=[tracer],
            baseline_tracer=tracer,
        )
        assert setup.run_recorder is not None
        assert get_active_run_recorder() is setup.run_recorder
        assert get_active_runtime_evidence_identity() is not None

        token_ref = set_current_access_token(token)
        update = await tools_executor_node(state, RunnableConfig())
        messages = update.get("messages")
        assert is_object_list(messages)
        assert len(messages) == 1
        message = messages[0]
        assert isinstance(message, ToolMessage)
        assert isinstance(message.content, str)
        payload = literal_eval(message.content)
        assert is_object_dict(payload)
        assert payload == {"result": "safe local contract input"}

        recorder = setup.run_recorder
        assert recorder is not None
        snapshot = recorder.control_snapshot()
        assert snapshot.tool_attempts == 1
        assert snapshot.active_tool_attempts == 0
        assert snapshot.failed_tool_attempts == 0
        assert len(snapshot.effect_receipts) == 1
        receipt = snapshot.effect_receipts[0]
        assert receipt.adapter_id == f"secure-tool:{local_tool_name}"
        assert receipt.capability_id == f"tool:{local_tool_name}"
        assert receipt.effect_state == "committed"
        assert receipt.replay_safe is False
        assert receipt.operation_id == receipt.idempotency_key
        assert (
            receipt.effect_or_result_hash
            == sha256(
                json_dumps(payload, sort_keys=True, ensure_ascii=False).encode("utf-8")
            ).hexdigest()
        )

        recorder.close(
            terminal_status="succeeded",
            terminal_reason=TerminalReason.VERIFIED_SUCCESS,
        )
    finally:
        try:
            if token_ref is not None:
                reset_current_access_token(token_ref)
            if setup is not None:
                reset_runtime_evidence(setup)
        finally:
            for name in set(list_tools()) - registered_names:
                deregister_tool(name)
            for name, tool in registered_before.items():
                if tool is not None and get_tool(name) is not tool:
                    register_tool(tool)
            assert set(list_tools()) == registered_names
            for name, tool in registered_before.items():
                if tool is not None:
                    assert get_tool(name) is tool


class TestValidatedDispatcherStreamEvent:
    def test_partial_node_update_without_hitl_approved(self):
        """Security node partial updates omit hitl_approved; stream must still forward."""
        from contextunity.router.cortex.dispatcher_agent.types import (
            validated_dispatcher_stream_event,
        )

        event = {
            "security": {
                "messages": [],
                "security_flags": [{"event": "permission_denied", "tool": "search"}],
            }
        }
        assert validated_dispatcher_stream_event(event) == event

    def test_rejects_wrong_hitl_approved_type(self):
        from contextunity.core.exceptions import ConfigurationError

        from contextunity.router.cortex.dispatcher_agent.types import (
            validated_dispatcher_stream_event,
        )

        with pytest.raises(ConfigurationError, match="hitl_approved"):
            validated_dispatcher_stream_event(
                {"hitl_approved": "yes", "messages": [], "security_flags": []}
            )


pytestmark = pytest.mark.ordinary
