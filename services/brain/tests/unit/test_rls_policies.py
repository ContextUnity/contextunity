"""Tests for Row-Level Security (RLS) policies.

Verifies:
- All tenant-scoped tables have RLS policies defined
- set_tenant_context() is fail-closed (empty tenant_id → ValueError)
- RLS policy SQL contains wildcard support for admin access
- brain_app and brain_admin roles are created
"""

from __future__ import annotations

from contextlib import asynccontextmanager
from unittest.mock import AsyncMock

import pytest

from contextunity.brain.core.exceptions import BrainStorageError, BrainValidationError

# ── RLS Schema Tests ─────────────────────────────────────────────


class TestRLSPolicies:
    """Verify RLS policy SQL generation."""

    EXPECTED_TENANT_TABLES = [
        "cells",
        "cell_edges",
        "cell_aliases",
        "conversation_records",
        "conversation_migration_receipts",
        "execution_traces",
        "blackboard",
        "synapses",
    ]

    def test_rls_policies_cover_all_tenant_tables(self):
        """Step 6.4: RLS policies cover all tenant-scoped tables."""
        from contextunity.brain.storage.postgres.schema import build_rls_sql

        stmts = build_rls_sql()
        sql_text = "\n".join(stmts)

        for table in self.EXPECTED_TENANT_TABLES:
            assert "ENABLE ROW LEVEL SECURITY" in sql_text
            assert f"{table}_tenant_isolation" in sql_text, f"Missing RLS policy for table: {table}"

    def test_rls_policies_have_wildcard_for_admin(self):
        """Admin dashboard can see all projects via wildcard '*'."""
        from contextunity.brain.storage.postgres.schema import build_rls_sql

        stmts = build_rls_sql()
        sql_text = "\n".join(stmts)

        assert "= '*'" in sql_text, "RLS policies must include wildcard '*' for admin access"

    def test_rls_creates_brain_app_role(self):
        """brain_app role (non-superuser, RLS enforced) is created."""
        from contextunity.brain.storage.postgres.schema import build_rls_sql

        stmts = build_rls_sql()
        sql_text = "\n".join(stmts)

        assert "brain_app" in sql_text
        assert "NOLOGIN" in sql_text

    def test_rls_creates_brain_admin_role(self):
        """brain_admin role (BYPASSRLS for dashboard) is created."""
        from contextunity.brain.storage.postgres.schema import build_rls_sql

        stmts = build_rls_sql()
        sql_text = "\n".join(stmts)

        assert "brain_admin" in sql_text
        assert "BYPASSRLS" in sql_text

    def test_rls_force_rls_on_all_tables(self):
        """FORCE ROW LEVEL SECURITY ensures RLS applies to table owner too."""
        from contextunity.brain.storage.postgres.schema import build_rls_sql

        stmts = build_rls_sql()
        sql_text = "\n".join(stmts)

        for table in self.EXPECTED_TENANT_TABLES:
            assert f"ALTER TABLE IF EXISTS {table} FORCE ROW LEVEL SECURITY" in sql_text, (
                f"Missing FORCE RLS for table: {table}"
            )

    def test_rls_grants_to_brain_app(self):
        """brain_app has no direct mutation authority over accepted source history."""
        from contextunity.brain.storage.postgres.schema import build_rls_sql

        stmts = build_rls_sql()
        sql_text = "\n".join(stmts)

        for table in self.EXPECTED_TENANT_TABLES:
            if table == "cells":
                assert "GRANT SELECT, INSERT, DELETE ON cells TO brain_app" in sql_text
                assert "GRANT UPDATE (cell_kind, source_type, source_ref" in sql_text
            elif table in {
                "cell_sources",
                "cell_source_revisions",
                "cell_source_revision_cells",
            }:
                continue
            else:
                assert f"GRANT SELECT, INSERT, UPDATE, DELETE ON {table} TO brain_app" in sql_text

        assert "REVOKE ALL ON cell_sources, cell_source_revisions," in sql_text
        assert "cell_source_revision_cells FROM brain_app" in sql_text
        assert "GRANT SELECT, INSERT, DELETE ON cell_source_revisions," in sql_text
        assert "cell_source_revision_cells TO brain_app" in sql_text
        assert "GRANT SELECT, INSERT ON cell_sources TO brain_app" in sql_text
        assert "state, current_revision_id, revision_number, visibility," in sql_text
        assert "cell_source_revisions_purge_delete_guard" in sql_text
        assert "app.source_purge_authorized" in sql_text

    def test_rls_keeps_brain_admin_read_only_on_lifecycle_authority(self):
        """BYPASSRLS dashboard access must not grant aggregate rewrite authority."""
        from contextunity.brain.storage.postgres.schema import build_rls_sql

        stmts = build_rls_sql()
        sql_text = "\n".join(stmts)

        for table in (
            "cell_sources",
            "cell_source_revisions",
            "cell_source_revision_cells",
        ):
            assert f"REVOKE ALL ON {table} FROM brain_admin" in sql_text
            assert f"GRANT SELECT ON {table} TO brain_admin" in sql_text
            assert f"GRANT ALL ON {table} TO brain_admin" not in sql_text

    def test_source_managed_cell_payload_has_a_storage_guard(self):
        """Active manifest Cells cannot be rewritten through generic UPDATE."""
        from contextunity.brain.storage.postgres.schema import build_schema_sql

        sql_text = "\n".join(build_schema_sql(vector_dim=768))
        assert "cells_source_managed_immutable_guard" in sql_text
        assert "source-managed Cell mutation requires lifecycle replacement" in sql_text
        for column in (
            "content",
            "content_hash",
            "source_id",
            "source_revision_id",
            "source_record_key",
            "visibility",
        ):
            assert f"NEW.{column} IS DISTINCT FROM OLD.{column}" in sql_text

    def test_rls_policy_uses_current_setting(self):
        """RLS USING clause references app.current_tenant session variable."""
        from contextunity.brain.storage.postgres.schema import build_rls_sql

        stmts = build_rls_sql()
        sql_text = "\n".join(stmts)

        assert "current_setting('app.current_tenant'" in sql_text

    def test_rls_policy_allows_admin_user_wildcard(self):
        """Admin reads set app.current_user='*' and must bypass user-level RLS."""
        from contextunity.brain.storage.postgres.schema import build_rls_sql

        stmts = build_rls_sql()
        sql_text = "\n".join(stmts)

        assert "current_setting('app.current_user', true) = '*'" in sql_text

    def test_rls_policy_with_check_clause(self):
        """RLS WITH CHECK clause prevents cross-tenant INSERT/UPDATE."""
        from contextunity.brain.storage.postgres.schema import build_rls_sql

        stmts = build_rls_sql()
        sql_text = "\n".join(stmts)

        assert "WITH CHECK" in sql_text

    def test_cells_rls_separates_visible_reads_from_owner_mutations(self):
        """Tenant/public visibility grants reads without granting writes."""
        from contextunity.brain.storage.postgres.schema import build_rls_sql

        sql_text = "\n".join(build_rls_sql())

        assert "cells_tenant_isolation_select" in sql_text
        assert "visibility IN ('tenant', 'public')" in sql_text
        assert "cells_tenant_isolation_update" in sql_text
        update_policy = sql_text.split("CREATE POLICY cells_tenant_isolation_update", maxsplit=1)[
            1
        ].split(";", maxsplit=1)[0]
        assert "visibility IN ('tenant', 'public')" in update_policy
        assert "source_revision_id IS NULL" in update_policy
        assert "source_id IS NULL" in update_policy
        assert "source_record_key IS NULL" in update_policy
        assert "JOIN cell_source_revision_cells AS current_manifest" in update_policy
        assert "current_source.current_revision_id = cells.source_revision_id" in update_policy
        assert "current_source.state = 'active'" in update_policy
        assert "WITH CHECK" in update_policy
        assert "user_id = current_setting('app.current_user', true)" in update_policy
        assert "UPDATE (user_id" not in sql_text
        assert "UPDATE (tenant_id" not in sql_text

        for operation in ("insert", "update", "delete"):
            policy = sql_text.split(
                f"CREATE POLICY cells_tenant_isolation_{operation}",
                maxsplit=1,
            )[1].split(";", maxsplit=1)[0]
            assert "user_id IS NULL" not in policy
        update_check = update_policy.split("WITH CHECK", maxsplit=1)[1]
        assert "visibility IN ('tenant', 'public')" not in update_check

    def test_cells_select_policy_does_not_expose_unowned_private_rows(self):
        from contextunity.brain.storage.postgres.schema import build_rls_sql

        sql_text = "\n".join(build_rls_sql())
        select_policy = sql_text.split("CREATE POLICY cells_tenant_isolation_select", maxsplit=1)[
            1
        ].split(";", maxsplit=1)[0]

        assert "user_id IS NULL" not in select_policy

    def test_cell_visibility_migration_matches_runtime_private_read_boundary(self):
        import importlib.util
        from pathlib import Path

        migration_path = (
            Path(__file__).resolve().parents[2]
            / "migrations"
            / "versions"
            / "0030_cell_visibility_rls.py"
        )
        spec = importlib.util.spec_from_file_location(
            "_cell_visibility_rls_policy_under_test",
            migration_path,
        )
        assert spec is not None and spec.loader is not None
        migration = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(migration)
        select_policy = (
            migration._replace_cells_rls()
            .split(
                "CREATE POLICY cells_tenant_isolation_select",
                maxsplit=1,
            )[1]
            .split(";", maxsplit=1)[0]
        )

        assert "user_id IS NULL" not in select_policy
        migration_sql = migration._replace_cells_rls()
        insert_policy = migration_sql.split(
            "CREATE POLICY cells_tenant_isolation_insert",
            maxsplit=1,
        )[1].split(";", maxsplit=1)[0]
        update_policy = migration_sql.split(
            "CREATE POLICY cells_tenant_isolation_update",
            maxsplit=1,
        )[1].split(";", maxsplit=1)[0]
        delete_policy = migration_sql.split(
            "CREATE POLICY cells_tenant_isolation_delete",
            maxsplit=1,
        )[1].split(";", maxsplit=1)[0]

        assert "visibility IN ('tenant', 'public')" not in insert_policy
        assert (
            "visibility IN ('tenant', 'public')"
            in update_policy.split(
                "WITH CHECK",
                maxsplit=1,
            )[0]
        )
        assert (
            "visibility IN ('tenant', 'public')"
            not in update_policy.split(
                "WITH CHECK",
                maxsplit=1,
            )[1]
        )
        assert "visibility IN ('tenant', 'public')" not in delete_policy

    def test_rls_statements_are_idempotent(self):
        """Running build_rls_sql() twice produces identical statements."""
        from contextunity.brain.storage.postgres.schema import build_rls_sql

        stmts1 = build_rls_sql()
        stmts2 = build_rls_sql()
        assert stmts1 == stmts2

    def test_expected_table_count(self):
        """Exactly 8 tenant-scoped tables are configured."""
        assert len(self.EXPECTED_TENANT_TABLES) == 8

    @pytest.mark.asyncio
    async def test_schema_startup_fails_closed_when_rls_installation_fails(
        self, monkeypatch
    ) -> None:
        from contextunity.brain.storage.postgres import PostgresBrainStore
        from contextunity.brain.storage.postgres.store import base

        class Cursor:
            async def execute(self, _statement: object) -> Cursor:
                return self

            async def fetchall(self) -> list[dict[str, object]]:
                return []

        class Connection:
            closed = False

            def cursor(self, *, row_factory: object) -> Cursor:
                del row_factory
                return Cursor()

            @asynccontextmanager
            async def transaction(self):
                yield

            async def set_autocommit(self, _enabled: bool) -> None:
                return None

            async def execute(self, statement: object) -> None:
                if statement == b"broken rls":
                    raise RuntimeError("rls install failed")

        connection = Connection()

        class Pool:
            @asynccontextmanager
            async def connection(self):
                yield connection

        store = PostgresBrainStore(dsn="postgresql://unused")
        monkeypatch.setattr(store, "_get_pool", AsyncMock(return_value=Pool()))
        monkeypatch.setattr(base, "build_extension_sql", lambda: [])
        monkeypatch.setattr(base, "build_preflight_rename_sql", lambda: [])
        monkeypatch.setattr(base, "build_schema_sql", lambda *, vector_dim: [])
        monkeypatch.setattr(base, "build_column_backfill_sql", lambda: [])
        monkeypatch.setattr(base, "build_rls_sql", lambda: ["broken rls"])
        monkeypatch.setattr(base, "guard_and_drop_postgres_user_facts", AsyncMock())

        with pytest.raises(RuntimeError, match="rls install failed"):
            await store.ensure_schema(allow_canonical_lifecycle_bootstrap=True)


