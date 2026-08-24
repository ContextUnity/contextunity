"""In-process Brain Synapse: real SDK -> real interceptor -> real SQLite storage.

Proves the full Synapse contract-parity chain without mocks:
brain.proto -> payload model -> handler -> storage -> BrainClient SDK -> real gRPC call.
Mirrors ``test_brain_blackboard_inproc_grpc.py``'s scope; deep live-Postgres RLS
proof for Synapses lives in ``test_brain_synapses_rls_tenant_isolation_live.py``,
not this file.
"""

from __future__ import annotations

import pytest
from contextunity.core import ContextToken

pytestmark = pytest.mark.inproc


@pytest.mark.asyncio
async def test_record_then_query_roundtrip(brain_grpc_addr: str, memory_token: ContextToken):
    from contextunity.core.sdk import BrainClient

    client = BrainClient(host=brain_grpc_addr, token=memory_token, tenant_id="tenant-a")
    recorded = await client.record_synapse(
        agent_id="agent-1",
        action_type="tool_call",
        action_data={"tool": "search"},
        graph_run_id="opaque/run:1",
        node_role="worker",
        q_action=0.8,
        metadata={"phase": 2},
    )
    assert recorded.get("id")
    assert recorded.get("q_action") == 0.8
    assert recorded.get("status") == "active"
    assert recorded.get("node_role") == "worker"

    results = await client.query_synapses(min_q=0.0)
    assert len(results) == 1
    row = results[0]
    assert row["id"] == recorded["id"]
    assert row["action_data"] == {"tool": "search"}
    assert row["metadata"] == {"phase": 2}
    assert row["graph_run_id"] == "opaque/run:1"
    assert row["graph_name"] is None
    assert row["node_id"] is None
    assert row["action_data_ref"] is None
    await client.channel.close()


@pytest.mark.asyncio
async def test_query_preserves_client_id_through_handler_and_sdk(brain_grpc_addr: str, memory_token: ContextToken):
    """The public gRPC query projection preserves set and null client IDs."""
    from contextunity.brain.storage.synapse_row_contract import SYNAPSE_QUERY_FIELDS
    from contextunity.core.sdk import BrainClient

    client = BrainClient(host=brain_grpc_addr, token=memory_token, tenant_id="tenant-a")
    populated = await client.record_synapse(
        agent_id="agent-with-client",
        action_type="tool_call",
        client_id="client-123",
    )
    absent = await client.record_synapse(
        agent_id="agent-without-client",
        action_type="tool_call",
        client_id=None,
    )

    records = await client.query_synapses(min_q=0.0)
    populated_record = next(record for record in records if record.get("id") == populated.get("id"))
    absent_record = next(record for record in records if record.get("id") == absent.get("id"))
    assert set(populated_record) == set(SYNAPSE_QUERY_FIELDS)
    assert populated_record.get("client_id") == "client-123"
    assert absent_record.get("client_id") is None
    await client.channel.close()


@pytest.mark.asyncio
async def test_update_q_changes_values(brain_grpc_addr: str, memory_token: ContextToken):
    from contextunity.core.sdk import BrainClient

    client = BrainClient(host=brain_grpc_addr, token=memory_token, tenant_id="tenant-a")
    recorded = await client.record_synapse(agent_id="agent-1", action_type="x")

    updated = await client.update_synapse_q(
        synapse_id=str(recorded["id"]),
        q_action=0.95,
        fault_class="agent_fault",
        status="contradicted",
        event_id="evt-agent-fault-1",
    )
    assert updated.get("q_action") == 0.95

    results = await client.query_synapses(status="contradicted", min_q=0.0)
    assert len(results) == 1
    assert results[0]["fault_class"] == "agent_fault"
    await client.channel.close()


@pytest.mark.asyncio
async def test_update_q_reward_source_computes_delta_from_current_q(brain_grpc_addr: str, memory_token: ContextToken):
    """reward_source='node_execution' has the server compute the new
    Q-value via reward_policy.apply_node_execution_reward, not the caller
    — proving that function has a real runtime caller, not just pure-
    function unit tests."""
    from contextunity.core.sdk import BrainClient

    client = BrainClient(host=brain_grpc_addr, token=memory_token, tenant_id="tenant-a")
    recorded = await client.record_synapse(agent_id="agent-1", action_type="x", node_role="worker", q_action=0.5)

    updated = await client.update_synapse_q(
        synapse_id=str(recorded["id"]),
        reward_source="node_execution",
        node_role="worker",
        success=True,
        current_q_action=0.5,
        current_q_hypothesis=0.5,
        current_q_relevance=0.5,
        event_id="node-exec-evt-1",
    )
    assert updated["q_action"] == pytest.approx(0.505)
    await client.channel.close()


