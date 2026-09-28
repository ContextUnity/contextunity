"""Canonical v1 PostgreSQL schema DDL tests."""

from __future__ import annotations

from collections.abc import Callable

import pytest
from services.brain.tests import schema_ddl_support

from contextunity.brain.core.exceptions import BrainValidationError
from contextunity.brain.storage.postgres.schema import build_rls_sql, build_schema_sql
from contextunity.brain.storage.sqlite._schema_engrams import engram_catalog_statements


def test_schema_requires_a_positive_vector_dimension() -> None:
    with pytest.raises(BrainValidationError, match="vector_dim must be positive"):
        build_schema_sql(vector_dim=0)


def test_graph_batch_validator_emits_a_terminated_do_block() -> None:
    from contextunity.brain.storage.postgres.schema import (
        build_graph_enrichment_batch_schema_validation_sql,
    )

    sql = build_graph_enrichment_batch_schema_validation_sql()
    assert "END;\n        $$;" in sql


def test_cells_ddl_includes_bounded_v1_field_default_and_nullability_declarations() -> None:
    cells = next(
        statement for statement in build_schema_sql(vector_dim=768) if "CREATE TABLE" in statement
    )
    for definition in (
        "content_hash    TEXT NOT NULL",
        "struct_data     JSONB NOT NULL DEFAULT '{}'::jsonb CHECK (jsonb_typeof(struct_data) = 'object')",
        "confidence      DOUBLE PRECISION NOT NULL DEFAULT 0.5",
        "visibility      TEXT NOT NULL DEFAULT 'tenant'",
        "updated_at      TIMESTAMPTZ NOT NULL DEFAULT now()",
    ):
        assert definition in cells


def test_synapses_ddl_includes_bounded_v1_field_default_and_nullability_declarations_without_compatibility_alter() -> (
    None
):
    synapses = next(
        statement
        for statement in build_schema_sql(vector_dim=768)
        if "CREATE TABLE IF NOT EXISTS synapses" in statement
    )
    for definition in (
        "id              UUID PRIMARY KEY DEFAULT gen_random_uuid()",
        "tenant_id       TEXT NOT NULL",
        "agent_id        TEXT NOT NULL",
        "graph_name      TEXT NULL",
        "graph_run_id    TEXT NULL",
        "node_id         TEXT NULL",
        "node_name       TEXT NULL",
        "action_type     TEXT NOT NULL",
        "action_data     JSONB NOT NULL CHECK (jsonb_typeof(action_data) = 'object')",
        "action_data_ref TEXT NULL",
        "context_summary TEXT NULL",
        "thought_trace_ref TEXT NULL",
        "content_hash    TEXT NULL",
        "client_id       TEXT NULL",
        "node_role       TEXT NOT NULL DEFAULT 'worker'",
        "fault_class     TEXT NULL",
        "status          TEXT NOT NULL DEFAULT 'active'",
        "q_action        DOUBLE PRECISION NOT NULL DEFAULT 0.5",
        "q_hypothesis    DOUBLE PRECISION NOT NULL DEFAULT 0.5",
        "q_relevance     DOUBLE PRECISION NOT NULL DEFAULT 0.5",
        "q_composite     DOUBLE PRECISION GENERATED ALWAYS AS",
        "scope_path      LTREE NULL",
        "embedding       VECTOR(768) NULL",
        "metadata        JSONB NOT NULL DEFAULT '{}'::jsonb CHECK (jsonb_typeof(metadata) = 'object')",
        "created_at      TIMESTAMPTZ NOT NULL DEFAULT now()",
        "updated_at      TIMESTAMPTZ NOT NULL DEFAULT now()",
    ):
        assert definition in synapses
    assert "ALTER TABLE" not in synapses


