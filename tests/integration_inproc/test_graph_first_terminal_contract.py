"""Durable terminal evidence for compiled graph-first Router reads."""

from __future__ import annotations

from operator import methodcaller
from typing import Protocol, TypeGuard, runtime_checkable
from uuid import uuid4

import pytest
from contextunity.core import ContextToken, TokenBuilder
from contextunity.core.tokens import ProjectBound
from contextunity.core.types import is_object_dict, is_object_list
from contextunity.router.cortex.compiler.types import CompilerEdgeSpec, CompilerNodeSpec, ProjectManifest
from contextunity.router.cortex.types import GraphState

pytestmark = [pytest.mark.integration, pytest.mark.inproc]


@runtime_checkable
class _CompiledGraph(Protocol):
    async def ainvoke(self, state: GraphState) -> object: ...


def _is_compiled_graph(value: object) -> TypeGuard[_CompiledGraph]:
    return isinstance(value, _CompiledGraph)


def _state(token: ContextToken) -> GraphState:
    return {
        "messages": [],
        "metadata": {
            "project_id": "test-project",
            "project_config": {"allowed_tenants": ["tenant-a"], "graph": {}},
        },
        "tenant_id": "tenant-a",
        "session_id": "graph-first-terminal-contract",
        "platform": "inproc",
        "access_token": token,
        "iteration": 0,
        "max_iterations": 1,
        "allowed_tools": [],
        "denied_tools": [],
        "trace_id": None,
        "_start_ts": 0.0,
        "final_output": {},
        "structured_output": "",
        "intermediate_results": {},
        "_last_node": "",
        "_raw_output": "",
        "dynamic": {},
        "__token__": token,
    }


async def _completed_graph_first_terminal_detail(
    brain_grpc_addr: str,
    token_builder: TokenBuilder,
    monkeypatch: pytest.MonkeyPatch,
    *,
    expect_graph_first_record: bool = True,
) -> object:
    """Run one compiled C0-on read through production terminal persistence."""
    from contextunity.core.config import get_core_config as get_shared_core_config
    from contextunity.core.sdk.payload import get_str
    from contextunity.core.signing import HmacBackend
    from contextunity.core.token_utils import serialize_token
    from contextunity.forge.data.brain_admin_client import BrainAdminClient
    from contextunity.router.core.config import RouterConfig
    from contextunity.router.core.config import reset_core_config as reset_router_core_config
    from contextunity.router.core.config import set_core_config as set_router_core_config
    from contextunity.router.core.context import reset_current_access_token, set_current_access_token
    from contextunity.router.cortex.compiler.builder import build_local_graph
    from contextunity.router.modules.observability.auto_tracer import BrainAutoTracer
    from contextunity.router.modules.tools.brain_trace_tools import get_brain_trace_client
    from contextunity.router.service.mixins.execution.runtime_evidence_finalizer import (
        finalize_runtime_evidence,
    )
    from contextunity.router.service.mixins.execution.runtime_evidence_setup import (
        reset_runtime_evidence,
        setup_runtime_evidence,
    )
    from contextunity.router.service.payloads import ExecuteAgentPayload
    from langchain_core.messages import HumanMessage

    graph_id = "project:test-project:graph-first-terminal-contract"
    trace_id = uuid4()
    token = token_builder.mint_root(
        user_ctx={},
        permissions=(
            "admin:all",
            "brain:read",
            "memory:read",
            "router:execute",
            "trace:read",
            "trace:write",
        ),
        project_binding=ProjectBound("test-project"),
        allowed_tenants=("tenant-a",),
        user_id="user-a",
        ttl_s=3600.0,
    )
    router_config = RouterConfig.model_validate(
        {
            "runtime_evidence_v1": True,
            "memory": {"graph_first_retrieval": {"enabled": True}},
        }
    )
    monkeypatch.setenv("CU_BRAIN_GRPC_URL", brain_grpc_addr)
    monkeypatch.setenv(
        "CU_FORGE_BOOTSTRAP_BEARER",
        serialize_token(token, backend=HmacBackend("test-project", "test-secret-1234")),
    )
    monkeypatch.setattr(router_config, "brain_url", brain_grpc_addr)
    set_router_core_config(router_config)
    shared_config = get_shared_core_config()
    monkeypatch.setattr(shared_config, "brain_url", brain_grpc_addr)
    monkeypatch.setattr(shared_config.security, "platform_secret", "test-secret-1234")
    monkeypatch.setattr(shared_config.security, "project_secret", "")
    tracer = BrainAutoTracer()
    setup = setup_runtime_evidence(
        token=token,
        tenant_id="tenant-a",
        graph_id=graph_id,
        trace_id=trace_id,
        project_config={"project_id": "test-project", "registration_hash": "d" * 64},
        metadata={
            "project_id": "test-project",
            "graph_name": graph_id,
            "session_id": "graph-first-terminal-contract",
        },
        callbacks=[tracer],
        baseline_tracer=tracer,
    )
    nodes: list[CompilerNodeSpec] = [
        {
            "name": "format",
            "type": "tool",
            "tool_binding": "router_format_output",
            "pii_masking": False,
            "config": {"tool_config": {"default_format": "json"}},
        }
    ]
    edges: list[CompilerEdgeSpec] = [
        {"from_node": "__start__", "to_node": "format"},
        {"from_node": "format", "to_node": "__end__"},
    ]
    manifest: ProjectManifest = {
        "config": {"memory": {"inject": True}},
        "services": {"brain": {"enabled": True}},
    }
    compiled: object = methodcaller("compile")(build_local_graph(nodes, edges, manifest))
    assert _is_compiled_graph(compiled)

    token_ref = set_current_access_token(token)
    try:
        state = _state(token)
        state["trace_id"] = str(trace_id)
        state["messages"] = [HumanMessage(content="terminal graph-first no-evidence query")]
        update = await compiled.ainvoke(state)
        assert is_object_dict(update)
        recorder = setup.run_recorder
        assert recorder is not None
        graph_first_records = [
            read for read in recorder.control_snapshot().brain_reads if read.query_kind == "graph_first"
        ]
        if expect_graph_first_record:
            assert len(graph_first_records) == 1
        snapshot = await finalize_runtime_evidence(
            setup=setup,
            failure=None,
            result={},
            token=token,
            tenant_id="tenant-a",
            params=ExecuteAgentPayload(agent_id=graph_id, input={}),
            metadata=setup.metadata,
            effective_user_id="user-a",
            graph_name=graph_id,
            wall_ms=1,
            last_user_msg="terminal graph-first no-evidence query",
            guard_result=None,
            execution_input={"messages": [], "metadata": setup.metadata},
        )
        assert snapshot is not None
        await get_brain_trace_client("tenant-a").close()
    finally:
        reset_runtime_evidence(setup)
        reset_current_access_token(token_ref)
        reset_router_core_config()

    async with BrainAdminClient(host=brain_grpc_addr) as forge_client:
        search_result = await forge_client.admin_search_traces(
            tenant_id="tenant-a",
            hours=None,
            limit=10,
        )
        traces = search_result.get("traces")
        if not is_object_list(traces):
            pytest.fail("Brain trace search did not return a trace list")
        matching = [trace for trace in traces if is_object_dict(trace) and get_str(trace, "id") == str(trace_id)]
        assert len(matching) == 1
        trace_id_value = get_str(matching[0], "id")
        return await forge_client.admin_get_trace_details(trace_id_value)