@pytest.mark.asyncio
async def test_planner_failure_updates_only_planner_synapse(brain_grpc_addr: str, memory_token: ContextToken):
    """A planner-role reward must update that planner's Synapse only —
    other synapses recorded in the same run (workers included) must stay
    untouched, proven with real, separate rows, not a single-record
    pure-function assertion."""
    from contextunity.core.sdk import BrainClient

    client = BrainClient(host=brain_grpc_addr, token=memory_token, tenant_id="tenant-a")
    graph_run_id = "run-isolation-1"
    planner = await client.record_synapse(
        agent_id="agent-1", action_type="plan", node_role="planner", graph_run_id=graph_run_id, q_hypothesis=0.5
    )
    worker_a = await client.record_synapse(
        agent_id="agent-2", action_type="tool_call", node_role="worker", graph_run_id=graph_run_id, q_action=0.5
    )
    worker_b = await client.record_synapse(
        agent_id="agent-3", action_type="tool_call", node_role="worker", graph_run_id=graph_run_id, q_action=0.5
    )

    await client.update_synapse_q(
        synapse_id=str(planner["id"]),
        reward_source="node_execution",
        node_role="planner",
        success=False,
        current_q_action=0.5,
        current_q_hypothesis=0.5,
        current_q_relevance=0.5,
        event_id="planner-fail-1",
    )

    results = await client.query_synapses(min_q=0.0)
    by_id = {row["id"]: row for row in results}
    assert by_id[planner["id"]]["q_hypothesis"] < 0.5  # penalized
    assert by_id[worker_a["id"]]["q_action"] == pytest.approx(0.5)  # untouched
    assert by_id[worker_b["id"]]["q_action"] == pytest.approx(0.5)  # untouched
    await client.channel.close()


@pytest.mark.asyncio
async def test_worker_failure_updates_only_that_worker_synapse(brain_grpc_addr: str, memory_token: ContextToken):
    """A worker tool failure must update only that worker's own Synapse —
    a sibling worker's Synapse in the same run must be unaffected."""
    from contextunity.core.sdk import BrainClient

    client = BrainClient(host=brain_grpc_addr, token=memory_token, tenant_id="tenant-a")
    graph_run_id = "run-isolation-2"
    worker_a = await client.record_synapse(
        agent_id="agent-a", action_type="tool_call", node_role="worker", graph_run_id=graph_run_id, q_action=0.5
    )
    worker_b = await client.record_synapse(
        agent_id="agent-b", action_type="tool_call", node_role="worker", graph_run_id=graph_run_id, q_action=0.5
    )

    await client.update_synapse_q(
        synapse_id=str(worker_a["id"]),
        reward_source="node_execution",
        node_role="worker",
        success=False,
        fault_class="agent_fault",
        current_q_action=0.5,
        current_q_hypothesis=0.5,
        current_q_relevance=0.5,
        event_id="worker-a-fail-1",
    )

    results = await client.query_synapses(min_q=0.0)
    by_id = {row["id"]: row for row in results}
    assert by_id[worker_a["id"]]["q_action"] < 0.5  # penalized
    assert by_id[worker_b["id"]]["q_action"] == pytest.approx(0.5)  # untouched
    await client.channel.close()


@pytest.mark.asyncio
async def test_infra_fault_update_records_event_q_unchanged(brain_grpc_addr: str, memory_token: ContextToken):
    """An infra_fault failure must record the fault_class as evidence but
    leave Q unchanged — non-agent faults never automatically degrade Q,
    wired through the real reward_source path (not just penalizes_agent_q
    in isolation)."""
    from contextunity.core.sdk import BrainClient

    client = BrainClient(host=brain_grpc_addr, token=memory_token, tenant_id="tenant-a")
    recorded = await client.record_synapse(agent_id="agent-1", action_type="x", node_role="worker", q_action=0.5)

    updated = await client.update_synapse_q(
        synapse_id=str(recorded["id"]),
        reward_source="node_execution",
        node_role="worker",
        success=False,
        fault_class="infra_fault",
        current_q_action=0.5,
        current_q_hypothesis=0.5,
        current_q_relevance=0.5,
        event_id="infra-fault-evt-1",
    )
    assert updated["q_action"] == pytest.approx(0.5)  # unchanged

    results = await client.query_synapses(min_q=0.0)
    row = next(r for r in results if r["id"] == recorded["id"])
    assert row["fault_class"] == "infra_fault"
    assert row["q_action"] == pytest.approx(0.5)
    await client.channel.close()


@pytest.mark.asyncio
async def test_update_q_event_id_replay_applies_once(brain_grpc_addr: str, memory_token: ContextToken):
    """The same event_id replayed over the real gRPC/handler/storage chain
    must not double-apply the Q change."""
    from contextunity.core.sdk import BrainClient

    client = BrainClient(host=brain_grpc_addr, token=memory_token, tenant_id="tenant-a")
    recorded = await client.record_synapse(agent_id="agent-1", action_type="x", q_action=0.5)

    first = await client.update_synapse_q(synapse_id=str(recorded["id"]), q_action=0.9, event_id="evt-1")
    assert first["q_action"] == 0.9

    replay = await client.update_synapse_q(synapse_id=str(recorded["id"]), q_action=0.1, event_id="evt-1")
    assert replay["q_action"] == 0.9  # unchanged — replay did not re-apply
    await client.channel.close()