def test_execution_trace_graph_run_unique_index_matches_finalization_conflict_target() -> None:
    schema = "\n".join(build_schema_sql(vector_dim=768))
    assert (
        "CREATE UNIQUE INDEX IF NOT EXISTS execution_traces_tenant_graph_run_uq "
        "ON execution_traces (tenant_id, graph_run_id) WHERE graph_run_id IS NOT NULL;"
    ) in schema


def test_retired_consolidation_tables_are_absent_from_current_schema_and_rls() -> None:
    """The historical user-scoped run ledger is absent from the current catalog."""
    schema = "\n".join(build_schema_sql(vector_dim=768))
    rls = "\n".join(build_rls_sql())
    for retired_name in ("consolidation_runs", "consolidation_evidence_snapshots"):
        assert f"CREATE TABLE IF NOT EXISTS {retired_name}" not in schema
        assert f"ALTER TABLE IF EXISTS {retired_name}" not in rls


def test_engram_dependency_schema_binds_project_and_exact_immutable_identities() -> None:
    schema = "\n".join(build_schema_sql(vector_dim=768))
    dependency_table = next(
        statement
        for statement in build_schema_sql(vector_dim=768)
        if "CREATE TABLE IF NOT EXISTS engram_dependencies" in statement
    )

    for definition in (
        "project_id TEXT NOT NULL",
        "source_revision_id TEXT NULL",
        "source_content_hash TEXT NULL",
        "source_manifest_hash TEXT NULL",
        "edge_revision_id TEXT NULL",
        "content_hash TEXT NULL",
        "source_cell_id TEXT NULL",
        "target_cell_id TEXT NULL",
        "FOREIGN KEY (tenant_id, project_id, engram_id) REFERENCES engrams(tenant_id, project_id, engram_id)",
        "dependency_kind = 'brain_cell'",
        "dependency_kind = 'cell_edge_revision'",
    ):
        assert definition in dependency_table
    assert "UNIQUE (tenant_id, project_id, engram_id)" in schema
    assert "idx_engram_dependencies_cell_reverse" in schema
    assert "idx_engram_dependencies_edge_reverse" in schema
    rls = "\n".join(build_rls_sql())
    assert "ALTER TABLE IF EXISTS engram_dependencies ENABLE ROW LEVEL SECURITY" in rls
    assert "ALTER TABLE IF EXISTS engram_dependencies FORCE ROW LEVEL SECURITY" in rls
    assert "CREATE POLICY engram_dependencies_tenant_isolation ON engram_dependencies" in rls


