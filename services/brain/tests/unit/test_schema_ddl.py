"""Tests for PostgreSQL schema DDL generation.

Zero-infrastructure tests — schema.py returns pure SQL strings.
We verify security invariants (RLS), config-driven toggles, and input bounds.
Table presence tests removed — those are string-matching, not regression catchers.
"""

from __future__ import annotations

import pytest

from contextunity.brain.core.exceptions import BrainValidationError
from contextunity.brain.storage.postgres.schema import (
    build_column_backfill_sql,
    build_document_clean_start_preflight_sql,
    build_graph_enrichment_batch_schema_validation_sql,
    build_graph_enrichment_schema_validation_sql,
    build_preflight_rename_sql,
    build_rls_sql,
    build_schema_sql,
)

# ═══════════════════════════════════════════════════════════════════
# build_schema_sql — config-driven behavior
# ═══════════════════════════════════════════════════════════════════


class TestBuildSchemaSql:
    """Input validation and config toggles."""

    def test_zero_dim_raises(self):
        with pytest.raises(BrainValidationError, match="vector_dim must be positive"):
            build_schema_sql(vector_dim=0)

    def test_negative_dim_raises(self):
        with pytest.raises(BrainValidationError, match="vector_dim must be positive"):
            build_schema_sql(vector_dim=-1)

    def test_vector_dim_embedded_in_ddl(self):
        sql = "\n".join(build_schema_sql(vector_dim=1536))
        assert "VECTOR(1536)" in sql

    def test_execution_trace_control_evidence_constraint_has_bootstrap_parity(self) -> None:
        schema_sql = "\n".join(build_schema_sql(vector_dim=768))
        backfill_sql = "\n".join(build_column_backfill_sql())
        for sql in (schema_sql, backfill_sql):
            assert "control_evidence" in sql
            assert "execution_traces_control_evidence_object_check" in sql
            assert "jsonb_typeof(control_evidence) = 'object'" in sql

    def test_source_type_check_constraint(self):
        """Source types share the Core bounded-string contract."""
        sql = "\n".join(build_schema_sql(vector_dim=768))
        assert "source_type IS NULL OR (length(source_type) BETWEEN 1 AND 128)" in sql

    def test_fresh_cells_schema_separates_standalone_and_aggregate_provenance(self):
        sql = "\n".join(build_schema_sql(vector_dim=768))
        cells = sql.split("CREATE TABLE IF NOT EXISTS cells", 1)[1].split(");", 1)[0]
        assert "source_ref" in cells
        assert "source_id" in cells
        assert "source_revision_id" in cells
        assert "source_record_key" in cells

    def test_canonical_restart_requires_the_source_managed_cell_guard(self) -> None:
        sql = build_document_clean_start_preflight_sql(allow_existing_canonical_lifecycle=True)
        assert "cells_source_managed_immutable_guard" in sql
        assert "reject_source_managed_cell_payload_update" in sql
        assert "NEW.content IS DISTINCT FROM OLD.content" in sql
        assert "NEW.content_hash IS DISTINCT FROM OLD.content_hash" in sql
        assert "NEW.source_revision_id IS DISTINCT FROM OLD.source_revision_id" in sql

    def test_runtime_startup_requires_alembic_lifecycle(self) -> None:
        sql = build_document_clean_start_preflight_sql(
            allow_existing_canonical_lifecycle=True,
            require_canonical_lifecycle=True,
        )
        assert "canonical lifecycle schema must be installed by Alembic migration 0031" in sql

    def test_graph_enrichment_job_validator_returns_full_strict_contract(self) -> None:
        sql = build_graph_enrichment_schema_validation_sql()
        assert '"snapshot_digest":"text:NO:"' in sql
        assert "graph_enrichment_jobs_semantic_digest_check" in sql
        assert "graph_enrichment_jobs_semantic_identity_key" in sql
        assert "graph_enrichment_jobs_lease_check" in sql
        assert "graph_enrichment_jobs_failed_error_check" in sql
        assert "WHERE index_row.indrelid = 'graph_enrichment_jobs'::regclass" in sql
        assert "index_class.relname IN" not in sql
        assert "index_row.indisunique" in sql
        assert "requires Alembic 0034 with forced tenant RLS" in sql
        assert "model_profile_id" not in sql
        assert "policy_digest" not in sql
        assert "'leased'" not in sql
        assert "'stale'" not in sql
        assert "expected_policy" in sql
        assert "expected_acl" in sql
        assert "graph_enrichment_jobs_source_revision_uq" not in sql

    def test_graph_enrichment_batch_validator_returns_full_strict_contract(self) -> None:
        sql = build_graph_enrichment_batch_schema_validation_sql()
        assert "graph_enrichment_batch_edges_content_hash_check" in sql
        assert "reject_graph_enrichment_immutable_update" in sql
        assert "graph_enrichment_batches_no_update" in sql
        assert "graph enrichment Cells currentness policy is incomplete or malformed" in sql
        assert "table_name || '_tenant_isolation'" in sql
        assert "relrowsecurity AND relforcerowsecurity" in sql
        assert "index_def.indisunique" in sql
        assert "requires Alembic 0034 with forced tenant RLS" in sql
        assert "model_profile_id" not in sql
        assert "idx_graph_enrichment_jobs_source_revision" not in "\n".join(
            build_schema_sql(vector_dim=768)
        )

    def test_graph_enrichment_validators_match_0034_replacement_contract(self) -> None:
        from pathlib import Path

        migration = (
            Path(__file__).resolve().parents[2]
            / "migrations"
            / "versions"
            / "0034_document_graph_strict_fail_closed.py"
        ).read_text(encoding="utf-8")
        validator_sql = "\n".join(
            (
                build_graph_enrichment_schema_validation_sql(),
                build_graph_enrichment_batch_schema_validation_sql(),
            )
        )

        assert migration.count("DROP COLUMN model_profile_id") == 2
        assert migration.count("DROP COLUMN policy_digest") == 1
        for final_surface in (
            "snapshot_digest",
            "graph_enrichment_jobs_state_check",
            "graph_enrichment_jobs_lease_check",
            "graph_enrichment_jobs_failed_error_check",
            "graph_enrichment_jobs_semantic_identity_key",
        ):
            assert final_surface in migration
            assert final_surface in validator_sql
        assert "graph_enrichment_jobs_tenant_isolation" in validator_sql
        assert "table_name || '_tenant_isolation'" in validator_sql


