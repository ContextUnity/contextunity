"""Bounded SynapsesParityMixin1 storage parity cases."""

from __future__ import annotations

import pytest
from contextunity.core.narrowing import as_float
from services.brain.tests._storage_parity_support import (
    OTHER_TENANT,
    TENANT,
    AsyncRunner,
    SqliteBrainStore,
)


class SynapsesParityMixin1:
    """BrainSynapse: record → query → update_q, over the canonical `synapses` table."""

    def test_record_returns_defaults(
        self, sqlite_store: SqliteBrainStore, run: AsyncRunner
    ) -> None:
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
        row = run(sqlite_store.query_synapses(tenant_id=TENANT, min_q=0.0))[0]
        assert row["context_summary"] is None
        assert row["client_id"] is None

    def test_q_composite_matches_formula(
        self, sqlite_store: SqliteBrainStore, run: AsyncRunner
    ) -> None:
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

    def test_q_values_clamped_on_record(
        self, sqlite_store: SqliteBrainStore, run: AsyncRunner
    ) -> None:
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

    @pytest.mark.parametrize(
        "graph_run_id",
        ("parity-run", "550e8400-e29b-41d4-a716-446655440000"),
    )
    def test_record_round_trips_through_query(
        self, sqlite_store: SqliteBrainStore, run: AsyncRunner, graph_run_id: str
    ) -> None:
        recorded = run(
            sqlite_store.record_synapse(
                tenant_id=TENANT,
                agent_id="agent-1",
                action_type="tool_call",
                action_data={"tool": "search"},
                action_data_ref="artifact://action-data",
                thought_trace_ref="artifact://thought-trace",
                content_hash="sha256:synapse-parity",
                graph_name="parity-graph",
                graph_run_id=graph_run_id,
                node_id="node-1",
                node_name="Research",
                node_role="planner",
                scope_path="parity.synapses",
                context_summary="search context",
                client_id="parity-client",
                fault_class="agent_fault",
                q_hypothesis=0.7,
                q_relevance=0.6,
                q_action=0.8,
                metadata={"phase": 2},
            )
        )
        results = run(sqlite_store.query_synapses(tenant_id=TENANT, min_q=0.0))
        assert len(results) == 1
        row = results[0]
        assert row["id"] == recorded["id"]
        assert row["agent_id"] == "agent-1"
        assert row["graph_name"] == "parity-graph"
        assert row["graph_run_id"] == graph_run_id
        assert row["node_id"] == "node-1"
        assert row["node_name"] == "Research"
        assert row["action_type"] == "tool_call"
        assert row["action_data"] == {"tool": "search"}
        assert row["action_data_ref"] == "artifact://action-data"
        assert row["context_summary"] == "search context"
        assert row["thought_trace_ref"] == "artifact://thought-trace"
        assert row["content_hash"] == "sha256:synapse-parity"
        assert row["client_id"] == "parity-client"
        assert row["node_role"] == "planner"
        assert row["fault_class"] == "agent_fault"
        assert row["status"] == "active"
        assert row["q_action"] == 0.8
        assert row["q_hypothesis"] == 0.7
        assert row["q_relevance"] == 0.6
        assert row["q_composite"] == recorded["q_composite"]
        assert row["scope_path"] == "parity.synapses"
        assert row["metadata"] == {"phase": 2}
        assert row["created_at"] == recorded["created_at"]
        assert row["updated_at"] == recorded["updated_at"]

    def test_tenant_isolation(self, sqlite_store: SqliteBrainStore, run: AsyncRunner) -> None:
        run(sqlite_store.record_synapse(tenant_id=TENANT, agent_id="agent-1", action_type="x"))
        results = run(sqlite_store.query_synapses(tenant_id=OTHER_TENANT, min_q=0.0))
        assert results == []

    def test_query_orders_by_q_composite_desc(
        self, sqlite_store: SqliteBrainStore, run: AsyncRunner
    ) -> None:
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
        composites = [as_float(row["q_composite"]) for row in results]
        assert composites == sorted(composites, reverse=True)

    def test_query_min_q_filters_low_scores(
        self, sqlite_store: SqliteBrainStore, run: AsyncRunner
    ) -> None:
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
        assert all(as_float(row["q_composite"]) >= 0.7 for row in results)
        assert len(results) == 1

    def test_query_filters_by_action_type_agent_and_node_role(
        self, sqlite_store: SqliteBrainStore, run: AsyncRunner
    ) -> None:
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

    def test_query_scope_path_matches_prefix(
        self, sqlite_store: SqliteBrainStore, run: AsyncRunner
    ) -> None:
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

    def test_query_scope_path_treats_ltree_underscore_literally(
        self, sqlite_store: SqliteBrainStore, run: AsyncRunner
    ) -> None:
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

    def test_query_default_status_excludes_archived(
        self, sqlite_store: SqliteBrainStore, run: AsyncRunner
    ) -> None:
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

    def test_query_explicit_status_overrides_default_set(
        self, sqlite_store: SqliteBrainStore, run: AsyncRunner
    ) -> None:
        run(
            sqlite_store.record_synapse(
                tenant_id=TENANT, agent_id="a", action_type="x", status="archived"
            )
        )

        results = run(sqlite_store.query_synapses(tenant_id=TENANT, status="archived", min_q=0.0))
        assert len(results) == 1
        assert results[0]["status"] == "archived"
