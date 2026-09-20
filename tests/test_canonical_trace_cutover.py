"""Compiler, tool discovery, and LogTrace denial after the terminal-writer cutover."""

from __future__ import annotations

import asyncio
import inspect
from collections.abc import Callable, Mapping, Sequence
from pathlib import Path
from typing import NoReturn

import grpc
import pytest
from contextunity.brain.service.handlers.traces import TraceHandlersMixin
from contextunity.brain.storage.sqlite import SqliteBrainStore
from contextunity.core import ContextToken, ContextUnit, contextunit_pb2
from contextunity.core.exceptions import ConfigurationError, PlatformServiceError, SecurityError
from contextunity.core.permissions import Permissions
from contextunity.core.sdk.execution_trace import terminal_trace_digest
from contextunity.core.tokens import PlatformBound, ProjectBound
from contextunity.core.types import ContextUnitPayload
from contextunity.router.cortex.compiler.node_config import NodeConfig
from contextunity.router.cortex.compiler.node_executors.agent import make_agent_node
from contextunity.router.cortex.compiler.node_factory import add_compiled_node
from contextunity.router.cortex.compiler.types import CompilerNodeSpec, ProjectManifest
from contextunity.router.cortex.dispatcher_agent.tool_resolution import dispatcher_tools_for_state
from contextunity.router.cortex.types import GraphState, NodeFunc, NodeOutput
from contextunity.router.service.mixins.execution.trace_persistence import finalize_terminal_trace
from langchain_core.runnables import RunnableConfig

from services.brain.tests._payload_terminal_fixtures import terminal_trace_wire


class _CompilerProbeGraph:
    def __init__(self) -> None:
        self.nodes: dict[str, NodeFunc] = {}

    def add_node(self, node: str, action: NodeFunc) -> object:
        self.nodes[node] = action
        return action


class _RouterIndexConfig:
    def __init__(self, *, brain_index_tools: bool) -> None:
        self.brain_index_tools = brain_index_tools


class _CoreRouterView:
    def __init__(self) -> None:
        self.router = _RouterIndexConfig(brain_index_tools=False)


class _TraceAuthContext(grpc.ServicerContext):
    def __init__(self) -> None:
        self.code: grpc.StatusCode | None = None

    def is_active(self) -> bool:
        return True

    def time_remaining(self) -> float:
        return 30.0

    def cancel(self) -> bool:
        return False

    def add_callback(self, callback: Callable[[], None]) -> bool:
        _ = callback
        return False

    def peer(self) -> str:
        return "ipv4:127.0.0.1:1"

    def peer_identities(self) -> Sequence[bytes] | None:
        return None

    def peer_identity_key(self) -> str | None:
        return None

    def auth_context(self) -> Mapping[str, bytes]:
        return {}

    def send_initial_metadata(self, initial_metadata: Sequence[tuple[str, str | bytes]]) -> None:
        _ = initial_metadata

    def set_trailing_metadata(self, trailing_metadata: Sequence[tuple[str, str | bytes]]) -> None:
        _ = trailing_metadata

    def abort(self, code: grpc.StatusCode, details: str) -> NoReturn:
        self.code = code
        raise grpc.RpcError(details)

    def abort_with_status(self, status: grpc.Status) -> NoReturn:
        _ = status
        raise grpc.RpcError("aborted")

    def set_code(self, code: grpc.StatusCode) -> None:
        self.code = code

    def set_details(self, details: str) -> None:
        _ = details

    def invocation_metadata(self) -> tuple[tuple[str, str | bytes], ...]:
        return ()


class _TraceAuthService(TraceHandlersMixin):
    def __init__(self, storage: SqliteBrainStore) -> None:
        self.storage = storage


def _graph_state(*, allowed_tools: list[str], token: ContextToken | None = None) -> GraphState:
    access = token or ContextToken(token_id="dispatcher", allowed_tenants=("tenant-1",))
    empty_output: NodeOutput = {}
    state: GraphState = {
        "messages": [],
        "metadata": {"project_id": "project-a"},
        "tenant_id": "tenant-1",
        "session_id": "session-1",
        "platform": "test",
        "access_token": access,
        "iteration": 0,
        "max_iterations": 1,
        "allowed_tools": allowed_tools,
        "denied_tools": [],
        "trace_id": None,
        "_start_ts": 0.0,
        "final_output": {},
        "structured_output": empty_output,
        "intermediate_results": {},
        "_last_node": "",
        "_raw_output": "",
        "dynamic": {},
    }
    if token is not None:
        state["__token__"] = token
    return state


def test_generated_router_api_matches_typed_terminal_trace_signature() -> None:
    signature = inspect.signature(finalize_terminal_trace)

    assert signature.parameters["terminal_snapshot"].annotation == "TerminalTraceSnapshot"
    assert signature.return_annotation == "TraceFinalizationReceipt"
    for removed_parameter in (
        "auto_tracer",
        "result",
        "token",
        "last_user_msg",
        "execution_input",
        "error",
    ):
        assert removed_parameter not in signature.parameters