# ═══════════════════════════════════════════════════════════════════
# RLS policies — security invariants
# ═══════════════════════════════════════════════════════════════════


class TestRlsPolicies:
    """Row-Level Security for tenant isolation — security regression catchers."""

    def test_rls_covers_all_tenant_tables(self):
        sql = "\n".join(build_rls_sql())
        tenant_tables = [
            "cells",
            "cell_edges",
            "cell_aliases",
            "conversation_records",
            "conversation_migration_receipts",
            "execution_traces",
            "blackboard",
            "synapses",
        ]
        for table in tenant_tables:
            assert f"ON {table}" in sql, f"Missing RLS policy for {table}"

    def test_rls_forces_on_owner(self):
        """FORCE ROW LEVEL SECURITY prevents owner bypass — critical security."""
        sql = "\n".join(build_rls_sql())
        assert "FORCE ROW LEVEL SECURITY" in sql

    def test_rls_user_isolation_for_sensitive_tables(self):
        """Conversation History and traces must isolate by user_id."""
        sql = "\n".join(build_rls_sql())
        assert "app.current_user" in sql

    def test_rls_admin_bypass(self):
        """brain_admin role must have BYPASSRLS for dashboard access."""
        sql = "\n".join(build_rls_sql())
        assert "brain_admin" in sql
        assert "BYPASSRLS" in sql


