"""Behavior-preserving SynapsesPostgresParity storage parity cases."""

from __future__ import annotations

import pytest


class SynapsesPostgresParityMixin:
    """Same Synapse contract against live Postgres (BRAIN_TEST_DSN)."""

    @pytest.mark.asyncio
    async def test_record_query_update_round_trip(self, postgres_store):
        import uuid

        tenant = f"synapse-parity-{uuid.uuid4().hex[:8]}"
        recorded = await postgres_store.record_synapse(
            tenant_id=tenant,
            agent_id="agent-1",
            action_type="tool_call",
            q_action=0.8,
        )
        assert recorded["q_composite"] is not None

        results = await postgres_store.query_synapses(tenant_id=tenant, min_q=0.0)
        assert len(results) == 1
        assert results[0]["id"] == recorded["id"]

        updated = await postgres_store.update_synapse_q(
            tenant_id=tenant, synapse_id=recorded["id"], q_action=0.95
        )
        assert updated is not None
        assert updated["q_action"] == 0.95

    @pytest.mark.asyncio
    async def test_tenant_isolation(self, postgres_store):
        import uuid

        tenant_a = f"synapse-a-{uuid.uuid4().hex[:8]}"
        tenant_b = f"synapse-b-{uuid.uuid4().hex[:8]}"
        await postgres_store.record_synapse(tenant_id=tenant_a, agent_id="a", action_type="x")

        results = await postgres_store.query_synapses(tenant_id=tenant_b, min_q=0.0)
        assert results == []

    @pytest.mark.asyncio
    async def test_update_q_wrong_tenant_returns_none(self, postgres_store):
        """Same None-not-raise shape as SQLite's test_update_q_wrong_tenant_returns_none."""
        import uuid

        tenant = f"synapse-wrongtenant-{uuid.uuid4().hex[:8]}"
        other_tenant = f"synapse-wrongtenant-other-{uuid.uuid4().hex[:8]}"
        recorded = await postgres_store.record_synapse(
            tenant_id=tenant, agent_id="a", action_type="x"
        )

        result = await postgres_store.update_synapse_q(
            tenant_id=other_tenant, synapse_id=recorded["id"], q_action=0.9
        )
        assert result is None

    @pytest.mark.asyncio
    async def test_update_q_unknown_id_returns_none(self, postgres_store):
        """Same None-not-raise shape as SQLite's test_update_q_unknown_id_returns_none."""
        import uuid

        result = await postgres_store.update_synapse_q(
            tenant_id=f"synapse-unknown-{uuid.uuid4().hex[:8]}",
            synapse_id="00000000-0000-0000-0000-000000000000",
            q_action=0.9,
        )
        assert result is None

    @pytest.mark.asyncio
    async def test_generated_q_composite_matches_python_formula(self, postgres_store):
        import uuid

        from contextunity.brain.reward_constants import q_composite

        tenant = f"synapse-formula-{uuid.uuid4().hex[:8]}"
        recorded = await postgres_store.record_synapse(
            tenant_id=tenant,
            agent_id="a",
            action_type="x",
            q_action=0.8,
            q_hypothesis=0.6,
            q_relevance=0.4,
        )
        assert recorded["q_composite"] == q_composite(0.8, 0.6, 0.4)

    @pytest.mark.asyncio
    async def test_update_q_idempotency_key_applies_once_on_replay(self, postgres_store):
        """Same replay-safety proof against the real atomic-SQL idempotency
        path (not just the SQLite read-then-write path)."""
        import uuid

        tenant = f"synapse-idempotent-{uuid.uuid4().hex[:8]}"
        recorded = await postgres_store.record_synapse(
            tenant_id=tenant, agent_id="a", action_type="x", q_action=0.5
        )

        first = await postgres_store.update_synapse_q(
            tenant_id=tenant, synapse_id=recorded["id"], q_action=0.9, idempotency_key="event-1"
        )
        assert first is not None
        assert first["q_action"] == 0.9

        replay = await postgres_store.update_synapse_q(
            tenant_id=tenant, synapse_id=recorded["id"], q_action=0.1, idempotency_key="event-1"
        )
        assert replay is not None
        assert replay["q_action"] == 0.9  # unchanged — the 0.1 in the replay never applied

    @pytest.mark.asyncio
    async def test_update_q_unknown_id_with_idempotency_key_returns_none(self, postgres_store):
        result = await postgres_store.update_synapse_q(
            tenant_id="synapse-idempotent-missing",
            synapse_id="00000000-0000-0000-0000-000000000000",
            q_action=0.9,
            idempotency_key="event-1",
        )
        assert result is None

    @pytest.mark.asyncio
    async def test_reward_policy_composes_with_update_synapse_q(self, postgres_store):
        """Same end-to-end reward_policy + update_synapse_q composition proof
        as SQLite's test_reward_policy_composes_with_update_synapse_q, against
        the real atomic-SQL update path."""
        import uuid

        from contextunity.brain.reward_policy import (
            apply_node_execution_reward,
            is_trainable_tenant,
        )

        tenant = f"synapse-reward-{uuid.uuid4().hex[:8]}"
        assert is_trainable_tenant(tenant)

        recorded = await postgres_store.record_synapse(
            tenant_id=tenant, agent_id="agent-1", action_type="tool_call", node_role="worker"
        )
        current_q = {
            "q_action": recorded["q_action"],
            "q_hypothesis": recorded["q_hypothesis"],
            "q_relevance": recorded["q_relevance"],
        }
        new_q = apply_node_execution_reward(node_role="worker", current_q=current_q, success=True)
        assert new_q == {"q_action": pytest.approx(0.505)}

        updated = await postgres_store.update_synapse_q(
            tenant_id=tenant,
            synapse_id=recorded["id"],
            q_action=new_q["q_action"],
            metadata_patch={"reward_source": "node_execution", "reward_success": True},
            idempotency_key="node-exec-run-1",
        )
        assert updated is not None
        assert updated["q_action"] == pytest.approx(0.505)

        results = await postgres_store.query_synapses(tenant_id=tenant, min_q=0.0)
        assert results[0]["metadata"]["reward_source"] == "node_execution"
        assert results[0]["metadata"]["reward_success"] is True