def _assert_one_closed_graph_first_read(detail: object) -> None:
    """Assert the durable v1 fact that C0-on contributed exactly one closed decision."""
    from contextunity.core.sdk.payload import get_json_dict, get_json_dict_list, get_str

    assert is_object_dict(detail)
    assert get_str(detail, "trace_schema_version") == "contextunity.execution-trace/v1"
    control = get_json_dict(detail, "control_evidence")
    reads = get_json_dict_list(control, "brain_reads")
    graph_first_reads = [read for read in reads if get_str(read, "query_kind") == "graph_first"]
    assert len(graph_first_reads) == 1
    evidence = graph_first_reads[0]
    assert set(evidence) == {
        "query_kind",
        "requested_depth",
        "effective_depth",
        "outcome",
        "degraded",
        "queue_wait_ms",
        "duration_ms",
        "retryable",
        "fault_ref",
        "retrieval_explanation",
    }
    assert evidence["outcome"] == "no_evidence"
    assert evidence["degraded"] is False
    assert evidence["retryable"] is False
    explanation = get_json_dict(evidence, "retrieval_explanation")
    assert explanation == {
        "outcome": "no_evidence",
        "source": "graph_then_vector",
        "fallback": "vector_once",
        "matched_ref_count": 0,
    }
    serialized = str(detail)
    assert "terminal graph-first no-evidence query" not in serialized
    assert "raw_content" not in serialized


@pytest.mark.asyncio
async def test_compiled_graph_first_read_persists_one_closed_v1_terminal_decision(
    brain_grpc_addr: str,
    token_builder: TokenBuilder,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """F4 contract-seam/integration-boundary: C0-on reaches durable v1 readback.

    This drives the compiled Router graph, active production recorder, typed
    terminal finalizer, real Brain gRPC service, and admin readback. No client,
    servicer, recorder, or terminal persistence boundary is mocked.

    Mutation detected: dropping the graph-first recorder causes the paired
    sensitivity test below to reject the persisted trace.
    """
    detail = await _completed_graph_first_terminal_detail(brain_grpc_addr, token_builder, monkeypatch)

    _assert_one_closed_graph_first_read(detail)


@pytest.mark.asyncio
async def test_compiled_graph_first_terminal_contract_detects_dropped_recorder(
    brain_grpc_addr: str,
    token_builder: TokenBuilder,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """F4 sensitivity: omitting the graph-first recorder makes v1 readback red."""
    from contextunity.router.cortex.compiler.platform_tools.brain import read_memory

    async def drop_graph_first_execution(**kwargs: object) -> None:
        _ = kwargs

    monkeypatch.setattr(read_memory, "record_graph_first_execution", drop_graph_first_execution)
    detail = await _completed_graph_first_terminal_detail(
        brain_grpc_addr, token_builder, monkeypatch, expect_graph_first_record=False
    )
    with pytest.raises(AssertionError):
        _assert_one_closed_graph_first_read(detail)
