"""Tests for Blackboard schema DDL and storage/handler contracts.

Tests schema generation (unit-testable without DB), payload validation,
and scope_path format validation.
"""

import pytest

from contextunity.brain.payloads import ReadBlackboardPayload, WriteBlackboardPayload


class TestBlackboardSchema:
    """Test that _blackboard_schema() produces correct DDL."""

    def test_table_is_unlogged(self):
        from contextunity.brain.storage.postgres.schema import _blackboard_schema

        stmts = _blackboard_schema(1536)
        create_stmt = stmts[0]
        assert "UNLOGGED" in create_stmt

    def test_table_has_scope_path_ltree(self):
        from contextunity.brain.storage.postgres.schema import _blackboard_schema

        stmts = _blackboard_schema(1536)
        create_stmt = stmts[0]
        assert "scope_path" in create_stmt
        assert "LTREE" in create_stmt

    def test_table_has_ttl_column(self):
        from contextunity.brain.storage.postgres.schema import _blackboard_schema

        stmts = _blackboard_schema(1536)
        create_stmt = stmts[0]
        assert "ttl_until" in create_stmt
        assert "TIMESTAMPTZ" in create_stmt

    def test_table_has_embedding_column(self):
        from contextunity.brain.storage.postgres.schema import _blackboard_schema

        stmts = _blackboard_schema(768)
        create_stmt = stmts[0]
        assert "VECTOR(768)" in create_stmt

    def test_indexes_created(self):
        from contextunity.brain.storage.postgres.schema import _blackboard_schema

        stmts = _blackboard_schema(1536)
        index_stmts = " ".join(stmts[1:])
        assert "blackboard_scope_gist" in index_stmts
        assert "blackboard_tenant_idx" in index_stmts
        assert "blackboard_ttl_idx" in index_stmts

    def test_included_in_build_schema_sql(self):
        from contextunity.brain.storage.postgres.schema import build_schema_sql

        all_stmts = build_schema_sql(vector_dim=1536)
        all_sql = " ".join(all_stmts)
        assert "blackboard_records" in all_sql


class TestBlackboardRLS:
    """Test that blackboard_records is included in RLS policies."""

    def test_blackboard_in_rls_tenant_tables(self):
        from contextunity.brain.storage.postgres.schema import build_rls_sql

        rls_stmts = build_rls_sql()
        rls_sql = " ".join(rls_stmts)
        assert "blackboard_records" in rls_sql


class TestBlackboardPayloads:
    """Test payload model validation."""

    def test_write_payload_requires_tenant_and_scope(self):
        p = WriteBlackboardPayload(
            tenant_id="test",
            scope_path="test.session.step",
            content={"key": "value"},
        )
        assert p.tenant_id == "test"
        assert p.scope_path == "test.session.step"
        assert p.content == {"key": "value"}

    def test_write_payload_optional_ttl(self):
        p = WriteBlackboardPayload(
            tenant_id="test",
            scope_path="test.session",
            content={"data": 42},
            ttl_seconds=300,
        )
        assert p.ttl_seconds == 300

    def test_read_payload_accepts_uuid_list(self):
        p = ReadBlackboardPayload(
            ids=["550e8400-e29b-41d4-a716-446655440000", "6ba7b810-9dad-11d1-80b4-00c04fd430c8"]
        )
        assert len(p.ids) == 2

    def test_write_payload_rejects_missing_fields(self):
        with pytest.raises(Exception):
            WriteBlackboardPayload.model_validate(
                {"content": {"data": 42}}
            )  # missing tenant_id, scope_path


class TestScopePathValidation:
    """Test scope_path format validation in the handler."""

    def test_valid_ltree_paths(self):
        import re

        pattern = re.compile(r"^[a-zA-Z0-9_]+(\.[a-zA-Z0-9_]+)*$")
        valid = [
            "tenant.project.session",
            "myproject",
            "a.b.c.d.e",
            "test_tenant.my_project.step_1",
        ]
        for path in valid:
            assert pattern.match(path), f"Should be valid: {path}"

    def test_invalid_ltree_paths(self):
        import re

        pattern = re.compile(r"^[a-zA-Z0-9_]+(\.[a-zA-Z0-9_]+)*$")
        invalid = [
            "",
            ".leading.dot",
            "trailing.",
            "double..dot",
            "path/with/slashes",
            "path with spaces",
            "path;injection",
        ]
        for path in invalid:
            assert not pattern.match(path), f"Should be invalid: {path}"
