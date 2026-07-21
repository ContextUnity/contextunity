"""Production-caller coverage for gate-on Router runtime evidence."""

from __future__ import annotations

import asyncio
from collections.abc import AsyncIterator, Iterable, Mapping, Sequence
from dataclasses import dataclass, field
from typing import Literal, Never, override
from uuid import UUID

import grpc
import pytest
from contextunity.core import ContextToken, ProjectBound, contextunit_pb2
from contextunity.core import ContextUnit as ContextUnitModel
from contextunity.core.sdk.responses import TraceFinalizationReceipt
from grpc.aio import Metadata, ServicerContext
from langchain_core.runnables import RunnableConfig

import contextunity.router.service.mixins.execution.agent as agent_module
import contextunity.router.service.mixins.execution.node as node_module
from contextunity.router.core.config import (
    RouterConfig,
    VerdictSettings,
    get_core_config,
    set_core_config,
)
from contextunity.router.core.config.main import TaskDagChronosSettings
from contextunity.router.cortex.router_censor import CensorFaultEvidence, SynapseQEvidence
from contextunity.router.cortex.router_censor_runtime import RouterCensorEvidenceReader
from contextunity.router.cortex.secure_node import make_secure_node
from contextunity.router.cortex.types import (
    GraphNodeExecutor,
    RegisteredProjectConfig,
    RunnableGraph,
)
from contextunity.router.modules.observability.run_evidence import (
    FaultRef,
    TerminalReason,
    TerminalTraceSnapshot,
)
from contextunity.router.service.mixins.execution import runtime_evidence_finalizer
from contextunity.router.service.mixins.execution.agent import AgentExecutionMixin
from contextunity.router.service.mixins.execution.node import NodeExecutionMixin
from contextunity.router.service.mixins.execution.runtime_evidence_setup import (
    get_active_run_recorder,
)
from contextunity.router.service.mixins.execution.types import (
    ProjectConfigMap,
    ProjectGraphMap,
    ResolvedGraph,
    RouterCallbackMap,
)
from contextunity.router.service.payloads import ExecuteAgentPayload, ExecuteNodePayload

type CallerPath = Literal["execute_agent", "stream_agent", "execute_node"]
type FailureMode = Literal["cancel", "error"]
type MetadataValue = str | bytes
type GrpcMetadata = Metadata | Sequence[tuple[str, MetadataValue]]

PROJECT_ID = "project-1"
TENANT_ID = "tenant-1"
GRAPH_KEY = "graph-1"
GRAPH_ID = f"project:{PROJECT_ID}:{GRAPH_KEY}"
NODE_NAME = "node-1"
TRACE_ID = UUID("30000000-0000-4000-8000-000000000003")
CALLER_PATHS: tuple[CallerPath, ...] = (
    "execute_agent",
    "stream_agent",
    "execute_node",
)


class _ServicerContext(ServicerContext[contextunit_pb2.ContextUnit, contextunit_pb2.ContextUnit]):
    """Typed in-process context; success and cancellation never abort it."""

    @override
    async def read(self) -> contextunit_pb2.ContextUnit:
        raise RuntimeError("request streaming is not used")

    @override
    async def write(self, message: contextunit_pb2.ContextUnit) -> None:
        _ = message

    @override
    async def send_initial_metadata(self, initial_metadata: GrpcMetadata) -> None:
        _ = initial_metadata

    @override
    async def abort(
        self,
        code: grpc.StatusCode,
        details: str = "",
        trailing_metadata: GrpcMetadata = (),
    ) -> Never:
        raise RuntimeError(f"unexpected abort: {code.name}: {details}: {trailing_metadata}")

    @override
    def set_trailing_metadata(self, trailing_metadata: GrpcMetadata) -> None:
        _ = trailing_metadata

    @override
    def invocation_metadata(self) -> GrpcMetadata | None:
        return ()

    @override
    def set_code(self, code: grpc.StatusCode) -> None:
        _ = code

    @override
    def set_details(self, details: str) -> None:
        _ = details

    @override
    def set_compression(self, compression: grpc.Compression) -> None:
        _ = compression

    @override
    def disable_next_message_compression(self) -> None:
        return None

    @override
    def peer(self) -> str:
        return "in-process"

    @override
    def peer_identities(self) -> Iterable[bytes] | None:
        return None

    @override
    def peer_identity_key(self) -> str | None:
        return None

    @override
    def auth_context(self) -> Mapping[str, Iterable[bytes]]:
        return {}


