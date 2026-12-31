"""StreamAgent records each compiled-graph transition once, with and without runtime evidence."""

from __future__ import annotations

from uuid import UUID, uuid4

import pytest
from contextunity.core.exceptions import PlatformServiceError
from contextunity.core.sdk.responses import TraceFinalizationReceipt
from contextunity.router.cortex.types import GraphState, RunnableGraph, StateUpdate
from contextunity.router.cortex.types.graph import CortexGraph
from contextunity.router.modules.observability.astream_tracer_replay import replay_astream_event_to_tracer
from contextunity.router.modules.observability.auto_tracer import BrainAutoTracer
from contextunity.router.modules.observability.contracts import span_children
from contextunity.router.modules.observability.run_evidence import TerminalTraceSnapshot
from contextunity.router.service.execution_ports import (
    DispatcherExecutionPorts,
    default_dispatcher_execution_ports,
)
from contextunity.router.service.mixins.execution import preparation
from contextunity.router.service.mixins.execution.types import ExecutionMetadata, ProjectGraphMap, ResolvedGraph
from contextunity.router.service.payloads import ExecuteAgentPayload
from langchain_core.language_models.fake_chat_models import FakeMessagesListChatModel
from langchain_core.messages import AIMessage
from langchain_core.runnables import RunnableConfig
from langchain_core.tools import tool
from langgraph.graph import END

from tests.integration_inproc.router import harness as rh

pytestmark = [pytest.mark.integration, pytest.mark.inproc, pytest.mark.asyncio]

_GRAPH_NAME = f"project:{rh.DEFAULT_PROJECT_ID}:{rh.DEFAULT_GRAPH_KEY}"


@tool
def lookup(query: str) -> str:
    """Return a canned answer."""
    return f"found {query}"


@tool
def flaky(query: str) -> str:
    """Fail every call."""
    raise RuntimeError(f"backend refused {query}")


def _compiled_graph(*, fail_node: bool) -> RunnableGraph:
    model = FakeMessagesListChatModel(
        responses=[AIMessage(content="ok", usage_metadata={"input_tokens": 7, "output_tokens": 3, "total_tokens": 10})]
    )

    async def plan(state: GraphState, config: RunnableConfig) -> StateUpdate:
        _ = state, config
        _ = await model.ainvoke("plan")
        _ = await lookup.ainvoke({"query": "a"})
        return {"final_output": "planned"}

    async def recover(state: GraphState, config: RunnableConfig) -> StateUpdate:
        _ = state, config
        try:
            _ = await flaky.ainvoke({"query": "b"})
        except RuntimeError:
            if fail_node:
                raise
        return {"final_output": "recovered"}

    builder = CortexGraph(GraphState)
    builder.add_typed_node("plan", plan)
    builder.add_typed_node("recover", recover)
    builder.set_typed_entry_point("plan")
    builder.add_typed_edge("plan", "recover")
    builder.add_typed_edge("recover", END)
    return builder.compile_typed()


