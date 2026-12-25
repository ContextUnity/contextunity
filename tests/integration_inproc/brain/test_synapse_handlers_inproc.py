"""BrainSynapse public RPC contract through authenticated in-process gRPC."""

from __future__ import annotations

import grpc
import pytest
from contextunity.brain.core.config.main import SynapsesConfig
from contextunity.core import ContextUnit, contextunit_pb2
from contextunity.core.exceptions import PlatformServiceError
from contextunity.core.permissions import Permissions
from contextunity.core.sdk.payload import get_str

from tests.integration_inproc.brain.harness import BrainHarness

pytestmark = [pytest.mark.integration, pytest.mark.inproc]


async def test_synapse_rpc_preserves_auth_payload_pagination_and_storage() -> None:
    async with BrainHarness(synapses=SynapsesConfig(enabled=True)) as harness:
        async with harness.client(role="memory", user_id=None) as client:
            first = await client.record_synapse(agent_id="agent-1", action_type="tool_call", q_action=0.8)
            second = await client.record_synapse(agent_id="agent-2", action_type="tool_call", q_action=0.9)
            page = await client.query_synapses(min_q=0.0, limit=1)
            updated = await client.update_synapse_q(
                synapse_id=get_str(first, "id"),
                q_action=0.95,
                review_id="review-1",
                metadata={"reviewed": True},
            )

            with pytest.raises(PlatformServiceError, match="PERMISSION_DENIED"):
                await client.record_synapse(tenant_id="tenant-b", agent_id="spoofed", action_type="tool_call")

        writer = harness.token(permissions=(Permissions.MEMORY_WRITE,), user_id=None)
        async with harness.stub() as stub:
            with pytest.raises(grpc.aio.AioRpcError) as error:
                await stub.RecordSynapse(
                    ContextUnit(payload={}).to_protobuf(contextunit_pb2), metadata=harness.metadata(writer)
                )

        assert error.value.code() is grpc.StatusCode.INVALID_ARGUMENT
        assert get_str(page[0], "id") == get_str(second, "id")
        assert get_str(updated, "id") == get_str(first, "id")
        assert updated["q_action"] == 0.95
        rows = await harness.storage.query_synapses(tenant_id="tenant-a", min_q=0.0)
        assert [row["agent_id"] for row in rows] == ["agent-1", "agent-2"]
        assert rows[0]["metadata"] == {"reviewed": True, "processed_reward_events": ["review-1"]}
        assert await harness.storage.query_synapses(tenant_id="tenant-b", min_q=0.0) == []
