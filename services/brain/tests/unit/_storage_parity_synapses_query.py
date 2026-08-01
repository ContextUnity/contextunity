"""Bounded SynapsesParityMixin1 storage parity cases."""

from __future__ import annotations

from ._storage_parity_support import (
    OTHER_TENANT,
    TENANT,
)


class SynapsesParityMixin1:
    """BrainSynapse: record → query → update_q, over the canonical `synapses` table."""

    def test_record_returns_defaults(self, sqlite_store, run):
        result = run(
            sqlite_store.record_synapse(
                tenant_id=TENANT,
                agent_id="agent-1",
                action_type="tool_call",
            )
        )
        assert "id" in result
        assert result["q_action"] == 0.5
        assert result["q_hypothesis"] == 0.5
        assert result["q_relevance"] == 0.5
        assert result["q_composite"] == 0.5
        assert result["status"] == "active"
        assert result["node_role"] == "worker"

    def test_q_composite_matches_formula(self, sqlite_store, run):
        from contextunity.brain.reward_constants import q_composite

        result = run(
            sqlite_store.record_synapse(
                tenant_id=TENANT,
                agent_id="agent-1",
                action_type="tool_call",
                q_action=0.9,
                q_hypothesis=0.7,
                q_relevance=0.3,
            )
        )
        expected = q_composite(0.9, 0.7, 0.3)
        assert result["q_composite"] == expected

    def test_q_values_clamped_on_record(self, sqlite_store, run):
        result = run(
            sqlite_store.record_synapse(
                tenant_id=TENANT,
                agent_id="agent-1",
                action_type="tool_call",
                q_action=1.5,
                q_hypothesis=-0.2,
            )
        )
        assert result["q_action"] == 1.0
        assert result["q_hypothesis"] == 0.0

    def test_record_round_trips_through_query(self, sqlite_store, run):
        recorded = run(
            sqlite_store.record_synapse(
                tenant_id=TENANT,
                agent_id="agent-1",
                action_type="tool_call",
                action_data={"tool": "search"},
                node_role="planner",
                q_action=0.8,
                metadata={"phase": 2},
            )
        )
        results = run(sqlite_store.query_synapses(tenant_id=TENANT, min_q=0.0))
        assert len(results) == 1
        row = results[0]
        assert row["id"] == recorded["id"]
        assert row["action_data"] == {"tool": "search"}
        assert row["node_role"] == "planner"
        assert row["metadata"] == {"phase": 2}

    def test_tenant_isolation(self, sqlite_store, run):
        run(sqlite_store.record_synapse(tenant_id=TENANT, agent_id="agent-1", action_type="x"))
        results = run(sqlite_store.query_synapses(tenant_id=OTHER_TENANT, min_q=0.0))
        assert results == []

    def test_query_orders_by_q_composite_desc(self, sqlite_store, run):
        run(
            sqlite_store.record_synapse(
                tenant_id=TENANT, agent_id="a", action_type="x", q_action=0.2
            )
        )
        run(
            sqlite_store.record_synapse(
                tenant_id=TENANT, agent_id="a", action_type="x", q_action=0.9
            )
        )
        run(
            sqlite_store.record_synapse(
                tenant_id=TENANT, agent_id="a", action_type="x", q_action=0.6
            )
        )

        results = run(sqlite_store.query_synapses(tenant_id=TENANT, min_q=0.0))
        composites = [r["q_composite"] for r in results]
        assert composites == sorted(composites, reverse=True)

    def test_query_min_q_filters_low_scores(self, sqlite_store, run):
        run(
            sqlite_store.record_synapse(
                tenant_id=TENANT, agent_id="a", action_type="x", q_action=0.1
            )
        )
        run(
            sqlite_store.record_synapse(
                tenant_id=TENANT, agent_id="a", action_type="x", q_action=0.9
            )
        )

        results = run(sqlite_store.query_synapses(tenant_id=TENANT, min_q=0.7))
        assert all(r["q_composite"] >= 0.7 for r in results)
        assert len(results) == 1

    def test_query_filters_by_action_type_agent_and_node_role(self, sqlite_store, run):
        run(
            sqlite_store.record_synapse(
                tenant_id=TENANT, agent_id="agent-a", action_type="plan", node_role="planner"
            )
        )
        run(
            sqlite_store.record_synapse(
                tenant_id=TENANT, agent_id="agent-b", action_type="tool_call", node_role="worker"
            )
        )

        results = run(
            sqlite_store.query_synapses(
                tenant_id=TENANT,
                action_type="plan",
                agent_id="agent-a",
                node_role="planner",
                min_q=0.0,
            )
        )
        assert len(results) == 1
        assert results[0]["action_type"] == "plan"

    def test_query_scope_path_matches_prefix(self, sqlite_store, run):
        run(
            sqlite_store.record_synapse(
                tenant_id=TENANT, agent_id="a", action_type="x", scope_path="acme.session1.step1"
            )
        )
        run(
            sqlite_store.record_synapse(
                tenant_id=TENANT, agent_id="a", action_type="x", scope_path="acme.session2"
            )
        )

        results = run(
            sqlite_store.query_synapses(tenant_id=TENANT, scope_path="acme.session1", min_q=0.0)
        )
        assert len(results) == 1
        assert results[0]["scope_path"] == "acme.session1.step1"

    def test_query_scope_path_treats_ltree_underscore_literally(self, sqlite_store, run):
        run(
            sqlite_store.record_synapse(
                tenant_id=TENANT, agent_id="a", action_type="x", scope_path="acme.a_b.step"
            )
        )
        run(
            sqlite_store.record_synapse(
                tenant_id=TENANT, agent_id="a", action_type="x", scope_path="acme.axb.step"
            )
        )

        results = run(
            sqlite_store.query_synapses(tenant_id=TENANT, scope_path="acme.a_b", min_q=0.0)
        )

        assert len(results) == 1
        assert results[0]["scope_path"] == "acme.a_b.step"

    def test_query_default_status_excludes_archived(self, sqlite_store, run):
        run(
            sqlite_store.record_synapse(
                tenant_id=TENANT, agent_id="a", action_type="x", status="active"
            )
        )
        run(
            sqlite_store.record_synapse(
                tenant_id=TENANT, agent_id="a", action_type="x", status="archived"
            )
        )

        results = run(sqlite_store.query_synapses(tenant_id=TENANT, min_q=0.0))
        assert len(results) == 1
        assert results[0]["status"] == "active"

    def test_query_explicit_status_overrides_default_set(self, sqlite_store, run):
        run(
            sqlite_store.record_synapse(
                tenant_id=TENANT, agent_id="a", action_type="x", status="archived"
            )
        )

        results = run(sqlite_store.query_synapses(tenant_id=TENANT, status="archived", min_q=0.0))
        assert len(results) == 1
        assert results[0]["status"] == "archived"
