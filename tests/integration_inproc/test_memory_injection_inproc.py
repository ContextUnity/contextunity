"""In-process proof that the auto-injected memory nodes (_memory_load,
_memory_synapse_query) produced by ``inject_memory_nodes`` actually call
real Brain gRPC endpoints and populate state the way the LLM node consumes
it — not just that the node specs look right in isolation.
"""

from __future__ import annotations

import pytest

pytestmark = pytest.mark.inproc


@pytest.mark.asyncio
async def test_deep_depth_memory_and_synapse_nodes_populate_state(
    brain_grpc_addr: str, token_builder, monkeypatch: pytest.MonkeyPatch
):
    from contextunity.core.config import get_core_config
    from contextunity.core.sdk import BrainClient
    from contextunity.router.cortex.compiler.memory_injection import inject_memory_nodes
    from contextunity.router.cortex.compiler.node_executors.platform import make_platform_node

    monkeypatch.setattr(get_core_config(), "brain_url", brain_grpc_addr)

    user_token = token_builder.mint_root(
        user_ctx={},
        permissions=("brain:read", "memory:read", "memory:write"),
        allowed_tenants=("tenant-a",),
        user_id="user-1",
        ttl_s=3600.0,
    )

    client = BrainClient(host=brain_grpc_addr, token=user_token, tenant_id="tenant-a")
    await client.add_episode(tenant_id="tenant-a", user_id="user-1", content="asked about a refund")
    await client.record_synapse(
        agent_id="agent-1",
        action_type="tool_call",
        node_role="worker",
        q_action=0.9,
        q_hypothesis=0.9,
        q_relevance=0.9,
        context_summary="resolved a similar refund case",
    )
    await client.channel.close()

    nodes = [{"name": "planner", "type": "llm", "config": {}}]
    edges = [
        {"from_node": "__start__", "to_node": "planner"},
        {"from_node": "planner", "to_node": "__end__"},
    ]
    graph_config = {"config": {"memory": {"inject": True, "depth": "deep"}}}

    new_nodes, _ = inject_memory_nodes(nodes, edges, graph_config, synapse_lookup_enabled=True)
    load_spec = next(n for n in new_nodes if n["name"] == "_memory_load")
    synapse_spec = next(n for n in new_nodes if n["name"] == "_memory_synapse_query")

    state = {
        "tenant_id": "tenant-a",
        "messages": [],
        "__token__": user_token,
        "metadata": {"project_id": "test_project"},
    }

    load_node = make_platform_node(load_spec, {})
    load_update = await load_node(state, {})
    assert load_update["memory"]["episodes"]
    assert load_update["memory"]["episodes"][0]["content"] == "asked about a refund"

    synapse_node = make_platform_node(synapse_spec, {})
    synapse_update = await synapse_node(state, {})
    summaries = {row["context_summary"] for row in synapse_update["memory_synapses"]["synapses"]}
    assert "resolved a similar refund case" in summaries
