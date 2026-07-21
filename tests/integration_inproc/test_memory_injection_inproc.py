"""In-process proof that the auto-injected memory nodes (_memory_load,
_memory_synapse_query) produced by ``inject_memory_nodes`` actually call
real Brain gRPC endpoints and populate state the way the LLM node consumes
it — not just that the node specs look right in isolation.
"""

from __future__ import annotations

from uuid import uuid4

import pytest
from contextunity.core.sdk.conversation import (
    conversation_content_hash,
    conversation_record_id,
    conversation_source_hash,
)

pytestmark = pytest.mark.inproc


@pytest.mark.asyncio
async def test_deep_depth_memory_and_synapse_nodes_populate_state(
    brain_grpc_addr: str, token_builder, monkeypatch: pytest.MonkeyPatch
):
    from contextunity.core.authz.context import reset_auth_context
    from contextunity.core.config import get_core_config
    from contextunity.core.sdk import BrainClient
    from contextunity.core.signing import HmacBackend, set_signing_backend
    from contextunity.core.tokens import ContextToken, ProjectBound
    from contextunity.router.core.config import get_core_config as get_router_config
    from contextunity.router.cortex.compiler.memory_injection import inject_memory_nodes
    from contextunity.router.cortex.compiler.node_executors.platform import make_platform_node
    from contextunity.router.cortex.compiler.platform_tools.brain import (
        read_memory,
        read_synapse,
    )

    monkeypatch.setattr(get_core_config(), "brain_url", brain_grpc_addr)
    get_router_config()
    set_signing_backend(HmacBackend("test-project", "test-secret-1234"))

    user_token = token_builder.mint_root(
        user_ctx={},
        permissions=("brain:read", "memory:read", "memory:write"),
        project_binding=ProjectBound("test-project"),
        allowed_tenants=("tenant-a",),
        user_id="user-1",
        ttl_s=3600.0,
    )

    client = BrainClient(host=brain_grpc_addr, token=user_token, tenant_id="tenant-a")
    content = "asked about a refund"
    idempotency_key = f"inproc:{uuid4()}"
    await client.append_conversation_record(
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
    reset_auth_context()

    def brain_client(tenant_id: str, access_token: ContextToken) -> BrainClient:
        return BrainClient(
            host=brain_grpc_addr,
            token=access_token,
            tenant_id=tenant_id,
            auth_backend=HmacBackend("test-project", "test-secret-1234"),
        )

    monkeypatch.setattr(read_memory, "_get_brain_client", brain_client)
    monkeypatch.setattr(read_synapse, "_get_brain_client", brain_client)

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
    assert load_update["memory"]["conversation_records"]
    assert load_update["memory"]["conversation_records"][0]["content"] == content

    synapse_node = make_platform_node(synapse_spec, {})
    synapse_update = await synapse_node(state, {})
    summaries = {row["context_summary"] for row in synapse_update["memory_synapses"]["synapses"]}
    assert "resolved a similar refund case" in summaries
