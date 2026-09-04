"""SDK-level BrainClient parity across SQLite and live Postgres via grpc.aio."""

from __future__ import annotations

import uuid

import pytest
from contextunity.brain.reward_constants import q_composite
from contextunity.core.exceptions import PlatformServiceError
from contextunity.core.passbyref import DEFAULT_PASSBYREF_THRESHOLD_BYTES, maybe_pass_by_ref
from contextunity.core.sdk import BrainClient
from contextunity.core.sdk.contextunit import ContextUnit
from contextunity.core.sdk.payload import get_float, get_str
from contextunity.core.tokens import TokenBuilder
from contextunity.core.types import JsonValue

pytestmark = pytest.mark.inproc


async def _assert_sdk_parity_scenario(brain_addr: str, token_builder: TokenBuilder, tenant: str) -> None:
    user_ctx: dict[str, JsonValue] = {}
    token = token_builder.mint_root(
        user_ctx=user_ctx,
        permissions=("memory:read", "memory:write"),
        allowed_tenants=(tenant,),
        ttl_s=3600.0,
    )
    async with BrainClient(host=brain_addr, token=token, tenant_id=tenant) as client:
        large_payload: dict[str, object] = {"data": "z" * (DEFAULT_PASSBYREF_THRESHOLD_BYTES + 500)}
        unit = ContextUnit(payload=large_payload)
        ref_unit = await maybe_pass_by_ref(unit, tenant_id=tenant, scope_path="sdk.parity.step1", brain_client=client)
        assert set(ref_unit.payload.keys()) == {
            "memory_ref",
            "ref_kind",
            "content_hash",
            "expires_at",
            "origin_tenant_id",
        }
        assert get_str(ref_unit.payload, "ref_kind") == "blackboard"
        assert get_str(ref_unit.payload, "origin_tenant_id") == tenant

        recorded = await client.record_synapse(
            agent_id="agent-1",
            action_type="tool_call",
            q_action=0.8,
            q_hypothesis=0.6,
            q_relevance=0.4,
        )
        assert get_float(recorded, "q_composite") == q_composite(0.8, 0.6, 0.4)

        results = await client.query_synapses(tenant_id=tenant, min_q=0.0)
        synapse_id = get_str(recorded, "id")
        assert any(get_str(row, "id") == synapse_id for row in results)

        with pytest.raises(PlatformServiceError, match="not found"):
            await client.update_synapse_q(
                synapse_id="00000000-0000-0000-0000-000000000000",
                q_action=0.9,
                event_id="evt-sdk-parity-missing",
            )


@pytest.mark.asyncio
async def test_sdk_parity_local(brain_grpc_addr: str, token_builder: TokenBuilder) -> None:
    await _assert_sdk_parity_scenario(brain_grpc_addr, token_builder, "sdk-parity-local")


@pytest.mark.asyncio
async def test_sdk_parity_postgres(brain_grpc_addr_postgres: str, token_builder: TokenBuilder) -> None:
    tenant = f"sdk-parity-pg-{uuid.uuid4().hex[:8]}"
    await _assert_sdk_parity_scenario(brain_grpc_addr_postgres, token_builder, tenant)
