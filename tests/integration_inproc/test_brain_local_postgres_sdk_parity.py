"""SDK-level parity: the identical BrainClient call sequence runs against a
local (SQLite-backed, in-proc) Brain server and a live Postgres-backed one —
proving "same public SDK and same typed errors" end-to-end through the real
gRPC/SDK path, not just that each backend's storage methods behave the same
when called directly (that's what test_storage_parity.py already proves).
"""

from __future__ import annotations

import uuid

import pytest
from contextunity.brain.reward_constants import q_composite
from contextunity.core.exceptions import PlatformServiceError
from contextunity.core.passbyref import DEFAULT_PASSBYREF_THRESHOLD_BYTES, maybe_pass_by_ref
from contextunity.core.sdk.contextunit import ContextUnit

pytestmark = pytest.mark.inproc


async def _assert_sdk_parity_scenario(brain_addr: str, token_builder, tenant: str) -> None:
    from contextunity.core.sdk import BrainClient

    token = token_builder.mint_root(
        user_ctx={},
        permissions=("memory:read", "memory:write"),
        allowed_tenants=(tenant,),
        ttl_s=3600.0,
    )
    client = BrainClient(host=brain_addr, token=token, tenant_id=tenant)

    try:
        # 1. PassByRef envelope shape must be identical regardless of backend
        # — the envelope is built client-side from write_blackboard()'s
        # response, so any backend-specific field drift would surface here.
        large_payload = {"data": "z" * (DEFAULT_PASSBYREF_THRESHOLD_BYTES + 500)}
        unit = ContextUnit(payload=large_payload)
        ref_unit = await maybe_pass_by_ref(unit, tenant_id=tenant, scope_path="sdk.parity.step1", brain_client=client)
        assert set(ref_unit.payload.keys()) == {
            "memory_ref",
            "ref_kind",
            "content_hash",
            "expires_at",
            "origin_tenant_id",
        }
        assert ref_unit.payload["ref_kind"] == "blackboard"
        assert ref_unit.payload["origin_tenant_id"] == tenant

        # 2. Synapse record/query round trip + Q-composite formula match.
        recorded = await client.record_synapse(
            agent_id="agent-1",
            action_type="tool_call",
            q_action=0.8,
            q_hypothesis=0.6,
            q_relevance=0.4,
        )
        assert recorded["q_composite"] == q_composite(0.8, 0.6, 0.4)

        results = await client.query_synapses(tenant_id=tenant, min_q=0.0)
        assert any(row["id"] == recorded["id"] for row in results)

        # 3. Typed-error parity: an unknown synapse id must fail the same way
        # through the full gRPC/SDK path on both backends (BrainValidationError
        # -> INVALID_ARGUMENT status -> PlatformServiceError client-side).
        with pytest.raises(PlatformServiceError, match="not found"):
            await client.update_synapse_q(
                synapse_id="00000000-0000-0000-0000-000000000000",
                q_action=0.9,
                event_id="evt-sdk-parity-missing",
            )
    finally:
        await client.channel.close()


@pytest.mark.asyncio
async def test_sdk_parity_local(brain_grpc_addr: str, token_builder):
    await _assert_sdk_parity_scenario(brain_grpc_addr, token_builder, "sdk-parity-local")


@pytest.mark.asyncio
async def test_sdk_parity_postgres(brain_grpc_addr_postgres: str, token_builder):
    tenant = f"sdk-parity-pg-{uuid.uuid4().hex[:8]}"
    await _assert_sdk_parity_scenario(brain_grpc_addr_postgres, token_builder, tenant)