def test_engram_identity_schema_uses_subject_ledger_and_active_content_index() -> None:
    schema = "\n".join(build_schema_sql(vector_dim=768))
    ledger = next(
        statement
        for statement in build_schema_sql(vector_dim=768)
        if "CREATE TABLE IF NOT EXISTS engram_operations" in statement
    )
    assert "PRIMARY KEY (tenant_id, owner_kind, owner_id, operation_id)" in ledger
    assert "FOREIGN KEY (tenant_id, project_id, engram_id) REFERENCES engrams" not in ledger
    assert (
        "operation_kind IN ('curate','propose','archive','reject','supersede','service_consolidation')"
        in ledger
    )
    assert "owner_kind = 'tenant' AND owner_id = tenant_id AND owner_user_id IS NULL" in ledger
    assert (
        "status = 'committed' AND engram_id IS NOT NULL AND outcome_revision IS NOT NULL" in ledger
    )
    assert "operation_kind = 'service_consolidation'" in ledger
    assert "idx_engrams_active_content_identity" in schema
    assert "WHERE lifecycle = 'active'" in schema
    engrams = next(
        statement
        for statement in build_schema_sql(vector_dim=768)
        if "CREATE TABLE IF NOT EXISTS engrams" in statement
    )
    assert "owner_kind TEXT NOT NULL CHECK (owner_kind IN ('user','project','tenant'))" in engrams
    assert "owner_id TEXT NOT NULL CHECK (length(btrim(owner_id)) > 0)" in engrams
    assert "owner_user_id TEXT NULL" in engrams
    assert "owner_kind = 'project' AND owner_id = project_id AND owner_user_id IS NULL" in engrams
    assert "owner_kind = 'tenant' AND owner_id = tenant_id AND owner_user_id IS NULL" in engrams
    active_index = next(
        statement
        for statement in build_schema_sql(vector_dim=768)
        if "idx_engrams_active_content_identity" in statement
    )
    assert "(tenant_id, owner_kind, owner_id" in active_index
    assert "CASE WHEN owner_kind = 'user' THEN project_id ELSE '' END" in active_index

    sqlite_schema = "\n".join(engram_catalog_statements())
    assert (
        "owner_kind TEXT NOT NULL CHECK (owner_kind IN ('user','project','tenant'))"
        in sqlite_schema
    )
    assert "owner_id TEXT NOT NULL CHECK (length(trim(owner_id)) > 0)" in sqlite_schema
    assert "owner_user_id TEXT NULL" in sqlite_schema
    assert (
        "owner_kind = 'project' AND owner_id = project_id AND owner_user_id IS NULL"
        in sqlite_schema
    )
    assert (
        "owner_kind = 'tenant' AND owner_id = tenant_id AND owner_user_id IS NULL" in sqlite_schema
    )
    assert "PRIMARY KEY (tenant_id, owner_kind, owner_id, operation_id)" in sqlite_schema
    assert "CASE WHEN owner_kind = 'user' THEN project_id ELSE '' END" in sqlite_schema
    rls = "\n".join(build_rls_sql())
    assert "ALTER TABLE IF EXISTS engram_operations ENABLE ROW LEVEL SECURITY" in rls
    assert "CREATE POLICY engram_operations_tenant_isolation ON engram_operations" in rls


_TENANT_TABLES = (
    "cell_edges",
    "cell_edge_revisions",
    "cell_edge_commands",
    "cell_edge_ingestions",
    "cell_aliases",
    "conversation_records",
    "execution_traces",
    "outcome_observations",
    "outcome_synapse_effects",
    "execution_trace_artifacts",
    "blackboard",
    "synapses",
    "cell_embedding_jobs",
    "debug_cases",
    "debug_case_occurrences",
    "debug_case_recoveries",
    "debug_case_transitions",
    "debug_case_mitigations",
    "engrams",
    "engram_revisions",
    "engram_links",
    "engram_evidence",
    "engram_dependencies",
    "engram_edge_subject_receipts",
    "engram_replays",
    "engram_operations",
    "tenant_engram_authority",
    "engram_source_grants",
    "engram_source_grant_revisions",
    "engram_transitions",
    "engram_view_indexes",
    "engram_view_generation_outcomes",
    "engram_view_sections",
)
_GRAPH_BATCH_TABLES = (
    "graph_enrichment_batches",
    "graph_enrichment_batch_cells",
    "graph_enrichment_batch_edges",
    "graph_enrichment_heads",
)
_TENANT_FENCE = "tenant_id = current_setting('app.current_tenant', true) OR current_setting('app.current_tenant', true) = '*'"
_CAST_TENANT_FENCE = "((tenant_id = current_setting('app.current_tenant'::text, true)) OR (current_setting('app.current_tenant'::text, true) = '*'::text))"
_PURGE = "current_setting('app.source_purge_authorized', true) = 'allow'"
_CAST_PURGE = "(current_setting('app.source_purge_authorized'::text, true) = 'allow'::text)"
_TENANT = f"({_TENANT_FENCE})"
_OWNER = "current_setting('app.current_user', true) = '*' OR user_id = current_setting('app.current_user', true)"
_VISIBLE = f"{_OWNER} OR visibility IN ('tenant', 'public')"
_CURRENT_SOURCE = """
    (
     (source_id IS NULL AND source_revision_id IS NULL AND source_record_key IS NULL
      AND NOT EXISTS (SELECT 1 FROM graph_enrichment_batch_cells AS graph_cell
                      WHERE graph_cell.tenant_id = cells.tenant_id AND graph_cell.cell_id = cells.id))
     OR EXISTS (SELECT 1 FROM cell_sources AS current_source
                JOIN cell_source_revision_cells AS current_manifest
                  ON current_manifest.tenant_id = current_source.tenant_id
                 AND current_manifest.source_id = current_source.source_id
                 AND current_manifest.revision_id = current_source.current_revision_id
                 AND current_manifest.cell_id = cells.id
                 AND current_manifest.record_key = cells.source_record_key
                 AND current_manifest.content_hash = cells.content_hash
                WHERE current_source.tenant_id = cells.tenant_id
                  AND current_source.source_id = cells.source_id
                  AND current_source.state = 'active'
                  AND current_source.current_revision_id = cells.source_revision_id))
"""