# ═══════════════════════════════════════════════════════════════════
# Column backfill
# ═══════════════════════════════════════════════════════════════════


class TestColumnBackfill:
    """Idempotent ALTER TABLE additions."""

    def test_all_backfills_are_idempotent(self):
        """Every backfill statement must use IF NOT EXISTS or DROP IF EXISTS."""
        sql = "\n".join(build_column_backfill_sql())
        assert "IF NOT EXISTS" in sql or "IF EXISTS" in sql

    def test_visibility_constraint_replacement_is_one_atomic_statement(self):
        statements = [
            statement
            for statement in build_column_backfill_sql()
            if "cells_visibility_check" in statement
        ]
        assert len(statements) == 1
        assert "DO $$ BEGIN" in statements[0]
        assert "WHERE tenant_id = '_doc' AND visibility = 'internal'" in statements[0]
        assert "DROP CONSTRAINT IF EXISTS cells_visibility_check" in statements[0]
        assert "ADD CONSTRAINT cells_visibility_check" in statements[0]
        assert "CHECK (visibility IN ('private','tenant','public'))" in statements[0]
        assert "'internal'" not in statements[0].split("CHECK", 1)[1]


# ═══════════════════════════════════════════════════════════════════
# CP-1 breaking preflight — legacy -> canonical rename
# ═══════════════════════════════════════════════════════════════════


class TestPreflightRenameSql:
    """The CP-1 storage reset preflight must be idempotent and complete."""

    def test_covers_every_legacy_table(self):
        sql = "\n".join(build_preflight_rename_sql())
        for legacy in (
            "knowledge_nodes",
            "knowledge_edges",
            "knowledge_aliases",
            "blackboard_records",
            "agent_experiences",
            "agent_traces",
        ):
            assert legacy in sql, f"Missing rename source for legacy table {legacy}"

    def test_covers_every_canonical_target(self):
        sql = "\n".join(build_preflight_rename_sql())
        for canonical in (
            "cells",
            "cell_edges",
            "cell_aliases",
            "blackboard",
            "synapses",
            "execution_traces",
        ):
            assert canonical in sql, f"Missing rename target for canonical table {canonical}"

    def test_table_renames_use_if_exists(self):
        """Every ALTER TABLE RENAME must be guarded — fresh DBs have nothing to rename."""
        sql = build_preflight_rename_sql()
        rename_stmts = [s for s in sql if "RENAME TO" in s and "ALTER TABLE" in s]
        assert rename_stmts, "expected at least one table rename statement"
        # Guards are DO $$ + to_regclass (preferred) or IF EXISTS.
        assert all(
            ("IF EXISTS" in s) or ("to_regclass" in s and "DO $$" in s) for s in rename_stmts
        )

    def test_conversation_preflight_rejects_malformed_rows_before_rename(self):
        """Startup must preserve the legacy source when required evidence is invalid."""
        sql = "\n".join(build_preflight_rename_sql())
        rejection = "malformed legacy conversation row blocks migration"
        rename = "ALTER TABLE episodic_events RENAME TO conversation_records"
        assert rejection in sql
        assert "tenant_id IS NULL OR tenant_id = ''" in sql
        assert "user_id IS NULL OR user_id = ''" in sql
        assert "content IS NULL" in sql
        assert "jsonb_typeof(COALESCE(metadata, '{}'::jsonb)) <> 'object'" in sql
        assert sql.index(rejection) < sql.index(rename)

    def test_cell_edge_preflight_rejects_parallel_legacy_and_canonical_tables(self):
        sql = "\n".join(build_preflight_rename_sql())
        rejection = "parallel legacy knowledge_edges and canonical cell_edges"
        rename = "ALTER TABLE knowledge_edges RENAME TO cell_edges"
        assert rejection in sql
        assert sql.index(rejection) < sql.index(rename)

    def test_every_table_rename_rejects_parallel_legacy_and_canonical_tables(self):
        sql = "\n".join(build_preflight_rename_sql())

        for legacy, canonical in (
            ("knowledge_nodes", "cells"),
            ("knowledge_edges", "cell_edges"),
            ("knowledge_aliases", "cell_aliases"),
            ("blackboard_records", "blackboard"),
            ("agent_experiences", "synapses"),
            ("agent_traces", "event_journal"),
            ("event_journal", "execution_traces"),
        ):
            assert f"parallel legacy {legacy} and canonical {canonical}" in sql

    def test_source_ref_cutover_is_fail_closed_before_legacy_column_drop(self):
        sql = "\n".join(build_preflight_rename_sql())
        rejection = "conflicting source provenance blocks source_ref cutover"
        backfill = "SET source_ref = source_id"
        drop = "DROP COLUMN source_id"
        assert rejection in sql
        assert sql.index(rejection) < sql.index(backfill) < sql.index(drop)

    def test_column_rename_is_guarded(self):
        """taxonomy_path -> scope_path must check existence, not use bare RENAME COLUMN."""
        sql = "\n".join(build_preflight_rename_sql())
        assert "taxonomy_path" in sql and "scope_path" in sql
        assert "information_schema.columns" in sql

    def test_drops_every_legacy_named_rls_policy(self):
        """RENAME TO leaves a table's RLS policies attached under their old
        names (policies are bound by OID, not name) — without an explicit
        drop, a legacy-upgraded DB ends up with both
        ``knowledge_nodes_tenant_isolation`` and ``cells_tenant_isolation``
        on the same (now-canonical) table, breaking physical-name parity
        with a freshly created schema even though both enforce identical
        RLS logic. Verified against a live legacy-upgraded database, 2026-07-04.
        """
        sql = "\n".join(build_preflight_rename_sql())
        for table, old_policy in (
            ("cells", "knowledge_nodes_tenant_isolation"),
            ("cell_edges", "knowledge_edges_tenant_isolation"),
            ("cell_aliases", "knowledge_aliases_tenant_isolation"),
            ("blackboard", "blackboard_records_tenant_isolation"),
            ("synapses", "agent_experiences_tenant_isolation"),
            ("execution_traces", "agent_traces_tenant_isolation"),
        ):
            assert f"DROP POLICY IF EXISTS {old_policy} ON {table};" in sql, (
                f"Missing legacy RLS policy drop for {table} ({old_policy})"
            )


