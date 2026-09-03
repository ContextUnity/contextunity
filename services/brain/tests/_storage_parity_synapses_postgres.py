"""Behavior-preserving SynapsesPostgresParity storage parity cases."""

from __future__ import annotations

from math import isclose

import pytest
from contextunity.core.narrowing import as_float, as_json_dict, as_str
from contextunity.core.types import JsonDict

from contextunity.brain.storage.postgres import PostgresBrainStore


class SynapsesPostgresParityMixin:
    """Same Synapse contract against live Postgres (BRAIN_TEST_DSN)."""

    @pytest.mark.asyncio
    @pytest.mark.parametrize(
        "graph_run_id",
        ("parity-run", "550e8400-e29b-41d4-a716-446655440000"),
    )
    async def test_record_query_update_round_trip(
        self, postgres_store: PostgresBrainStore, graph_run_id: str
    ) -> None:
        import uuid

        tenant = f"synapse-parity-{uuid.uuid4().hex[:8]}"
        action_data: JsonDict = {"tool": "search"}
        metadata: JsonDict = {"source": "parity"}
        recorded = await postgres_store.record_synapse(
            tenant_id=tenant,
            agent_id="agent-1",
            action_type="tool_call",
            action_data=action_data,
            action_data_ref="artifact://action-data",
            thought_trace_ref="artifact://thought-trace",
            content_hash="sha256:synapse-parity",
            graph_name="parity-graph",
            graph_run_id=graph_run_id,
            node_id="node-1",
            node_name="Research",
            scope_path="parity.synapses",
            context_summary="search context",
            client_id="parity-client",
            fault_class="agent_fault",
            q_hypothesis=0.7,
            q_relevance=0.6,
            metadata=metadata,
            q_action=0.8,
        )
        assert recorded["q_composite"] is not None

        results = await postgres_store.query_synapses(tenant_id=tenant, min_q=0.0)
        assert len(results) == 1
        assert results[0]["id"] == recorded["id"]
        assert results[0]["agent_id"] == "agent-1"
        assert results[0]["graph_name"] == "parity-graph"
        assert results[0]["graph_run_id"] == graph_run_id
        assert results[0]["node_id"] == "node-1"
        assert results[0]["node_name"] == "Research"
        assert results[0]["action_type"] == "tool_call"
        assert results[0]["action_data"] == {"tool": "search"}
        assert results[0]["action_data_ref"] == "artifact://action-data"
        assert results[0]["context_summary"] == "search context"
        assert results[0]["thought_trace_ref"] == "artifact://thought-trace"
        assert results[0]["content_hash"] == "sha256:synapse-parity"
        assert results[0]["client_id"] == "parity-client"
        assert results[0]["node_role"] == "worker"
        assert results[0]["fault_class"] == "agent_fault"
        assert results[0]["status"] == "active"
        assert results[0]["q_action"] == 0.8
        assert results[0]["q_hypothesis"] == 0.7
        assert results[0]["q_relevance"] == 0.6
        assert results[0]["q_composite"] == recorded["q_composite"]
        assert results[0]["scope_path"] == "parity.synapses"
        assert results[0]["metadata"] == {"source": "parity"}
        assert results[0]["created_at"] == recorded["created_at"]
        assert results[0]["updated_at"] == recorded["updated_at"]

        updated = await postgres_store.update_synapse_q(
            tenant_id=tenant,
            synapse_id=as_str(recorded["id"]),
            q_action=0.95,
            metadata_patch={"merged": True},
        )
        assert updated is not None
        assert updated["q_action"] == 0.95
        merged = await postgres_store.query_synapses(tenant_id=tenant, min_q=0.0)
        assert merged[0]["metadata"] == {"source": "parity", "merged": True}

    @pytest.mark.asyncio
    async def test_query_returns_null_for_unset_optional_fields(
        self, postgres_store: PostgresBrainStore
    ) -> None:
        import uuid

        tenant = f"synapse-defaults-{uuid.uuid4().hex[:8]}"
        await postgres_store.record_synapse(
            tenant_id=tenant,
            agent_id="agent-1",
            action_type="tool_call",
        )

        row = (await postgres_store.query_synapses(tenant_id=tenant, min_q=0.0))[0]
        assert row["context_summary"] is None
        assert row["client_id"] is None

    @pytest.mark.asyncio
    async def test_update_q_metadata_patch_without_key_does_not_create_event_ledger(
        self, postgres_store: PostgresBrainStore
    ) -> None:
        """An ordinary metadata patch must not fabricate reward-event state."""
        import uuid

        tenant = f"synapse-metadata-{uuid.uuid4().hex[:8]}"
        recorded = await postgres_store.record_synapse(
            tenant_id=tenant,
            agent_id="a",
            action_type="x",
            metadata={"existing": "keep"},
        )

        updated = await postgres_store.update_synapse_q(
            tenant_id=tenant,
            synapse_id=as_str(recorded["id"]),
            metadata_patch={"reviewed_by": "admin"},
        )

        assert updated is not None
        metadata = as_json_dict(
            (await postgres_store.query_synapses(tenant_id=tenant, min_q=0.0))[0]["metadata"]
        )
        assert metadata == {"existing": "keep", "reviewed_by": "admin"}
        assert "processed_reward_events" not in metadata

    @pytest.mark.asyncio
    async def test_tenant_isolation(self, postgres_store: PostgresBrainStore) -> None:
        import uuid

        tenant_a = f"synapse-a-{uuid.uuid4().hex[:8]}"
        tenant_b = f"synapse-b-{uuid.uuid4().hex[:8]}"
        await postgres_store.record_synapse(tenant_id=tenant_a, agent_id="a", action_type="x")

        results = await postgres_store.query_synapses(tenant_id=tenant_b, min_q=0.0)
        assert results == []

    @pytest.mark.asyncio
    async def test_update_q_wrong_tenant_returns_none(
        self, postgres_store: PostgresBrainStore
    ) -> None:
        """Same None-not-raise shape as SQLite's test_update_q_wrong_tenant_returns_none."""
        import uuid

        tenant = f"synapse-wrongtenant-{uuid.uuid4().hex[:8]}"
        other_tenant = f"synapse-wrongtenant-other-{uuid.uuid4().hex[:8]}"
        recorded = await postgres_store.record_synapse(
            tenant_id=tenant, agent_id="a", action_type="x"
        )

        result = await postgres_store.update_synapse_q(
            tenant_id=other_tenant, synapse_id=as_str(recorded["id"]), q_action=0.9
        )
        assert result is None

    @pytest.mark.asyncio
    async def test_update_q_unknown_id_returns_none(
        self, postgres_store: PostgresBrainStore
    ) -> None:
        """Same None-not-raise shape as SQLite's test_update_q_unknown_id_returns_none."""
        import uuid

        result = await postgres_store.update_synapse_q(
            tenant_id=f"synapse-unknown-{uuid.uuid4().hex[:8]}",
            synapse_id="00000000-0000-0000-0000-000000000000",
            q_action=0.9,
        )
        assert result is None

    @pytest.mark.asyncio
    async def test_generated_q_composite_matches_python_formula(
        self, postgres_store: PostgresBrainStore
    ) -> None:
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
    async def test_update_q_idempotency_key_applies_once_on_replay(
        self, postgres_store: PostgresBrainStore
    ) -> None:
        """Same replay-safety proof against the real atomic-SQL idempotency
        path (not just the SQLite read-then-write path)."""
        import uuid

        tenant = f"synapse-idempotent-{uuid.uuid4().hex[:8]}"
        recorded = await postgres_store.record_synapse(
            tenant_id=tenant, agent_id="a", action_type="x", q_action=0.5
        )

        first = await postgres_store.update_synapse_q(
            tenant_id=tenant,
            synapse_id=as_str(recorded["id"]),
            q_action=0.9,
            idempotency_key="event-1",
        )
        assert first is not None
        assert first["q_action"] == 0.9

        replay = await postgres_store.update_synapse_q(
            tenant_id=tenant,
            synapse_id=as_str(recorded["id"]),
            q_action=0.1,
            idempotency_key="event-1",
        )
        assert replay is not None
        assert replay["q_action"] == 0.9  # unchanged — the 0.1 in the replay never applied

    @pytest.mark.asyncio
    async def test_update_q_unknown_id_with_idempotency_key_returns_none(
        self, postgres_store: PostgresBrainStore
    ) -> None:
        result = await postgres_store.update_synapse_q(
            tenant_id="synapse-idempotent-missing",
            synapse_id="00000000-0000-0000-0000-000000000000",
            q_action=0.9,
            idempotency_key="event-1",
        )
        assert result is None

    @pytest.mark.asyncio
    async def test_reward_policy_composes_with_update_synapse_q(
        self, postgres_store: PostgresBrainStore
    ) -> None:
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
        current_q: dict[str, float] = {
            "q_action": as_float(recorded["q_action"]),
            "q_hypothesis": as_float(recorded["q_hypothesis"]),
            "q_relevance": as_float(recorded["q_relevance"]),
        }
        new_q = apply_node_execution_reward(node_role="worker", current_q=current_q, success=True)
        assert isclose(as_float(new_q["q_action"]), 0.505)

        updated = await postgres_store.update_synapse_q(
            tenant_id=tenant,
            synapse_id=as_str(recorded["id"]),
            q_action=as_float(new_q["q_action"]),
            metadata_patch={"reward_source": "node_execution", "reward_success": True},
            idempotency_key="node-exec-run-1",
        )
        assert updated is not None
        assert isclose(as_float(updated["q_action"]), 0.505)

        results = await postgres_store.query_synapses(tenant_id=tenant, min_q=0.0)
        metadata = as_json_dict(results[0]["metadata"])
        assert metadata["reward_source"] == "node_execution"
        assert metadata["reward_success"] is True