def _and(*terms: str) -> str:
    return " AND ".join(f"({term.strip()})" for term in terms)


def _policy(
    table: str,
    name: str,
    command: str,
    using: str = "",
    with_check: str = "",
    permissive: str = "PERMISSIVE",
) -> schema_ddl_support.PolicyAuthority:
    return schema_ddl_support.PolicyAuthority(
        table,
        name,
        command,
        permissive,
        " ".join(using.split()).replace("( ", "(").replace(" )", ")"),
        " ".join(with_check.split()).replace("( ", "(").replace(" )", ")"),
    )


def _grant(
    table: str, role: str, privileges: frozenset[str], columns: tuple[str, ...] = ()
) -> schema_ddl_support.GrantAuthority:
    return schema_ddl_support.GrantAuthority(table, role, privileges, tuple(sorted(columns)))


def _rls_authority() -> schema_ddl_support.RlsAuthorityProjection:
    policies = {
        *(
            _policy(table, f"{table}_tenant_isolation", "ALL", _TENANT_FENCE, _TENANT_FENCE)
            for table in _TENANT_TABLES
        ),
        *(
            _policy(
                table,
                f"{table}_purge_delete_guard",
                "DELETE",
                _CAST_PURGE,
                permissive="RESTRICTIVE",
            )
            for table in _GRAPH_BATCH_TABLES
        ),
        *(
            _policy(
                table, f"{table}_tenant_isolation", "ALL", _CAST_TENANT_FENCE, _CAST_TENANT_FENCE
            )
            for table in _GRAPH_BATCH_TABLES
        ),
        _policy(
            "graph_enrichment_jobs",
            "graph_enrichment_jobs_purge_delete_guard",
            "DELETE",
            _CAST_PURGE,
            permissive="RESTRICTIVE",
        ),
        _policy(
            "graph_enrichment_jobs",
            "graph_enrichment_jobs_tenant_isolation",
            "ALL",
            _CAST_TENANT_FENCE,
            _CAST_TENANT_FENCE,
        ),
    }
    source_owner = _and(
        _TENANT,
        "current_setting('app.current_user', true) = '*' OR user_id IS NULL OR user_id = current_setting('app.current_user', true)",
    )
    source_visible = _and(
        _TENANT,
        "current_setting('app.current_user', true) = '*' OR visibility = 'tenant' OR user_id = current_setting('app.current_user', true)",
    )
    policies.update(
        {
            _policy(
                "cells",
                "cells_tenant_isolation_select",
                "SELECT",
                _and(_TENANT, _VISIBLE, _CURRENT_SOURCE),
            ),
            _policy(
                "cells", "cells_source_purge_select", "SELECT", _and(_PURGE, _TENANT, _VISIBLE)
            ),
            _policy(
                "cells", "cells_tenant_isolation_insert", "INSERT", with_check=_and(_TENANT, _OWNER)
            ),
            _policy(
                "cells",
                "cells_tenant_isolation_update",
                "UPDATE",
                _and(_TENANT, _VISIBLE, _CURRENT_SOURCE),
                _and(_TENANT, _OWNER, _CURRENT_SOURCE),
            ),
            _policy(
                "cells",
                "cells_tenant_isolation_delete",
                "DELETE",
                _and(
                    "(source_id IS NULL AND source_revision_id IS NULL AND source_record_key IS NULL) OR "
                    + _PURGE,
                    _TENANT,
                    _OWNER,
                ),
            ),
            _policy("cell_sources", "cell_sources_tenant_isolation_delete", "DELETE", source_owner),
            _policy(
                "cell_sources",
                "cell_sources_tenant_isolation_insert",
                "INSERT",
                with_check=source_owner,
            ),
            _policy(
                "cell_sources", "cell_sources_tenant_isolation_select", "SELECT", source_visible
            ),
            _policy(
                "cell_sources",
                "cell_sources_tenant_isolation_update",
                "UPDATE",
                source_owner,
                source_owner,
            ),
        }
    )
    grants = {
        *(
            _grant(table, "brain_app", frozenset({"SELECT", "INSERT", "UPDATE", "DELETE"}))
            for table in _TENANT_TABLES + ("graph_enrichment_jobs",)
        ),
        *(
            _grant(table, "brain_admin", frozenset({"ALL"}))
            for table in _TENANT_TABLES + ("graph_enrichment_jobs",)
        ),
        *(
            _grant(table, "brain_app", frozenset({"SELECT", "INSERT", "DELETE"}))
            for table in _GRAPH_BATCH_TABLES
            if table != "graph_enrichment_heads"
        ),
        *(_grant(table, "brain_admin", frozenset({"ALL"})) for table in _GRAPH_BATCH_TABLES),
        _grant(
            "cells",
            "brain_app",
            frozenset({"SELECT", "INSERT", "UPDATE", "DELETE"}),
            (
                "cell_kind",
                "source_type",
                "source_ref",
                "title",
                "content",
                "struct_data",
                "keywords_text",
                "content_hash",
                "scope_path",
                "embedding",
                "updated_at",
                "confidence",
                "visibility",
                "source_id",
                "source_revision_id",
                "source_record_key",
            ),
        ),
        _grant("cells", "brain_admin", frozenset({"ALL"})),
        _grant(
            "cell_sources",
            "brain_app",
            frozenset({"INSERT", "SELECT", "UPDATE"}),
            (
                "state",
                "current_revision_id",
                "revision_number",
                "visibility",
                "deleted_at",
                "purged_at",
                "updated_at",
            ),
        ),
        _grant("cell_sources", "brain_admin", frozenset({"SELECT"})),
        *(
            _grant(table, "brain_app", frozenset({"DELETE", "INSERT", "SELECT"}))
            for table in ("cell_source_revisions", "cell_source_revision_cells")
        ),
        *(
            _grant(table, "brain_admin", frozenset({"SELECT"}))
            for table in ("cell_source_revisions", "cell_source_revision_cells")
        ),
        _grant(
            "graph_enrichment_heads",
            "brain_app",
            frozenset({"SELECT", "INSERT", "UPDATE", "DELETE"}),
            ("batch_id", "source_revision_id", "updated_at"),
        ),
    }
    for table in ("cell_sources", "cell_source_revisions", "cell_source_revision_cells"):
        if table != "cell_sources":
            owner = f"EXISTS ( SELECT 1 FROM cell_sources AS source WHERE source.tenant_id = {table}.tenant_id AND source.source_id = {table}.source_id AND ( current_setting('app.current_user', true) = '*' OR source.user_id IS NULL OR source.user_id = current_setting('app.current_user', true) ) )"
            visible = f"EXISTS ( SELECT 1 FROM cell_sources AS source WHERE source.tenant_id = {table}.tenant_id AND source.source_id = {table}.source_id AND ( current_setting('app.current_user', true) = '*' OR source.visibility = 'tenant' OR source.user_id = current_setting('app.current_user', true) ) )"
            policies.update(
                (
                    _policy(
                        table,
                        f"{table}_purge_delete_guard",
                        "DELETE",
                        _PURGE,
                        permissive="RESTRICTIVE",
                    ),
                    _policy(table, f"{table}_tenant_isolation_delete", "DELETE", owner),
                    _policy(table, f"{table}_tenant_isolation_insert", "INSERT", with_check=owner),
                    _policy(table, f"{table}_tenant_isolation_select", "SELECT", visible),
                )
            )
    return schema_ddl_support.RlsAuthorityProjection(frozenset(policies), frozenset(grants))