@pytest.mark.asyncio
async def test_query_excludes_other_tenant(
    brain_grpc_addr: str,
    memory_token: ContextToken,
    memory_token_other_tenant: ContextToken,
):
    from contextunity.core.sdk import BrainClient

    writer = BrainClient(host=brain_grpc_addr, token=memory_token, tenant_id="tenant-a")
    await writer.record_synapse(agent_id="agent-1", action_type="secret")
    await writer.channel.close()

    reader = BrainClient(host=brain_grpc_addr, token=memory_token_other_tenant, tenant_id="tenant-b")
    results = await reader.query_synapses(min_q=0.0)
    assert results == []
    await reader.channel.close()


@pytest.mark.asyncio
async def test_record_permission_denied(brain_grpc_addr: str, deny_token_no_service_perms: ContextToken):
    from contextunity.core.exceptions import PlatformServiceError
    from contextunity.core.sdk import BrainClient

    client = BrainClient(host=brain_grpc_addr, token=deny_token_no_service_perms)
    with pytest.raises(PlatformServiceError) as exc:
        await client.record_synapse(agent_id="agent-1", action_type="x")
    assert "PERMISSION_DENIED" in str(exc.value)
    await client.channel.close()


@pytest.mark.asyncio
async def test_query_permission_denied(brain_grpc_addr: str, deny_token_no_service_perms: ContextToken):
    from contextunity.core.exceptions import PlatformServiceError
    from contextunity.core.sdk import BrainClient

    client = BrainClient(host=brain_grpc_addr, token=deny_token_no_service_perms)
    with pytest.raises(PlatformServiceError) as exc:
        await client.query_synapses(min_q=0.0)
    assert "PERMISSION_DENIED" in str(exc.value)
    await client.channel.close()


@pytest.mark.asyncio
async def test_update_q_unknown_id_raises(brain_grpc_addr: str, memory_token: ContextToken):
    from contextunity.core.exceptions import PlatformServiceError
    from contextunity.core.sdk import BrainClient

    client = BrainClient(host=brain_grpc_addr, token=memory_token, tenant_id="tenant-a")
    with pytest.raises(PlatformServiceError):
        await client.update_synapse_q(
            synapse_id="00000000-0000-0000-0000-000000000000",
            q_action=0.9,
            event_id="evt-missing-synapse",
        )
    await client.channel.close()


@pytest.mark.asyncio
async def test_large_action_data_converted_to_ref_not_rejected(brain_grpc_addr: str, memory_token: ContextToken):
    """RecordSynapse converts an oversized inline action_data to a
    PassByRef pointer instead of rejecting the write — the payload
    validator alone can only reject (it cannot perform the async
    Blackboard write itself), so this proves the handler-level conversion
    actually runs before validation."""
    from contextunity.core.passbyref import DEFAULT_PASSBYREF_THRESHOLD_BYTES, content_hash_of
    from contextunity.core.sdk import BrainClient

    client = BrainClient(host=brain_grpc_addr, token=memory_token, tenant_id="tenant-a")
    big_blob = {"data": "z" * (DEFAULT_PASSBYREF_THRESHOLD_BYTES + 500)}

    recorded = await client.record_synapse(agent_id="agent-1", action_type="tool_call", action_data=big_blob)
    assert recorded.get("id")

    results = await client.query_synapses(min_q=0.0)
    row = next(r for r in results if r["id"] == recorded["id"])
    assert row["action_data"] == {}
    assert row["action_data_ref"]
    assert row["content_hash"] == content_hash_of(big_blob)

    read = await client.read_blackboard(ids=[row["action_data_ref"]], tenant_id="tenant-a")
    assert read["records"][0]["content"] == big_blob
    await client.channel.close()


@pytest.mark.asyncio
async def test_synapse_rpc_disabled_returns_failed_precondition(
    brain_grpc_addr: str,
    memory_token: ContextToken,
    monkeypatch: pytest.MonkeyPatch,
):
    from contextunity.brain.core.config import get_core_config
    from contextunity.core.exceptions import PlatformServiceError
    from contextunity.core.sdk import BrainClient

    brain_config = get_core_config()
    monkeypatch.setattr(brain_config.synapses, "enabled", False)

    client = BrainClient(host=brain_grpc_addr, token=memory_token, tenant_id="tenant-a")
    with pytest.raises(PlatformServiceError) as exc:
        await client.record_synapse(agent_id="agent-1", action_type="x")
    assert "BRAIN_SYNAPSES_DISABLED" in str(exc.value)
    assert "FAILED_PRECONDITION" in str(exc.value)
    await client.channel.close()