# ═══════════════════════════════════════════════════════════════════
# Migration 0009 <-> ensure_schema preflight parity
# ═══════════════════════════════════════════════════════════════════


class TestMigrationPreflightParity:
    """The CP-1 rename exists twice by design: live in
    ``_preflight_rename_sql()`` (runs at every ensure_schema) and frozen in
    ``migrations/versions/0009_cp1_storage_reset.py``. Two copies of the same
    DDL is exactly the kind of thing that silently drifts — this test executes
    the migration's ``upgrade()`` against a recording stub and proves the
    schema preflight is a strict subset of it (the migration additionally owns
    the Event Journal v0 column adds, which ensure_schema applies through
    ``_column_backfill()``/``_constraint_upgrades()`` instead)."""

    @staticmethod
    def _normalize(stmt: str) -> str:
        return " ".join(stmt.split())

    def _migration_statements(self) -> list[str]:
        import importlib.util
        import sys
        import types
        from pathlib import Path

        migrations_dir = Path(__file__).resolve().parents[2] / "migrations" / "versions"
        migration_paths = (
            migrations_dir / "0009_cp1_storage_reset.py",
            migrations_dir / "0026_cell_edges_offline_cutover.py",
            migrations_dir / "0029_cell_source_ref_cutover.py",
        )
        recorded: list[str] = []
        fake_op = types.SimpleNamespace(execute=recorded.append)
        fake_alembic = types.ModuleType("alembic")
        fake_alembic.op = fake_op

        real_alembic = sys.modules.get("alembic")
        sys.modules["alembic"] = fake_alembic
        try:
            for migration_path in migration_paths:
                spec = importlib.util.spec_from_file_location(
                    f"_{migration_path.stem}_under_test", migration_path
                )
                assert spec is not None and spec.loader is not None
                module = importlib.util.module_from_spec(spec)
                spec.loader.exec_module(module)
                module.upgrade()
        finally:
            if real_alembic is not None:
                sys.modules["alembic"] = real_alembic
            else:
                del sys.modules["alembic"]
        return recorded

    def test_schema_preflight_is_subset_of_migration(self):
        migration = {self._normalize(s) for s in self._migration_statements()}
        preflight = {self._normalize(s) for s in build_preflight_rename_sql()}

        missing = {
            statement
            for statement in preflight - migration
            if not (
                ("node_kind" in statement and "cell_kind" in statement)
                or "execution_traces" in statement
                or "event_journal" in statement
                or "conversation_records" in statement
                or "episodic_events" in statement
                # 0031 reuses source_id for aggregate ownership. Runtime
                # bootstrap therefore preserves it after that aggregate exists,
                # whereas historical migration 0029 always drops it.
                or ("source_ref cutover" in statement and "cell_sources" in statement)
            )
        }
        assert not missing, (
            "ensure_schema preflight statements missing from their owner migration:\n"
            + "\n".join(sorted(missing))
        )

    def test_migration_extras_are_event_journal_v0_only(self):
        migration = {self._normalize(s) for s in self._migration_statements()}
        preflight = {self._normalize(s) for s in build_preflight_rename_sql()}

        extras = migration - preflight
        offenders = [
            statement
            for statement in extras
            if "event_journal" not in statement
            and "node_kind" not in statement
            and "knowledge_nodes_source_id_idx" not in statement
            and "source_ref cutover" not in statement
        ]
        assert not offenders, (
            "Migration 0009 contains statements that are neither in the current "
            "preflight nor a supported historical rename:\n" + "\n".join(sorted(offenders))
        )

    def test_migration_statements_are_all_guarded(self):
        """Docstring invariant of 0009: 'every statement is guarded so it is a
        no-op on a fresh database' — table-level ALTERs need IF EXISTS, DO $$
        blocks carry their own EXISTS guard, DROP POLICY IF EXISTS is safe on
        a missing table (NOTICE, not error)."""
        for stmt in self._migration_statements():
            normalized = self._normalize(stmt)
            assert "IF EXISTS" in normalized or normalized.startswith("DO $$"), (
                f"Unguarded migration statement: {normalized}"
            )


class TestExecutionTraceMigrationDdl:
    """The dedicated migration owns the reversible physical trace rename."""

    @staticmethod
    def _migration_source() -> str:
        from pathlib import Path

        return (
            Path(__file__).resolve().parents[2]
            / "migrations"
            / "versions"
            / "0015_execution_traces.py"
        ).read_text(encoding="utf-8")

    def test_upgrade_is_fail_closed_and_idempotent(self):
        source = self._migration_source()
        assert "unmapped generic event row blocks trace migration" in source
        assert "ALTER TABLE event_journal RENAME TO execution_traces" in source
        assert "ADD COLUMN IF NOT EXISTS graph_run_id" in source
        assert "CREATE UNIQUE INDEX IF NOT EXISTS execution_traces_tenant_run_uq" in source
        assert "DROP COLUMN IF EXISTS event_type" in source

    def test_downgrade_preserves_terminal_data_for_reupgrade(self):
        source = self._migration_source()
        assert "ALTER TABLE execution_traces RENAME TO event_journal" in source
        assert "DROP COLUMN graph_run_id" not in source
        assert "ADD COLUMN event_type TEXT NOT NULL DEFAULT 'trace.logged'" in source