def test_rls_installer_matches_the_complete_authority_projection() -> None:
    schema_ddl_support.assert_rls_authority("\n".join(build_rls_sql()), _rls_authority())


def _add_malformed_policy(sql: str) -> str:
    return sql + "\nCREATE POLICY cells_escape_hatch ON cells FOR SELECT USING (true);"


def _add_role_grant(sql: str) -> str:
    return sql + "\nGRANT SELECT ON cells TO reporting_role;"


def _add_update_column(sql: str) -> str:
    return sql + "\nGRANT UPDATE (tenant_id) ON cells TO brain_app;"


def _substitute_existing_role_privilege(sql: str) -> str:
    return sql.replace(
        "GRANT SELECT, INSERT, DELETE ON graph_enrichment_batches TO brain_app;",
        "GRANT SELECT, INSERT, UPDATE ON graph_enrichment_batches TO brain_app;",
    )


def _widen_existing_policy_using(sql: str) -> str:
    return sql.replace("USING (", "USING (true OR ", 1)


def _widen_existing_policy_with_check(sql: str) -> str:
    return sql.replace("WITH CHECK (", "WITH CHECK (true OR ", 1)


def _remove_engram_tenant_isolation_policy(sql: str) -> str:
    policy = (
        "CREATE POLICY engrams_tenant_isolation ON engrams USING "
        f"({_TENANT_FENCE}) WITH CHECK ({_TENANT_FENCE});"
    )
    assert policy in sql
    return sql.replace(policy, "")