def test_trace_cutover_operational_boundaries(
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
) -> None:
    """Exercise cutover rejection, discovery, and project binding at runtime."""
    probe_graph = _CompilerProbeGraph()
    probe_spec: CompilerNodeSpec = {
        "name": "terminal_trace_probe",
        "type": "tool",
        "tool_binding": "platform:brain_log_execution_trace",
    }
    probe_manifest: ProjectManifest = {}
    with pytest.raises(PlatformServiceError):
        add_compiled_node(
            probe_graph,
            probe_spec,
            manifest=probe_manifest,
            router_defaults=NodeConfig(),
            entry_nodes=set(),
            json_required_nodes=set(),
        )
    assert probe_graph.nodes == {}

    from contextunity.router import core as router_core

    monkeypatch.setattr(router_core, "get_core_config", _CoreRouterView)
    from contextunity.router.modules.tools import discover_all_tools, discover_tools_for_project

    assert "log_execution_trace" not in {tool.name for tool in discover_all_tools()}
    assert "log_execution_trace" not in {tool.name for tool in discover_tools_for_project("project-a")}
    dispatcher_state = _graph_state(allowed_tools=["*"])
    assert "log_execution_trace" not in {tool.name for tool in dispatcher_tools_for_state(dispatcher_state)}
    dispatcher_state["allowed_tools"] = ["log_execution_trace"]
    assert "log_execution_trace" not in {tool.name for tool in dispatcher_tools_for_state(dispatcher_state)}

    agent_spec: CompilerNodeSpec = {
        "name": "terminal-trace-discovery-probe",
        "type": "agent",
        "tools": ["log_execution_trace"],
        "config": {},
    }
    agent_executor = make_agent_node(agent_spec, {})
    agent_token = ContextToken(token_id="agent-trace-probe", allowed_tenants=("tenant-1",))
    agent_state = _graph_state(allowed_tools=["log_execution_trace"], token=agent_token)

    async def run_agent_probe() -> None:
        _ = await agent_executor(agent_state, RunnableConfig())

    with pytest.raises(ConfigurationError, match="references unavailable tools"):
        asyncio.run(run_agent_probe())

    from contextunity.brain.service.handlers import traces as handler_module

    auth_service = _TraceAuthService(SqliteBrainStore(db_path=str(tmp_path / "trace-auth.sqlite3"), vector_dim=8))
    storage_calls: list[int] = [0]

    async def finalize_execution_trace(*, terminal_trace: dict[str, object]) -> dict[str, object]:
        storage_calls[0] += 1
        return {"trace_id": terminal_trace["trace_id"], "idempotent_replay": False}

    monkeypatch.setattr(auth_service.storage, "finalize_execution_trace", finalize_execution_trace)
    current_binding: list[ProjectBound | PlatformBound] = [ProjectBound("project-a")]

    def token_from_context(_ctx: object) -> ContextToken:
        return ContextToken(
            token_id="trace-project-binding",
            project_binding=current_binding[0],
            permissions=(Permissions.TRACE_WRITE,),
            allowed_tenants=("tenant-a",),
            user_id="user-a",
        )

    monkeypatch.setattr(handler_module, "extract_token_from_context", token_from_context)
    terminal_trace = terminal_trace_wire()
    terminal_trace["digest"] = terminal_trace_digest(terminal_trace)

    def invoke_terminal_trace() -> grpc.StatusCode | None:
        auth_context = _TraceAuthContext()
        try:
            _ = asyncio.run(
                auth_service.LogTrace(
                    ContextUnit(payload={"terminal_trace": terminal_trace}).to_protobuf(contextunit_pb2),
                    auth_context,
                )
            )
        except SecurityError:
            return grpc.StatusCode.PERMISSION_DENIED
        except grpc.RpcError:
            return auth_context.code
        return None

    matching_status = invoke_terminal_trace()
    assert matching_status is None
    assert storage_calls[0] == 1

    bare_context = _TraceAuthContext()
    bare_payload: ContextUnitPayload = {}
    bare_payload.update(terminal_trace)
    with pytest.raises(grpc.RpcError):
        asyncio.run(auth_service.LogTrace(ContextUnit(payload=bare_payload).to_protobuf(contextunit_pb2), bare_context))
    assert bare_context.code is grpc.StatusCode.INVALID_ARGUMENT
    assert storage_calls[0] == 1

    for schema_version in range(2, 10):
        terminal_trace["schema_version"] = f"contextunity.execution-trace/v{schema_version}"
        assert invoke_terminal_trace() is grpc.StatusCode.INVALID_ARGUMENT
        assert storage_calls[0] == 1
    terminal_trace["schema_version"] = "contextunity.execution-trace/v1"
    terminal_trace["project_id"] = "project-b"
    cross_project_status = invoke_terminal_trace()
    assert cross_project_status is grpc.StatusCode.INVALID_ARGUMENT
    assert storage_calls[0] == 1

    current_binding[0] = PlatformBound()
    terminal_trace["project_id"] = "project-a"
    platform_status = invoke_terminal_trace()
    assert platform_status is grpc.StatusCode.INVALID_ARGUMENT
    assert storage_calls[0] == 1
