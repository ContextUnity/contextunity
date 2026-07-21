"""In-process Router platform tool: real PlatformToolRegistry dispatch ->
real BrainClient -> real in-process ContextBrain gRPC. No mocks.

Goes through ``make_platform_node()`` — the exact factory the graph compiler
uses — so scope enforcement, tenant resolution, and config validation are
exercised the same way a compiled manifest node would exercise them.
"""

from __future__ import annotations

import pytest
from contextunity.core import ContextToken

pytestmark = pytest.mark.inproc


@pytest.fixture(autouse=True)
def _bind_platform_brain_client(
    brain_grpc_addr: str,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    from contextunity.core.sdk import BrainClient
    from contextunity.core.signing import HmacBackend
    from contextunity.router.cortex.compiler.platform_tools.brain import (
        executors,
        read_synapse,
    )

    def brain_client(tenant_id: str, access_token: ContextToken) -> BrainClient:
        return BrainClient(
            host=brain_grpc_addr,
            token=access_token,
            tenant_id=tenant_id,
            auth_backend=HmacBackend("test-project", "test-secret-1234"),
        )

    monkeypatch.setattr(executors, "_get_brain_client", brain_client)
    monkeypatch.setattr(read_synapse, "_get_brain_client", brain_client)


def _query_node_spec(*, min_q: float = 0.0, limit: int = 10, state_output_key: str = "final_output") -> dict:
    return {
        "name": "synapse_query",
        "tool_binding": "platform:brain_synapse_query",
        "tool_name": "brain_synapse_query",
        "tool_kind": "platform",
        "config": {
            "state_output_key": state_output_key,
            "tool_config": {"min_q": min_q, "limit": limit},
        },
        "meta": {"handler": "brain_synapse_query", "source": "platform_registry"},
    }


def _record_node_spec(*, action_type: str = "tool_call") -> dict:
    return {
        "name": "synapse_record",
        "tool_binding": "platform:brain_synapse_record",
        "tool_name": "brain_synapse_record",
        "tool_kind": "platform",
        "config": {"tool_config": {"action_type": action_type}},
        "meta": {"handler": "brain_synapse_record", "source": "platform_registry"},
    }


def _update_q_node_spec(*, q_action: float) -> dict:
    return {
        "name": "synapse_update_q",
        "tool_binding": "platform:brain_synapse_update_q",
        "tool_name": "brain_synapse_update_q",
        "tool_kind": "platform",
        "config": {"tool_config": {"q_action": q_action}},
        "meta": {"handler": "brain_synapse_update_q", "source": "platform_registry"},
    }


@pytest.mark.asyncio
async def test_record_then_query_roundtrip(
    brain_grpc_addr: str, memory_token: ContextToken, monkeypatch: pytest.MonkeyPatch
):
    from contextunity.core.config import get_core_config
    from contextunity.router.cortex.compiler.node_executors.platform import make_platform_node

    monkeypatch.setattr(get_core_config(), "brain_url", brain_grpc_addr)

    state = {
        "tenant_id": "tenant-a",
        "messages": [],
        "__token__": memory_token,
        "metadata": {"project_id": "test_project", "agent_id": "agent-synapse-test"},
        "final_output": {"decision": "approved", "confidence": 0.9},
        "_last_node": "worker",
    }

    record_node = make_platform_node(_record_node_spec(), {})
    record_update = await record_node(state, {})
    recorded = record_update["final_output"]
    assert recorded["id"]
    assert recorded["action_type"] == "tool_call"

    query_node = make_platform_node(_query_node_spec(min_q=0.0, limit=10), {})
    query_update = await query_node(state, {})
    result = query_update["final_output"]
    assert result["cache_hit"] is False
    synapse_ids = {row["id"] for row in result["synapses"]}
    assert recorded["id"] in synapse_ids


@pytest.mark.asyncio
async def test_synapse_query_cache_hits_within_one_run(
    brain_grpc_addr: str, memory_token: ContextToken, monkeypatch: pytest.MonkeyPatch
):
    from contextunity.core.config import get_core_config
    from contextunity.router.cortex.compiler.node_executors.platform import make_platform_node

    monkeypatch.setattr(get_core_config(), "brain_url", brain_grpc_addr)

    state = {
        "tenant_id": "tenant-a",
        "messages": [],
        "__token__": memory_token,
        "metadata": {"project_id": "test_project"},
    }

    # Cache only accumulates when state_output_key routes through "dynamic" —
    # the shape the synapse_lookup auto-injected node always uses.
    query_node = make_platform_node(_query_node_spec(min_q=0.0, limit=5, state_output_key="dynamic"), {})

    first_update = await query_node(state, {})
    assert first_update["dynamic"]["cache_hit"] is False

    state_after_first = {**state, "dynamic": first_update["dynamic"]}
    second_update = await query_node(state_after_first, {})
    assert second_update["dynamic"]["cache_hit"] is True


@pytest.mark.asyncio
async def test_multi_node_graph_run_makes_one_synapse_call_not_n(
    brain_grpc_addr: str, memory_token: ContextToken, monkeypatch: pytest.MonkeyPatch
):
    """N+1 guard: a graph with several different nodes requesting
    synapse_lookup with identical params must perform exactly one real
    Brain call across the whole run, not one per node — proven through the
    real auto-injection mechanism (inject_synapse_query_nodes), not by
    manually re-invoking a single node."""
    from contextunity.core.config import get_core_config
    from contextunity.router.cortex.compiler.memory_injection import inject_synapse_query_nodes
    from contextunity.router.cortex.compiler.node_executors.platform import make_platform_node

    monkeypatch.setattr(get_core_config(), "brain_url", brain_grpc_addr)

    node_config = {"synapse_lookup": True, "synapse_min_q": 0.0, "synapse_limit": 5}
    nodes = [
        {"name": "planner", "type": "llm", "config": node_config},
        {"name": "worker", "type": "llm", "config": node_config},
        {"name": "terminal", "type": "llm", "config": node_config},
    ]
    edges = [
        {"from_node": "__start__", "to_node": "planner"},
        {"from_node": "planner", "to_node": "worker"},
        {"from_node": "worker", "to_node": "terminal"},
        {"from_node": "terminal", "to_node": "__end__"},
    ]
    new_nodes, _ = inject_synapse_query_nodes(nodes, edges, {}, synapse_lookup_enabled=True)
    query_specs = [n for n in new_nodes if n["name"].endswith("_synapse_query")]
    assert len(query_specs) == 3  # one auto-injected query node per graph node

    state = {
        "tenant_id": "tenant-a",
        "messages": [],
        "__token__": memory_token,
        "metadata": {"project_id": "test_project"},
    }

    cache_hits: list[bool] = []
    for spec in query_specs:
        query_node = make_platform_node(spec, {})
        update = await query_node(state, {})
        cache_hits.append(update["dynamic"]["cache_hit"])
        state = {**state, "dynamic": update["dynamic"]}

    # First node performs the real call; every subsequent node with the
    # same params reuses the cache instead of hitting Brain again.
    assert cache_hits == [False, True, True]


@pytest.mark.asyncio
async def test_update_q_changes_recorded_synapse(
    brain_grpc_addr: str, memory_token: ContextToken, monkeypatch: pytest.MonkeyPatch
):
    from contextunity.core.config import get_core_config
    from contextunity.router.cortex.compiler.node_executors.platform import make_platform_node

    monkeypatch.setattr(get_core_config(), "brain_url", brain_grpc_addr)

    state = {
        "tenant_id": "tenant-a",
        "messages": [],
        "__token__": memory_token,
        "metadata": {"project_id": "test_project"},
        "final_output": {"outcome": "success"},
    }

    record_node = make_platform_node(_record_node_spec(action_type="plan"), {})
    record_update = await record_node(state, {})
    synapse_id = record_update["final_output"]["id"]

    state_with_id = {**state, "dynamic": {"synapse_id": synapse_id, "review_id": "review-1"}}
    update_node = make_platform_node(_update_q_node_spec(q_action=0.95), {})
    update_result = await update_node(state_with_id, {})

    assert update_result["final_output"]["id"] == synapse_id
    assert update_result["final_output"]["q_action"] == pytest.approx(0.95)


@pytest.mark.asyncio
async def test_record_rejects_query_only_scope(brain_grpc_addr: str, token_builder, monkeypatch: pytest.MonkeyPatch):
    """A memory:read-only token must NOT satisfy brain_synapse_record — it
    requires memory:write, same as the RPC-level permission map on Brain."""
    from contextunity.core.config import get_core_config
    from contextunity.core.exceptions import SecurityError
    from contextunity.router.cortex.compiler.node_executors.platform import make_platform_node

    monkeypatch.setattr(get_core_config(), "brain_url", brain_grpc_addr)

    read_only_token = token_builder.mint_root(
        user_ctx={},
        permissions=("memory:read",),
        allowed_tenants=("tenant-a",),
        ttl_s=3600.0,
    )
    state = {
        "tenant_id": "tenant-a",
        "messages": [],
        "__token__": read_only_token,
        "metadata": {"project_id": "test_project"},
        "final_output": {"data": 1},
    }

    record_node = make_platform_node(_record_node_spec(), {})
    with pytest.raises(SecurityError, match="memory:write"):
        await record_node(state, {})