class _NodeExecutor:
    def __init__(self, *, failure: FailureMode | None) -> None:
        self._failure = failure

    async def ainvoke(
        self,
        input: object,
        *,
        config: RunnableConfig | None = None,
    ) -> object:
        _ = input, config
        if self._failure == "cancel":
            raise asyncio.CancelledError("raw node cancellation detail")
        if self._failure == "error":
            raise RuntimeError("raw node failure detail")
        return {"answer": "node-ok"}


class _Graph:
    def __init__(self, *, failure: FailureMode | None) -> None:
        self._failure = failure
        self._nodes: dict[str, GraphNodeExecutor] = {
            NODE_NAME: _NodeExecutor(failure=failure),
        }

    @property
    def nodes(self) -> dict[str, GraphNodeExecutor]:
        return self._nodes

    async def ainvoke(
        self,
        input: object,
        *,
        config: RunnableConfig | None = None,
        **kwargs: object,
    ) -> object:
        _ = input, config, kwargs
        if self._failure == "cancel":
            raise asyncio.CancelledError("raw graph cancellation detail")
        if self._failure == "error":
            raise RuntimeError("raw graph failure detail")
        return {"answer": "agent-ok"}

    async def astream_events(
        self,
        input: object,
        *,
        config: RunnableConfig | None = None,
        version: str = "v2",
        **kwargs: object,
    ) -> AsyncIterator[dict[str, object]]:
        _ = input, config, version, kwargs
        if self._failure == "cancel":
            raise asyncio.CancelledError("raw stream cancellation detail")
        if self._failure == "error":
            raise RuntimeError("raw stream failure detail")
        graph_run_id = "40000000-0000-4000-8000-000000000004"
        yield {
            "event": "on_chain_start",
            "name": "LangGraph",
            "run_id": graph_run_id,
            "parent_ids": [],
            "data": {"input": {}},
        }
        yield {
            "event": "on_chain_end",
            "name": "LangGraph",
            "run_id": graph_run_id,
            "parent_ids": [],
            "data": {"output": {"answer": "stream-ok"}},
        }


class _CyclicBudgetGraph(_Graph):
    """Production-caller fixture that exercises the in-run C0 superstep bound."""

    async def ainvoke(
        self,
        input: object,
        *,
        config: RunnableConfig | None = None,
        **kwargs: object,
    ) -> object:
        _ = input, config, kwargs

        async def _cycle_node(state: object, config: RunnableConfig) -> dict[str, str]:
            _ = state, config
            return {"answer": "cycle-step"}

        secure = make_secure_node(
            "cycle-node",
            _cycle_node,
            {"pii_masking": False},
            requires_llm=False,
        )
        state = {
            "tenant_id": TENANT_ID,
            "metadata": {
                "graph_name": GRAPH_ID,
                "project_config": {
                    "project_id": PROJECT_ID,
                    "registration_hash": "a" * 64,
                    "allowed_tenants": [TENANT_ID],
                    "graph": {
                        GRAPH_KEY: {
                            "config": {},
                            "nodes": [
                                {"name": "verifier", "type": "agent"},
                                {"name": "worker", "type": "agent"},
                                {"name": NODE_NAME, "type": "agent"},
                            ],
                        }
                    },
                },
            },
        }
        await secure(state, {"metadata": {"langgraph_step": 0}})
        await secure(state, {"metadata": {"langgraph_step": 1}})
        raise AssertionError("unreachable after closed RouterChronos scheduling decision")


