"""In-process Brain Synapse: real SDK -> interceptor -> SQLite storage.

Proves the Synapse contract-parity chain without mocks:
brain.proto -> payload model -> handler -> storage -> BrainClient over grpc.aio.
Live Postgres RLS for Synapses lives in ``test_brain_synapses_rls_tenant_isolation_live.py``.
"""

from __future__ import annotations

import pytest
from contextunity.core import BrainClient, ContextToken
from contextunity.core.exceptions import PlatformServiceError
from contextunity.core.passbyref import DEFAULT_PASSBYREF_THRESHOLD_BYTES, content_hash_of
from contextunity.core.sdk.payload import get_dict_list, get_float, get_json_dict, get_json_value, get_str
from contextunity.core.sdk.responses import SynapseRecord
from contextunity.core.sdk.types import TokenProviderFactory
from contextunity.core.types import ContextUnitPayload, JsonDict

pytestmark = pytest.mark.inproc


class _TokenBearer:
    """TokenProviderFactory that presents a minted ContextToken."""

    def __init__(self, token: ContextToken) -> None:
        self._token = token

    def __call__(self) -> ContextToken:
        return self._token


def _token_provider(token: ContextToken) -> TokenProviderFactory:
    return _TokenBearer(token)


def _brain(host: str, token: ContextToken, tenant_id: str | None = None) -> BrainClient:
    return BrainClient(host=host, token=_token_provider(token), tenant_id=tenant_id)


def _synapse_id(payload: ContextUnitPayload) -> str:
    synapse_id = get_str(payload, "id")
    assert synapse_id
    return synapse_id


def _by_id(rows: list[SynapseRecord]) -> dict[str, SynapseRecord]:
    return {get_str(row, "id"): row for row in rows}


def _assert_permission_denied(exc: PlatformServiceError, rpc: str) -> None:
    assert "PERMISSION_DENIED" in str(exc)
    assert get_str(exc.details, "upstream_service") == "Brain"
    assert get_str(exc.details, "upstream_rpc") == rpc


@pytest.mark.asyncio
async def test_record_then_query_roundtrip(brain_grpc_addr: str, memory_token: ContextToken) -> None:
    async with _brain(brain_grpc_addr, memory_token, "tenant-a") as client:
        recorded = await client.record_synapse(
            agent_id="agent-1",
            action_type="tool_call",
            action_data={"tool": "search"},
            graph_run_id="opaque/run:1",
            node_role="worker",
            q_action=0.8,
            metadata={"phase": 2},
        )
        synapse_id = _synapse_id(recorded)
        assert get_float(recorded, "q_action") == 0.8
        assert get_str(recorded, "status") == "active"
        assert get_str(recorded, "node_role") == "worker"

        results = await client.query_synapses(min_q=0.0)
        assert len(results) == 1
        row = results[0]
        assert get_str(row, "id") == synapse_id
        assert get_json_dict(row, "action_data") == {"tool": "search"}
        assert get_json_dict(row, "metadata") == {"phase": 2}
        assert get_str(row, "graph_run_id") == "opaque/run:1"
        assert get_json_value(row, "graph_name") is None
        assert get_json_value(row, "node_id") is None
        assert get_json_value(row, "action_data_ref") is None


@pytest.mark.asyncio
async def test_query_preserves_client_id_through_handler_and_sdk(
    brain_grpc_addr: str,
    memory_token: ContextToken,
) -> None:
    """The public gRPC query projection preserves set and null client IDs."""
    from contextunity.brain.storage.synapse_row_contract import SYNAPSE_QUERY_FIELDS

    async with _brain(brain_grpc_addr, memory_token, "tenant-a") as client:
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
        records = _by_id(await client.query_synapses(min_q=0.0))

    populated_record = records[_synapse_id(populated)]
    absent_record = records[_synapse_id(absent)]
    assert set(populated_record) == set(SYNAPSE_QUERY_FIELDS)
    assert get_str(populated_record, "client_id") == "client-123"
    assert get_json_value(absent_record, "client_id") is None


@pytest.mark.asyncio
async def test_update_q_changes_values(brain_grpc_addr: str, memory_token: ContextToken) -> None:
    async with _brain(brain_grpc_addr, memory_token, "tenant-a") as client:
        recorded = await client.record_synapse(agent_id="agent-1", action_type="x")
        updated = await client.update_synapse_q(
            synapse_id=_synapse_id(recorded),
            q_action=0.95,
            fault_class="agent_fault",
            status="contradicted",
            event_id="evt-agent-fault-1",
        )
        assert get_float(updated, "q_action") == 0.95

        results = await client.query_synapses(status="contradicted", min_q=0.0)
        assert len(results) == 1
        assert get_str(results[0], "fault_class") == "agent_fault"