# ── set_tenant_context Tests ─────────────────────────────────────


class TestSetTenantContext:
    """Verify fail-closed behavior for tenant context setting."""

    @pytest.mark.asyncio
    async def test_empty_tenant_id_raises_value_error(self):
        """Fail-closed: empty tenant_id → ValueError."""
        from contextunity.brain.storage.postgres.store.helpers import set_tenant_context

        mock_conn = AsyncMock()
        with pytest.raises(BrainValidationError, match="tenant_id"):
            await set_tenant_context(mock_conn, "")

    @pytest.mark.asyncio
    async def test_none_tenant_id_raises_value_error(self):
        """Fail-closed: None tenant_id → BrainValidationError."""
        from contextunity.brain.storage.postgres.store.helpers import set_tenant_context

        mock_conn = AsyncMock()
        with pytest.raises((BrainValidationError, TypeError)):
            await set_tenant_context(mock_conn, None)

    @pytest.mark.asyncio
    async def test_valid_tenant_id_sets_config(self):
        """Valid tenant_id calls SET on the connection."""
        from contextunity.brain.storage.postgres.store.helpers import set_tenant_context

        mock_conn = AsyncMock()
        await set_tenant_context(mock_conn, "project_a")

        # SET LOCAL ROLE brain_app + one combined tenant/user config statement.
        assert mock_conn.execute.call_count == 2
        call_args = str(mock_conn.execute.call_args_list)
        assert "SET LOCAL ROLE brain_app" in call_args
        assert "app.current_tenant" in call_args or "project_a" in call_args

    @pytest.mark.asyncio
    async def test_missing_brain_app_role_fails_closed(self) -> None:
        from psycopg import errors

        from contextunity.brain.storage.postgres.store.helpers import set_tenant_context

        for error_type in (errors.UndefinedObject, errors.InvalidParameterValue):
            mock_conn = AsyncMock()
            mock_conn.execute.side_effect = error_type("brain_app is missing")

            with pytest.raises(BrainStorageError, match="storage is unavailable"):
                await set_tenant_context(mock_conn, "project_a")

            assert mock_conn.execute.call_count == 1

    @pytest.mark.asyncio
    async def test_wildcard_tenant_id_for_admin(self):
        """Wildcard '*' is accepted for admin/dashboard access."""
        from contextunity.brain.storage.postgres.store.helpers import set_tenant_context

        mock_conn = AsyncMock()
        await set_tenant_context(mock_conn, "*", search_path='"brain", public')
        assert mock_conn.execute.call_count == 2
        call_args = str(mock_conn.execute.call_args_list)
        assert "search_path" in call_args
        assert '"brain", public' in call_args