class _CensorGraph(_Graph):
    """One real secured node evaluated by the request-scoped RouterCensor."""

    async def ainvoke(
        self,
        input: object,
        *,
        config: RunnableConfig | None = None,
        **kwargs: object,
    ) -> object:
        _ = kwargs

        async def _node(state: object, node_config: RunnableConfig) -> dict[str, str]:
            _ = state, node_config
            return {"answer": "agent-ok"}

        secure = make_secure_node(
            "worker",
            _node,
            {"pii_masking": False},
            requires_llm=False,
        )
        if not isinstance(input, dict):
            raise TypeError("test graph requires a state dictionary")
        return await secure(input, config or {})


class _CensorRetryGraph(_Graph):
    """One retryable secured-node failure followed by success."""

    async def ainvoke(
        self,
        input: object,
        *,
        config: RunnableConfig | None = None,
        **kwargs: object,
    ) -> object:
        _ = kwargs
        attempts = 0

        async def _node(state: object, node_config: RunnableConfig) -> dict[str, str]:
            nonlocal attempts
            _ = state, node_config
            attempts += 1
            if attempts == 1:
                raise RuntimeError("retryable test failure")
            return {"answer": "agent-ok"}

        secure = make_secure_node(
            "worker",
            _node,
            {"pii_masking": False},
            requires_llm=False,
        )
        if not isinstance(input, dict):
            raise TypeError("test graph requires a state dictionary")
        return await secure(input, config or {})


class _CensorReplanGraph(_Graph):
    """Repeated secured work that terminates through a typed replan request."""

    async def ainvoke(
        self,
        input: object,
        *,
        config: RunnableConfig | None = None,
        **kwargs: object,
    ) -> object:
        _ = kwargs

        async def _node(state: object, node_config: RunnableConfig) -> dict[str, str]:
            _ = state, node_config
            return {"answer": "still-stalled"}

        secure = make_secure_node(
            "worker",
            _node,
            {"pii_masking": False},
            requires_llm=False,
        )
        if not isinstance(input, dict):
            raise TypeError("test graph requires a state dictionary")
        run_config = config or {}
        await secure(input, run_config)
        await secure(input, run_config)
        return await secure(input, run_config)


class _Server(AgentExecutionMixin, NodeExecutionMixin):
    def __init__(self) -> None:
        self._project_graphs: ProjectGraphMap = {
            PROJECT_ID: {GRAPH_KEY: GRAPH_ID, "default": GRAPH_ID},
        }
        project_config: RegisteredProjectConfig = {
            "project_id": PROJECT_ID,
            "registration_hash": "a" * 64,
            "allowed_tenants": [TENANT_ID],
            "graph": {
                GRAPH_KEY: {
                    "config": {},
                    "nodes": [
                        {"name": "verifier", "type": "agent"},
                        {"name": "worker", "type": "agent"},
                        {"name": NODE_NAME, "type": "agent"},
                    ],
                }
            },
        }
        self._project_configs: ProjectConfigMap = {PROJECT_ID: project_config}
        self._project_router_callbacks: RouterCallbackMap = {
            PROJECT_ID: {GRAPH_KEY: [NODE_NAME]},
        }


@dataclass(frozen=True, slots=True)
class _PersistenceRecord:
    snapshot: TerminalTraceSnapshot
    error: str
    stream: bool


@dataclass(slots=True)
class _BrainCapture:
    records: list[_PersistenceRecord] = field(default_factory=list)

    async def log_execution_trace(self, **kwargs: object) -> TraceFinalizationReceipt:
        snapshot = kwargs.get("terminal_snapshot")
        error = kwargs.get("error")
        stream = kwargs.get("stream", False)
        assert isinstance(snapshot, TerminalTraceSnapshot)
        assert isinstance(error, str)
        assert isinstance(stream, bool)
        self.records.append(_PersistenceRecord(snapshot, error, stream))
        return {
            "trace_id": str(snapshot.identity.trace_id),
            "graph_run_id": str(snapshot.identity.run_id),
            "digest": "c" * 64,
            "outcome": "created",
        }


def _token() -> ContextToken:
    return ContextToken(
        token_id="token-1",
        user_id="user-1",
        project_binding=ProjectBound(PROJECT_ID),
        allowed_tenants=(TENANT_ID,),
    )