def _widen_engram_tenant_isolation_policy(sql: str) -> str:
    policy = (
        "CREATE POLICY engrams_tenant_isolation ON engrams USING "
        f"({_TENANT_FENCE}) WITH CHECK ({_TENANT_FENCE});"
    )
    assert policy in sql
    widened_policy = policy.replace(_TENANT_FENCE, f"true OR {_TENANT_FENCE}", 1)
    return sql.replace(policy, widened_policy)


def _add_quoted_policy(sql: str) -> str:
    return sql + '\nCREATE POLICY "cells_escape_hatch" ON cells FOR SELECT USING (true);'


def _add_schema_qualified_grant(sql: str) -> str:
    return sql + "\nGRANT SELECT ON public.cells TO reporting_role;"


@pytest.mark.parametrize(
    ("dimension", "mutation"),
    (
        ("malformed_extra_policy", _add_malformed_policy),
        ("grant_role_widening", _add_role_grant),
        ("update_column_widening", _add_update_column),
        ("existing_role_privilege_substitution", _substitute_existing_role_privilege),
        ("existing_policy_using_widening", _widen_existing_policy_using),
        ("existing_policy_with_check_widening", _widen_existing_policy_with_check),
        ("engram_policy_missing", _remove_engram_tenant_isolation_policy),
        ("engram_policy_using_widening", _widen_engram_tenant_isolation_policy),
        ("quoted_policy_identity", _add_quoted_policy),
        ("schema_qualified_grant", _add_schema_qualified_grant),
    ),
)
def test_rls_authority_projection_rejects_widening(
    dimension: str, mutation: Callable[[str], str]
) -> None:
    del dimension
    with pytest.raises(AssertionError):
        schema_ddl_support.assert_rls_authority(
            mutation("\n".join(build_rls_sql())), _rls_authority()
        )