@pytest.mark.asyncio
async def test_update_q_reward_source_computes_delta_from_current_q(
    brain_grpc_addr: str, memory_token: ContextToken
) -> None:
    """reward_source='node_execution' has the server compute Q via reward_policy."""
    async with _brain(brain_grpc_addr, memory_token, "tenant-a") as client:
        recorded = await client.record_synapse(agent_id="agent-1", action_type="x", node_role="worker", q_action=0.5)
        updated = await client.update_synapse_q(
            synapse_id=_synapse_id(recorded),
            reward_source="node_execution",
            node_role="worker",
            success=True,
            current_q_action=0.5,
            current_q_hypothesis=0.5,
            current_q_relevance=0.5,
            event_id="node-exec-evt-1",
        )
        assert abs(get_float(updated, "q_action") - 0.505) < 1e-9


@pytest.mark.asyncio
async def test_planner_failure_updates_only_planner_synapse(brain_grpc_addr: str, memory_token: ContextToken) -> None:
    """Planner-role reward updates that planner Synapse only; sibling workers stay put."""
    async with _brain(brain_grpc_addr, memory_token, "tenant-a") as client:
        graph_run_id = "run-isolation-1"
        planner = await client.record_synapse(
            agent_id="agent-1",
            action_type="plan",
            node_role="planner",
            graph_run_id=graph_run_id,
            q_hypothesis=0.5,
        )
        worker_a = await client.record_synapse(
            agent_id="agent-2",
            action_type="tool_call",
            node_role="worker",
            graph_run_id=graph_run_id,
            q_action=0.5,
        )
        worker_b = await client.record_synapse(
            agent_id="agent-3",
            action_type="tool_call",
            node_role="worker",
            graph_run_id=graph_run_id,
            q_action=0.5,
        )

        await client.update_synapse_q(
            synapse_id=_synapse_id(planner),
            reward_source="node_execution",
            node_role="planner",
            success=False,
            current_q_action=0.5,
            current_q_hypothesis=0.5,
            current_q_relevance=0.5,
            event_id="planner-fail-1",
        )

        by_id = _by_id(await client.query_synapses(min_q=0.0))
        assert get_float(by_id[_synapse_id(planner)], "q_hypothesis") < 0.5
        assert get_float(by_id[_synapse_id(worker_a)], "q_action") == 0.5
        assert get_float(by_id[_synapse_id(worker_b)], "q_action") == 0.5


@pytest.mark.asyncio
async def test_worker_failure_updates_only_that_worker_synapse(
    brain_grpc_addr: str, memory_token: ContextToken
) -> None:
    """Worker tool failure updates only that worker's Synapse in the same run."""
    async with _brain(brain_grpc_addr, memory_token, "tenant-a") as client:
        graph_run_id = "run-isolation-2"
        worker_a = await client.record_synapse(
            agent_id="agent-a",
            action_type="tool_call",
            node_role="worker",
            graph_run_id=graph_run_id,
            q_action=0.5,
        )
        worker_b = await client.record_synapse(
            agent_id="agent-b",
            action_type="tool_call",
            node_role="worker",
            graph_run_id=graph_run_id,
            q_action=0.5,
        )

        await client.update_synapse_q(
            synapse_id=_synapse_id(worker_a),
            reward_source="node_execution",
            node_role="worker",
            success=False,
            fault_class="agent_fault",
            current_q_action=0.5,
            current_q_hypothesis=0.5,
            current_q_relevance=0.5,
            event_id="worker-a-fail-1",
        )

        by_id = _by_id(await client.query_synapses(min_q=0.0))
        assert get_float(by_id[_synapse_id(worker_a)], "q_action") < 0.5
        assert get_float(by_id[_synapse_id(worker_b)], "q_action") == 0.5


@pytest.mark.asyncio
async def test_infra_fault_update_records_event_q_unchanged(brain_grpc_addr: str, memory_token: ContextToken) -> None:
    """infra_fault records evidence but does not automatically degrade Q."""
    async with _brain(brain_grpc_addr, memory_token, "tenant-a") as client:
        recorded = await client.record_synapse(agent_id="agent-1", action_type="x", node_role="worker", q_action=0.5)
        updated = await client.update_synapse_q(
            synapse_id=_synapse_id(recorded),
            reward_source="node_execution",
            node_role="worker",
            success=False,
            fault_class="infra_fault",
            current_q_action=0.5,
            current_q_hypothesis=0.5,
            current_q_relevance=0.5,
            event_id="infra-fault-evt-1",
        )
        assert get_float(updated, "q_action") == 0.5

        row = _by_id(await client.query_synapses(min_q=0.0))[_synapse_id(recorded)]
        assert get_str(row, "fault_class") == "infra_fault"
        assert get_float(row, "q_action") == 0.5