def _request(path: CallerPath) -> contextunit_pb2.ContextUnit:
    if path == "execute_node":
        payload = ExecuteNodePayload(
            graph_name=GRAPH_ID,
            node_name=NODE_NAME,
            state={"request": "node"},
        ).model_dump()
    else:
        payload = ExecuteAgentPayload(
            agent_id=GRAPH_ID,
            input={"request": path},
        ).model_dump()
    return ContextUnitModel(payload=payload, trace_id=TRACE_ID).to_protobuf(contextunit_pb2)


def _install_boundaries(
    monkeypatch: pytest.MonkeyPatch,
    *,
    graph: RunnableGraph,
    capture: _BrainCapture,
) -> None:
    token = _token()

    def authorize(*args: object, **kwargs: object) -> ContextToken:
        _ = args, kwargs
        return token

    def resolve(
        graph_name: str,
        tenant_id: str,
        project_graphs: ProjectGraphMap,
    ) -> ResolvedGraph:
        _ = graph_name, tenant_id, project_graphs
        return ResolvedGraph(GRAPH_ID, graph)

    monkeypatch.setattr(agent_module, "validate_dispatcher_access", authorize)
    monkeypatch.setattr(node_module, "validate_dispatcher_access", authorize)
    monkeypatch.setattr(agent_module, "resolve_graph", resolve)
    monkeypatch.setattr(node_module, "resolve_graph", resolve)
    monkeypatch.setattr(
        runtime_evidence_finalizer,
        "log_execution_trace",
        capture.log_execution_trace,
    )


@pytest.fixture(autouse=True)
def _gate_on() -> Iterable[None]:
    previous = get_core_config()
    set_core_config(RouterConfig(runtime_evidence_v1=True))
    try:
        yield
    finally:
        set_core_config(previous)


async def _run_success(
    server: _Server,
    path: CallerPath,
) -> None:
    request = _request(path)
    context = _ServicerContext()
    if path == "execute_agent":
        response = await server.ExecuteAgent(request, context)
        assert response.payload["answer"] == "agent-ok"
        return
    if path == "execute_node":
        response = await server.ExecuteNode(request, context)
        assert response.payload["output"] == {"answer": "node-ok"}
        return
    responses = [response async for response in server.StreamAgent(request, context)]
    assert responses[-1].payload["event_type"] == "result"
    assert responses[-1].payload["answer"] == "stream-ok"


async def _run_terminal_failure(
    server: _Server,
    path: CallerPath,
) -> None:
    request = _request(path)
    context = _ServicerContext()
    if path == "execute_agent":
        _ = await server.ExecuteAgent(request, context)
        return
    if path == "execute_node":
        _ = await server.ExecuteNode(request, context)
        return
    async for _ in server.StreamAgent(request, context):
        pass