@pytest.mark.parametrize("fail_node", [False, True], ids=["completes", "node_error"])
@pytest.mark.parametrize("runtime_evidence_v1", [True, False], ids=["evidence", "baseline"])
async def test_stream_agent_records_each_transition_once(
    monkeypatch: pytest.MonkeyPatch, runtime_evidence_v1: bool, fail_node: bool
) -> None:
    graph = _compiled_graph(fail_node=fail_node)
    snapshots: list[TerminalTraceSnapshot] = []
    tracers: list[BrainAutoTracer] = []

    class _ObservedTracer(BrainAutoTracer):
        def __init__(self) -> None:
            super().__init__()
            tracers.append(self)

    monkeypatch.setattr(preparation, "BrainAutoTracer", _ObservedTracer)

    def _resolve(graph_name: str, tenant_id: str, project_graphs: ProjectGraphMap) -> ResolvedGraph:
        _ = tenant_id, project_graphs
        return ResolvedGraph(graph_name, graph)

    async def _write(
        *,
        tenant_id: str,
        params: ExecuteAgentPayload,
        metadata: ExecutionMetadata,
        effective_user_id: str | None,
        graph_name: str,
        terminal_snapshot: TerminalTraceSnapshot,
    ) -> TraceFinalizationReceipt:
        _ = tenant_id, params, metadata, effective_user_id, graph_name
        snapshots.append(terminal_snapshot)
        return {
            "trace_id": str(terminal_snapshot.identity.trace_id),
            "graph_run_id": str(terminal_snapshot.identity.run_id),
            "digest": "d" * 64,
            "outcome": "created",
        }

    ports = DispatcherExecutionPorts(
        access=default_dispatcher_execution_ports().access, resolve_graph=_resolve, terminal_writer=_write
    )
    events: list[str] = []
    final: dict[str, object] = {}
    async with rh.RouterHarness(execution_ports=ports, runtime_evidence_v1=runtime_evidence_v1) as harness:
        assert (await harness.register_manifest(rh.ManifestBundleBuilder())).get("status") == "ok"
        async with harness.client() as client:
            stream = client.stream_agent(_GRAPH_NAME, {"messages": [{"role": "user", "content": "go"}]})
            if fail_node:
                with pytest.raises(PlatformServiceError) as raised:
                    async for event_type, _payload, _metrics in stream:
                        events.append(event_type)
                assert "backend refused b" in str(raised.value)
                assert "INVALID_ARGUMENT" not in str(raised.value)
                assert "result" not in events
            else:
                async for event_type, payload, _metrics in stream:
                    events.append(event_type)
                    final = dict(payload)
                assert events[-1] == "result"
                assert final["final_output"] == "recovered"

    if runtime_evidence_v1:
        (snapshot,) = snapshots
        control = snapshot.control_evidence
        assert snapshot.terminal_status == ("failed" if fail_node else "succeeded")
        assert (control.node_attempts, control.failed_node_attempts) == (2, int(fail_node))
        assert (control.model_attempts, control.failed_model_attempts) == (1, 0)
        assert (control.tool_attempts, control.failed_tool_attempts) == (2, 1)
        assert (control.active_node_attempts, control.active_model_attempts, control.active_tool_attempts) == (0, 0, 0)
        assert (control.input_tokens, control.output_tokens) == (7, 3)
    else:
        (tracer,) = tracers
        plan_span, recover_span = tracer.get_nested_steps()
        assert (plan_span.get("node"), recover_span.get("node")) == ("plan", "recover")
        assert plan_span.get("cumulative_tokens") == 10
        assert [child.get("type") for child in span_children(plan_span)] == ["assistant", "tool_call"]
        assert [child.get("status") for child in span_children(recover_span)] == ["error"]


async def test_replay_without_native_callbacks_closes_each_run_once() -> None:
    tracer = BrainAutoTracer()
    replay_owned: set[UUID] = set()
    chain_id, tool_id = uuid4(), uuid4()
    transitions: list[tuple[str, UUID, dict[str, object]]] = [
        ("on_chain_start", chain_id, {"input": {}}),
        ("on_chain_end", chain_id, {"output": {"answer": "first"}}),
        ("on_chain_end", chain_id, {"output": {"answer": "second"}}),
        ("on_chain_error", chain_id, {"error": "late"}),
        ("on_tool_start", tool_id, {"input": "q"}),
        ("on_tool_end", tool_id, {}),
        ("on_tool_error", tool_id, {"error": "timeout"}),
        ("on_tool_end", tool_id, {"output": "late"}),
    ]

    for kind, run_id, data in transitions:
        await replay_astream_event_to_tracer(
            tracer,
            {"event": kind, "name": "step", "run_id": str(run_id), "data": data},
            replay_owned=replay_owned,
        )

    chain_span, tool_span = tracer.get_nested_steps()
    assert (chain_span.get("status"), chain_span.get("result_json")) == ("ok", '{"answer": "first"}')
    assert (tool_span.get("status"), tool_span.get("result_json")) == ("error", "timeout")
    assert replay_owned == set()