@pytest.mark.asyncio
async def test_update_q_event_id_replay_applies_once(brain_grpc_addr: str, memory_token: ContextToken) -> None:
    """The same event_id over grpc.aio/handler/storage must not double-apply Q."""
    async with _brain(brain_grpc_addr, memory_token, "tenant-a") as client:
        recorded = await client.record_synapse(agent_id="agent-1", action_type="x", q_action=0.5)
        synapse_id = _synapse_id(recorded)
        first = await client.update_synapse_q(synapse_id=synapse_id, q_action=0.9, event_id="evt-1")
        assert get_float(first, "q_action") == 0.9

        replay = await client.update_synapse_q(synapse_id=synapse_id, q_action=0.1, event_id="evt-1")
        assert get_float(replay, "q_action") == 0.9


@pytest.mark.asyncio
async def test_query_excludes_other_tenant(
    brain_grpc_addr: str,
    memory_token: ContextToken,
    memory_token_other_tenant: ContextToken,
) -> None:
    async with _brain(brain_grpc_addr, memory_token, "tenant-a") as writer:
        await writer.record_synapse(agent_id="agent-1", action_type="secret")

    async with _brain(brain_grpc_addr, memory_token_other_tenant, "tenant-b") as reader:
        results = await reader.query_synapses(min_q=0.0)
    assert results == []


@pytest.mark.asyncio
async def test_record_permission_denied(brain_grpc_addr: str, deny_token_no_service_perms: ContextToken) -> None:
    async with _brain(brain_grpc_addr, deny_token_no_service_perms) as client:
        with pytest.raises(PlatformServiceError) as exc:
            await client.record_synapse(agent_id="agent-1", action_type="x")
    _assert_permission_denied(exc.value, "RecordSynapse")


@pytest.mark.asyncio
async def test_query_permission_denied(brain_grpc_addr: str, deny_token_no_service_perms: ContextToken) -> None:
    async with _brain(brain_grpc_addr, deny_token_no_service_perms) as client:
        with pytest.raises(PlatformServiceError) as exc:
            await client.query_synapses(min_q=0.0)
    _assert_permission_denied(exc.value, "QuerySynapses")


@pytest.mark.asyncio
async def test_update_q_unknown_id_raises(brain_grpc_addr: str, memory_token: ContextToken) -> None:
    async with _brain(brain_grpc_addr, memory_token, "tenant-a") as client:
        with pytest.raises(PlatformServiceError) as exc:
            await client.update_synapse_q(
                synapse_id="00000000-0000-0000-0000-000000000000",
                q_action=0.9,
                event_id="evt-missing-synapse",
            )
    assert get_str(exc.value.details, "upstream_service") == "Brain"
    assert get_str(exc.value.details, "upstream_rpc") == "UpdateSynapseQ"


@pytest.mark.asyncio
async def test_large_action_data_converted_to_ref_not_rejected(
    brain_grpc_addr: str, memory_token: ContextToken
) -> None:
    """Oversized inline action_data becomes a PassByRef pointer, not a reject."""
    async with _brain(brain_grpc_addr, memory_token, "tenant-a") as client:
        big_blob: JsonDict = {"data": "z" * (DEFAULT_PASSBYREF_THRESHOLD_BYTES + 500)}
        recorded = await client.record_synapse(agent_id="agent-1", action_type="tool_call", action_data=big_blob)
        synapse_id = _synapse_id(recorded)

        row = _by_id(await client.query_synapses(min_q=0.0))[synapse_id]
        assert get_json_dict(row, "action_data") == {}
        ref = get_str(row, "action_data_ref")
        assert ref
        assert get_str(row, "content_hash") == content_hash_of(big_blob)

        read = await client.read_blackboard(ids=[ref], tenant_id="tenant-a")
        records = get_dict_list(read, "records")
        assert get_json_value(records[0], "content") == big_blob


@pytest.mark.asyncio
async def test_synapse_rpc_disabled_returns_failed_precondition(
    brain_grpc_addr: str,
    memory_token: ContextToken,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    from contextunity.brain.core.config import get_core_config

    brain_config = get_core_config()
    monkeypatch.setattr(brain_config.synapses, "enabled", False)

    async with _brain(brain_grpc_addr, memory_token, "tenant-a") as client:
        with pytest.raises(PlatformServiceError) as exc:
            await client.record_synapse(agent_id="agent-1", action_type="x")
    assert "BRAIN_SYNAPSES_DISABLED" in str(exc.value)
    assert "FAILED_PRECONDITION" in str(exc.value)
    assert get_str(exc.value.details, "upstream_service") == "Brain"
    assert get_str(exc.value.details, "upstream_rpc") == "RecordSynapse"
