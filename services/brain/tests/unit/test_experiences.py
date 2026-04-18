"""RED phase: Tests for agent_experiences schema, payloads, and reward constants.

Tests define the contract for the experience memory system
before implementation exists.
"""

from __future__ import annotations

# ── Schema DDL Tests ────────────────────────────────────────────────


class TestExperiencesSchema:
    """Test that _experiences_schema() produces correct DDL."""

    def test_table_exists_in_schema(self):
        from contextunity.brain.storage.postgres.schema import _experiences_schema

        stmts = _experiences_schema(1536)
        all_sql = " ".join(stmts)
        assert "agent_experiences" in all_sql

    def test_table_has_q_value_columns(self):
        from contextunity.brain.storage.postgres.schema import _experiences_schema

        stmts = _experiences_schema(1536)
        create_stmt = stmts[0]
        assert "q_action" in create_stmt
        assert "q_hypothesis" in create_stmt
        assert "q_relevance" in create_stmt
        assert "q_composite" in create_stmt

    def test_table_has_node_role_check(self):
        from contextunity.brain.storage.postgres.schema import _experiences_schema

        stmts = _experiences_schema(1536)
        create_stmt = stmts[0]
        assert "planner" in create_stmt
        assert "worker" in create_stmt
        assert "terminal" in create_stmt
        assert "router" in create_stmt

    def test_table_has_fault_class(self):
        from contextunity.brain.storage.postgres.schema import _experiences_schema

        stmts = _experiences_schema(1536)
        create_stmt = stmts[0]
        assert "agent_fault" in create_stmt
        assert "infra_fault" in create_stmt
        assert "upstream_fault" in create_stmt

    def test_table_has_lifecycle_status(self):
        from contextunity.brain.storage.postgres.schema import _experiences_schema

        stmts = _experiences_schema(1536)
        create_stmt = stmts[0]
        assert "active" in create_stmt
        assert "confirmed" in create_stmt
        assert "outdated" in create_stmt
        assert "contradicted" in create_stmt

    def test_table_has_embedding_column(self):
        from contextunity.brain.storage.postgres.schema import _experiences_schema

        stmts = _experiences_schema(768)
        create_stmt = stmts[0]
        assert "VECTOR(768)" in create_stmt

    def test_table_has_scope_path_ltree(self):
        from contextunity.brain.storage.postgres.schema import _experiences_schema

        stmts = _experiences_schema(1536)
        create_stmt = stmts[0]
        assert "scope_path" in create_stmt
        assert "LTREE" in create_stmt

    def test_indexes_created(self):
        from contextunity.brain.storage.postgres.schema import _experiences_schema

        stmts = _experiences_schema(1536)
        index_sql = " ".join(stmts[1:])
        assert "experiences_q_composite_idx" in index_sql
        assert "experiences_scope_gist" in index_sql
        assert "experiences_agent_idx" in index_sql
        assert "experiences_run_idx" in index_sql
        assert "experiences_status_idx" in index_sql

    def test_included_in_build_schema_sql(self):
        from contextunity.brain.storage.postgres.schema import build_schema_sql

        all_stmts = build_schema_sql(vector_dim=1536)
        all_sql = " ".join(all_stmts)
        assert "agent_experiences" in all_sql


class TestExperiencesRLS:
    """Test that agent_experiences is included in RLS policies."""

    def test_experiences_in_rls_tenant_tables(self):
        from contextunity.brain.storage.postgres.schema import build_rls_sql

        rls_stmts = build_rls_sql()
        rls_sql = " ".join(rls_stmts)
        assert "agent_experiences" in rls_sql


# ── Payload Tests ───────────────────────────────────────────────────


class TestExperiencePayloads:
    """Test payload model validation."""

    def test_record_experience_payload(self):
        from contextunity.brain.payloads import RecordExperiencePayload

        p = RecordExperiencePayload(
            tenant_id="test",
            agent_id="classifier",
            action_type="llm_prompt",
            action_data={"prompt": "classify this"},
        )
        assert p.tenant_id == "test"
        assert p.node_role == "worker"  # default
        assert p.q_action == 0.5  # initial neutral

    def test_record_experience_with_graph_context(self):
        from contextunity.brain.payloads import RecordExperiencePayload

        p = RecordExperiencePayload(
            tenant_id="test",
            agent_id="planner",
            action_type="plan",
            action_data={"strategy": "A"},
            graph_name="commerce_enricher",
            graph_run_id="run-abc",
            node_role="planner",
        )
        assert p.graph_name == "commerce_enricher"
        assert p.node_role == "planner"

    def test_query_experiences_payload(self):
        from contextunity.brain.payloads import QueryExperiencesPayload

        p = QueryExperiencesPayload(
            tenant_id="test",
            action_type="tool_call",
            min_q=0.7,
            limit=5,
        )
        assert p.min_q == 0.7
        assert p.exploration_rate == 0.1  # default

    def test_update_experience_q_payload(self):
        from contextunity.brain.payloads import UpdateExperienceQPayload

        p = UpdateExperienceQPayload(
            experience_id="uuid-123",
            q_action=0.8,
        )
        assert p.experience_id == "uuid-123"
        assert p.q_action == 0.8
        assert p.q_hypothesis is None  # optional


# ── Reward Constants Tests ──────────────────────────────────────────


class TestRewardConstants:
    """Test that reward constants are defined and within valid ranges."""

    def test_constants_exist(self):
        from contextunity.brain.reward_constants import (
            DISCOUNT_FACTOR,
            LEARNING_RATE,
            PENALTY_AGENT_FAULT,
            REWARD_NODE_SUCCESS,
        )

        assert REWARD_NODE_SUCCESS > 0
        assert PENALTY_AGENT_FAULT < 0
        assert 0 < DISCOUNT_FACTOR < 1
        assert 0 < LEARNING_RATE <= 1

    def test_review_constants_are_absolute(self):
        from contextunity.brain.reward_constants import (
            REVIEW_REJECTED_SET_Q,
            REVIEW_VERIFIED_SET_Q,
        )

        assert 0 <= REVIEW_VERIFIED_SET_Q <= 1
        assert 0 <= REVIEW_REJECTED_SET_Q <= 1
        assert REVIEW_VERIFIED_SET_Q > REVIEW_REJECTED_SET_Q

    def test_lifecycle_weights(self):
        from contextunity.brain.reward_constants import LIFECYCLE_WEIGHTS

        assert LIFECYCLE_WEIGHTS["confirmed"] > LIFECYCLE_WEIGHTS["active"]
        assert LIFECYCLE_WEIGHTS["active"] > LIFECYCLE_WEIGHTS["outdated"]
        assert LIFECYCLE_WEIGHTS["outdated"] > LIFECYCLE_WEIGHTS["archived"]