@pytest.mark.asyncio
async def test_cyclic_production_run_projects_one_budget_exhausted_terminal_trace(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    set_core_config(
        RouterConfig(
            runtime_evidence_v1=True,
            task_dag_lifecycle_v1=True,
            task_dag_chronos=TaskDagChronosSettings(
                max_wall_time_seconds=60,
                max_node_attempts=4,
                max_graph_cycles=1,
            ),
        )
    )
    capture = _BrainCapture()
    _install_boundaries(monkeypatch, graph=_CyclicBudgetGraph(failure=None), capture=capture)

    await _run_terminal_failure(_Server(), "execute_agent")

    assert len(capture.records) == 1
    snapshot = capture.records[0].snapshot
    assert snapshot.terminal_status == "failed"
    assert snapshot.terminal_reason is TerminalReason.BUDGET_EXHAUSTED
    assert snapshot.control_evidence.graph_cycles == 1
    assert snapshot.control_evidence.node_attempts == 1


@pytest.mark.asyncio
async def test_execute_agent_runs_router_censor_and_persists_control_step(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    set_core_config(
        RouterConfig(
            runtime_evidence_v1=True,
            task_dag_lifecycle_v1=True,
            verdict=VerdictSettings(mid_exec_enabled=True),
        )
    )

    async def _read_no_external(
        self, *, identity, token, current_fault_refs, node_name, node_attempt_id=None
    ):
        _ = self, identity, token, current_fault_refs, node_name, node_attempt_id
        return (), (), "verified"

    monkeypatch.setattr(RouterCensorEvidenceReader, "read", _read_no_external)
    capture = _BrainCapture()
    _install_boundaries(monkeypatch, graph=_CensorGraph(failure=None), capture=capture)
    server = _Server()
    graph_entry = server._project_configs[PROJECT_ID]["graph"][GRAPH_KEY]
    config = graph_entry["config"]
    config["verdict"] = {"verifier_ref": "node:verifier"}

    await _run_success(server, "execute_agent")

    assert len(capture.records) == 1
    snapshot = capture.records[0].snapshot
    assert snapshot.terminal_status == "succeeded"
    assert snapshot.terminal_reason is TerminalReason.VERIFIED_SUCCESS
    assert [step.kind for step in snapshot.steps] == ["node", "control"]
    assert snapshot.steps[-1].control_action == "continue"
    assert get_active_run_recorder() is None


@pytest.mark.asyncio
async def test_execute_agent_retryable_failure_retries_at_secured_node_boundary(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    set_core_config(
        RouterConfig(
            runtime_evidence_v1=True,
            task_dag_lifecycle_v1=True,
            verdict=VerdictSettings(mid_exec_enabled=True),
        )
    )
    fault_id = UUID("30000000-0000-4000-8000-000000000081")

    async def _read_sticky_retryable(
        self, *, identity, token, current_fault_refs, node_name, node_attempt_id=None
    ):
        _ = self, identity, token, current_fault_refs, node_name
        assert node_attempt_id is not None
        return (
            (
                CensorFaultEvidence(
                    fault_ref=FaultRef(fault_id, attempt_id=node_attempt_id),
                    fault_class="infra_fault",
                    retryable=True,
                    recurrence_count=1,
                    current_attempt=True,
                ),
            ),
            (),
            "verified",
        )

    monkeypatch.setattr(RouterCensorEvidenceReader, "read", _read_sticky_retryable)
    capture = _BrainCapture()
    _install_boundaries(monkeypatch, graph=_CensorRetryGraph(failure=None), capture=capture)
    server = _Server()
    server._project_configs[PROJECT_ID]["graph"][GRAPH_KEY]["config"]["verdict"] = {
        "verifier_ref": "node:verifier"
    }

    await _run_success(server, "execute_agent")

    snapshot = capture.records[0].snapshot
    assert snapshot.terminal_status == "succeeded"
    assert [step.status for step in snapshot.steps if step.kind == "node"] == [
        "failed",
        "succeeded",
    ]
    assert [step.control_action for step in snapshot.steps if step.kind == "control"] == [
        "retry",
        "continue",
    ]
    assert snapshot.control_evidence.node_attempts == 2


@pytest.mark.asyncio
async def test_execute_agent_repeated_fault_low_q_closes_as_replan_requested(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    set_core_config(
        RouterConfig(
            runtime_evidence_v1=True,
            task_dag_lifecycle_v1=True,
            verdict=VerdictSettings(mid_exec_enabled=True, stagnation_window=2),
        )
    )
    fault_id = UUID("30000000-0000-4000-8000-000000000091")
    synapse_id = UUID("30000000-0000-4000-8000-000000000092")

    async def _read_repeated(
        self, *, identity, token, current_fault_refs, node_name, node_attempt_id=None
    ):
        _ = self, identity, token, current_fault_refs, node_name, node_attempt_id
        return (
            (
                CensorFaultEvidence(
                    fault_ref=FaultRef(fault_id),
                    fault_class="agent_fault",
                    retryable=False,
                    recurrence_count=3,
                ),
            ),
            (SynapseQEvidence(synapse_id=synapse_id, q_composite=0.1),),
            "verified",
        )

    monkeypatch.setattr(RouterCensorEvidenceReader, "read", _read_repeated)
    capture = _BrainCapture()
    _install_boundaries(monkeypatch, graph=_CensorReplanGraph(failure=None), capture=capture)
    server = _Server()
    graph_entry = server._project_configs[PROJECT_ID]["graph"][GRAPH_KEY]
    graph_entry["config"]["verdict"] = {"verifier_ref": "node:verifier"}

    await _run_terminal_failure(server, "execute_agent")

    assert len(capture.records) == 1
    snapshot = capture.records[0].snapshot
    assert snapshot.terminal_status == "failed"
    assert snapshot.terminal_reason is TerminalReason.REPLAN_REQUESTED
    assert snapshot.steps[-1].control_action == "request_replan"
    replan_request = snapshot.steps[-1].replan_request
    assert replan_request is not None
    assert replan_request.run_id == snapshot.identity.run_id
    assert replan_request.stalled_task_ids == ("worker",)
    assert replan_request.fault_refs == (FaultRef(fault_id),)
    assert snapshot.control_evidence.effect_receipts == ()


@pytest.mark.asyncio
@pytest.mark.parametrize("path", CALLER_PATHS)
async def test_gate_on_success_persists_one_terminal_trace(
    path: CallerPath,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    capture = _BrainCapture()
    _install_boundaries(monkeypatch, graph=_Graph(failure=None), capture=capture)

    await _run_success(_Server(), path)

    assert len(capture.records) == 1
    record = capture.records[0]
    assert record.snapshot.terminal_status == "succeeded"
    assert record.snapshot.terminal_reason is TerminalReason.VERIFIED_SUCCESS
    assert record.snapshot.identity.graph_id == GRAPH_ID
    assert record.error == ""
    assert record.stream is (path == "stream_agent")
    assert get_active_run_recorder() is None


@pytest.mark.asyncio
@pytest.mark.parametrize("path", CALLER_PATHS)
@pytest.mark.parametrize(
    ("failure_mode", "expected_exception", "terminal_status"),
    (
        (None, None, "succeeded"),
        ("error", None, "failed"),
        ("cancel", asyncio.CancelledError, "cancelled"),
    ),
)
async def test_external_exporter_failure_does_not_invalidate_one_terminal_trace(
    path: CallerPath,
    failure_mode: FailureMode | None,
    expected_exception: type[BaseException] | None,
    terminal_status: Literal["succeeded", "failed", "cancelled"],
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    capture = _BrainCapture()
    _install_boundaries(monkeypatch, graph=_Graph(failure=failure_mode), capture=capture)

    def unavailable_exporter(*args: object, **kwargs: object) -> None:
        _ = args, kwargs
        raise RuntimeError("external exporter unavailable")

    monkeypatch.setattr(
        runtime_evidence_finalizer,
        "export_terminal_trace_optional",
        unavailable_exporter,
    )

    if failure_mode is None:
        await _run_success(_Server(), path)
    elif expected_exception is None:
        await _run_terminal_failure(_Server(), path)
    else:
        with pytest.raises(expected_exception):
            await _run_terminal_failure(_Server(), path)

    assert len(capture.records) == 1
    assert capture.records[0].snapshot.terminal_status == terminal_status


@pytest.mark.asyncio
@pytest.mark.parametrize("path", CALLER_PATHS)
@pytest.mark.parametrize(
    ("failure_mode", "expected_exception", "terminal_status", "terminal_reason", "error"),
    (
        ("cancel", asyncio.CancelledError, "cancelled", TerminalReason.CANCELLED, "cancelled"),
        ("error", None, "failed", TerminalReason.FAILED, "failed"),
    ),
)
async def test_gate_on_failure_finalizes_and_persists_once(
    path: CallerPath,
    failure_mode: FailureMode,
    expected_exception: type[BaseException] | None,
    terminal_status: Literal["cancelled", "failed"],
    terminal_reason: TerminalReason,
    error: str,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    capture = _BrainCapture()
    _install_boundaries(monkeypatch, graph=_Graph(failure=failure_mode), capture=capture)

    if expected_exception is None:
        await _run_terminal_failure(_Server(), path)
    else:
        with pytest.raises(expected_exception):
            await _run_terminal_failure(_Server(), path)

    assert len(capture.records) == 1
    record = capture.records[0]
    assert record.snapshot.terminal_status == terminal_status
    assert record.snapshot.terminal_reason is terminal_reason
    assert record.error == error
    assert "raw" not in repr(record.snapshot)
    assert record.stream is (path == "stream_agent")
    assert get_active_run_recorder() is None
