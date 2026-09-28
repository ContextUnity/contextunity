"""In-process proof that declared Router memory seams call Brain gRPC."""

from __future__ import annotations

from operator import methodcaller
from typing import Protocol, TypeGuard, runtime_checkable
from uuid import uuid4

import pytest
from contextunity.core import ContextToken, TokenBuilder
from contextunity.core.sdk import BrainClient
from contextunity.core.sdk.conversation import (
    conversation_content_hash,
    conversation_record_id,
    conversation_source_hash,
)
from contextunity.core.sdk.payload import get_json_dict, get_object_list, get_str
from contextunity.core.tokens import ProjectBound
from contextunity.core.types import is_json_dict, is_object_dict
from contextunity.router.cortex.compiler.types import (
    CompilerEdgeSpec,
    CompilerNodeSpec,
    ProjectManifest,
)
from contextunity.router.cortex.types import GraphState

pytestmark = pytest.mark.inproc


@runtime_checkable
class _CompiledGraph(Protocol):
    async def ainvoke(self, state: GraphState) -> object: ...


def _is_compiled_graph(value: object) -> TypeGuard[_CompiledGraph]:
    return isinstance(value, _CompiledGraph)


def _graph_state(token: ContextToken) -> GraphState:
    return {
        "messages": [],
        "metadata": {
            "project_id": "test_project",
            "project_config": {"allowed_tenants": ["tenant-a"], "graph": {}},
        },
        "tenant_id": "tenant-a",
        "session_id": "session-1",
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


@pytest.mark.asyncio
async def test_declared_synapse_query_reads_back_seeded_tenant_synapse(
    brain_grpc_addr: str,
    token_builder: TokenBuilder,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    from contextunity.core.config import get_core_config
    from contextunity.router.core.context import reset_current_access_token, set_current_access_token
    from contextunity.router.cortex.compiler.builder import build_local_graph

    monkeypatch.setattr(get_core_config(), "brain_url", brain_grpc_addr)

    user_token = token_builder.mint_root(
        user_ctx={},
        permissions=(
            "brain:read",
            "memory:read",
            "memory:write",
            "privacy:anonymize",
            "privacy:check_pii",
            "privacy:deanonymize",
        ),
        project_binding=ProjectBound("test-project"),
        allowed_tenants=("tenant-a",),
        user_id="user-1",
        ttl_s=3600.0,
    )

    seed = BrainClient(host=brain_grpc_addr, token=user_token, tenant_id="tenant-a")
    content = "asked about a refund"
    idempotency_key = f"inproc:{uuid4()}"
    try:
        await seed.append_conversation_record(
            record_id=conversation_record_id(tenant_id="tenant-a", idempotency_key=idempotency_key),
            tenant_id="tenant-a",
            user_id="user-1",
            session_id=None,
            role="user",
            kind="message",
            content=content,
            content_hash=conversation_content_hash(content),
            source_hash=conversation_source_hash(idempotency_key),
            graph_run_id=None,
            metadata_version=1,
            idempotency_key=idempotency_key,
            metadata={},
        )
        await seed.record_synapse(
            agent_id="agent-1",
            action_type="tool_call",
            node_role="worker",
            q_action=0.9,
            q_hypothesis=0.9,
            q_relevance=0.9,
            context_summary="resolved a similar refund case",
        )
    finally:
        await seed.channel.close()

    nodes: list[CompilerNodeSpec] = [
        {
            "name": "planner",
            "type": "tool",
            "tool_binding": "brain_synapse_query",
            "config": {
                "synapse_lookup": True,
                "synapse_action_type": "tool_call",
                "synapse_agent_id": "agent-1",
                "synapse_node_role": "worker",
                "synapse_min_q": 0.85,
                "synapse_limit": 3,
            },
        }
    ]
    edges: list[CompilerEdgeSpec] = [
        {"from_node": "__start__", "to_node": "planner"},
        {"from_node": "planner", "to_node": "__end__"},
    ]
    graph_config: ProjectManifest = {
        "config": {"memory": {"synapse_lookup": {"enabled": True}}},
        "services": {"brain": {"enabled": True}},
    }
    compiled: object = methodcaller("compile")(build_local_graph(nodes, edges, graph_config))
    assert _is_compiled_graph(compiled)

    token_ref = set_current_access_token(user_token)
    try:
        state = _graph_state(user_token)
        state["tenant_id"] = "tenant-b"
        update = await compiled.ainvoke(state)
    finally:
        reset_current_access_token(token_ref)
    assert is_object_dict(update)
    synapses = get_object_list(get_json_dict(update, "dynamic"), "synapses")
    summaries = {get_str(row, "context_summary") for row in synapses if is_json_dict(row)}
    assert "resolved a similar refund case" in summaries


@pytest.mark.asyncio
async def test_deep_memory_injection_executes_generated_secure_nodes_with_tenant_bound_reads(
    brain_grpc_addr: str,
    token_builder: TokenBuilder,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """The public builder executes deep memory reads through the real Brain boundary.

    The signed token selects tenant-a even when the client-writable state field
    claims tenant-b.  The two generated read results remain separate: BrainCell
    conversation history is returned in ``memory`` and BrainSynapse rows in
    ``memory_synapses``.
    """
    from contextunity.core.config import get_core_config
    from contextunity.router.core.context import reset_current_access_token, set_current_access_token
    from contextunity.router.cortex.compiler.builder import build_local_graph
    from langchain_core.messages import HumanMessage

    monkeypatch.setattr(get_core_config(), "brain_url", brain_grpc_addr)
    tenant_a_token = token_builder.mint_root(
        user_ctx={},
        permissions=(
            "memory:read",
            "memory:write",
            "router:execute",
            "privacy:anonymize",
            "privacy:check_pii",
            "privacy:deanonymize",
        ),
        project_binding=ProjectBound("test-project"),
        allowed_tenants=("tenant-a",),
        user_id="user-1",
        ttl_s=3600.0,
    )
    tenant_b_token = token_builder.mint_root(
        user_ctx={},
        permissions=("memory:write",),
        project_binding=ProjectBound("test-project"),
        allowed_tenants=("tenant-b",),
        user_id="user-1",
        ttl_s=3600.0,
    )

    async with BrainClient(host=brain_grpc_addr, token=tenant_a_token, tenant_id="tenant-a") as client:
        content = "tenant-a conversation"
        idempotency_key = f"inproc:{uuid4()}"
        await client.append_conversation_record(
            record_id=conversation_record_id(tenant_id="tenant-a", idempotency_key=idempotency_key),
            tenant_id="tenant-a",
            user_id="user-1",
            session_id="session-1",
            role="user",
            kind="message",
            content=content,
            content_hash=conversation_content_hash(content),
            source_hash=conversation_source_hash(idempotency_key),
            graph_run_id=None,
            metadata_version=1,
            idempotency_key=idempotency_key,
            metadata={},
        )
        await client.record_synapse(
            agent_id="agent-a",
            action_type="tool_call",
            node_role="worker",
            context_summary="tenant-a synapse",
            q_action=0.9,
            q_hypothesis=0.9,
            q_relevance=0.9,
        )

    async with BrainClient(host=brain_grpc_addr, token=tenant_b_token, tenant_id="tenant-b") as client:
        await client.record_synapse(
            agent_id="agent-b",
            action_type="tool_call",
            node_role="worker",
            context_summary="tenant-b synapse",
            q_action=0.9,
            q_hypothesis=0.9,
            q_relevance=0.9,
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
    graph_config: ProjectManifest = {
        "config": {
            "memory": {
                "inject": True,
                "depth": "deep",
                "synapse_lookup": {"enabled": True},
            }
        },
        "services": {"brain": {"enabled": True}},
    }
    compiled: object = methodcaller("compile")(build_local_graph(nodes, edges, graph_config))
    assert _is_compiled_graph(compiled)

    token_ref = set_current_access_token(tenant_a_token)
    try:
        state = _graph_state(tenant_a_token)
        state["tenant_id"] = "tenant-b"
        state["messages"] = [HumanMessage(content="tenant-a conversation")]
        update = await compiled.ainvoke(state)
    finally:
        reset_current_access_token(token_ref)

    assert is_object_dict(update)
    memory = get_json_dict(update, "memory")
    memory_synapses = get_json_dict(update, "memory_synapses")
    conversations = get_object_list(memory, "conversation_records")
    synapses = get_object_list(memory_synapses, "synapses")
    assert get_object_list(memory, "synapses") == []
    assert get_object_list(memory_synapses, "conversation_records") == []
    assert all(is_json_dict(row) for row in conversations)
    assert all(is_json_dict(row) for row in synapses)
    assert {get_str(row, "content") for row in conversations if is_json_dict(row)} == {"tenant-a conversation"}
    assert {get_str(row, "context_summary") for row in synapses if is_json_dict(row)} == {"tenant-a synapse"}


@pytest.mark.asyncio
async def test_router_default_user_turn_append_reads_back_through_owned_session_projection(
    brain_grpc_addr: str,
    token_builder: TokenBuilder,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    from contextunity.core.config import get_core_config
    from contextunity.router.cortex.memory.auto_extract import (
        drain_auto_extract_background_tasks,
        maybe_schedule_auto_extract_on_user_turn,
    )
    from langchain_core.messages import HumanMessage

    monkeypatch.setattr(get_core_config(), "brain_url", brain_grpc_addr)
    user_token = token_builder.mint_root(
        user_ctx={},
        permissions=("memory:read", "memory:write"),
        project_binding=ProjectBound("test-project"),
        allowed_tenants=("tenant-a",),
        user_id="user-1",
        ttl_s=3600.0,
    )
    state = _graph_state(user_token)
    state["messages"] = [HumanMessage(content="Remember this session")]

    maybe_schedule_auto_extract_on_user_turn(state=state)
    await drain_auto_extract_background_tasks()

    async with BrainClient(host=brain_grpc_addr, token=user_token, tenant_id="tenant-a") as client:
        records = await client.query_conversation_history(
            tenant_id="tenant-a",
            projection="session",
            session_id="session-1",
            user_id="user-1",
        )

    assert [record.content for record in records] == ["Remember this session"]


@pytest.mark.asyncio
async def test_memory_injection_compiles_and_persists_through_public_builder(
    brain_grpc_addr: str,
    token_builder: TokenBuilder,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """The public builder compiles generated memory nodes and runs their save executor."""
    from contextunity.core.config import get_core_config
    from contextunity.router.core.context import reset_current_access_token, set_current_access_token
    from contextunity.router.cortex.compiler.builder import build_local_graph
    from langchain_core.messages import HumanMessage

    monkeypatch.setattr(get_core_config(), "brain_url", brain_grpc_addr)
    user_token = token_builder.mint_root(
        user_ctx={},
        permissions=("memory:read", "memory:write"),
        project_binding=ProjectBound("test-project"),
        allowed_tenants=("tenant-a",),
        user_id="user-1",
        ttl_s=3600.0,
    )
    nodes: list[CompilerNodeSpec] = [
        {
            "name": "synapse_query",
            "type": "tool",
            "tool_binding": "brain_synapse_query",
            "pii_masking": False,
            "config": {"state_output_key": "dynamic"},
        }
    ]
    edges: list[CompilerEdgeSpec] = [
        {"from_node": "__start__", "to_node": "synapse_query"},
        {"from_node": "synapse_query", "to_node": "__end__"},
    ]
    graph_config: ProjectManifest = {
        "config": {"memory": {"inject": True}},
        "services": {"brain": {"enabled": True}},
    }
    compiled: object = methodcaller("compile")(build_local_graph(nodes, edges, graph_config))
    assert _is_compiled_graph(compiled)

    token_ref = set_current_access_token(user_token)
    try:
        state = _graph_state(user_token)
        state["messages"] = [HumanMessage(content="Compiler-generated memory save")]
        _ = await compiled.ainvoke(state)
    finally:
        reset_current_access_token(token_ref)

    async with BrainClient(host=brain_grpc_addr, token=user_token, tenant_id="tenant-a") as client:
        records = await client.query_conversation_history(
            tenant_id="tenant-a",
            projection="session",
            session_id="session-1",
            user_id="user-1",
        )

    assert [record.content for record in records] == ["Compiler-generated memory save"]
