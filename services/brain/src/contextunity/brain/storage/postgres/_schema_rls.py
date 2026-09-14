"""PostgreSQL tenant RLS installer."""

from __future__ import annotations

from collections.abc import Sequence

from ._schema_policy_catalog import (
    GRAPH_BATCH_TABLES,
    cells_policy_statements,
    graph_batch_policy_statements,
    graph_enrichment_job_policy_statements,
    source_lifecycle_policy_statements,
)

_TENANT_TABLES = (
    "cells",
    "cell_sources",
    "cell_source_revisions",
    "cell_source_revision_cells",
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
    "graph_enrichment_jobs",
    "graph_enrichment_batches",
    "graph_enrichment_batch_cells",
    "graph_enrichment_batch_edges",
    "graph_enrichment_heads",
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
    "engram_transitions",
    "engram_view_indexes",
    "engram_view_generation_outcomes",
    "engram_view_sections",
    "consolidation_runs",
    "consolidation_evidence_snapshots",
)


def _role_statements() -> tuple[str, ...]:
    return (
        """
        DO $$
        BEGIN
            IF NOT EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'brain_app') THEN
                CREATE ROLE brain_app NOLOGIN;
            END IF;
            IF NOT EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'brain_admin') THEN
                CREATE ROLE brain_admin NOLOGIN BYPASSRLS;
            END IF;
        END
        $$;
        """,
        """
        DO $$
        BEGIN
            IF current_user <> 'brain_app' THEN
                EXECUTE format('GRANT brain_app TO %I', current_user);
            END IF;
            EXECUTE format('GRANT USAGE ON SCHEMA %I TO brain_app', current_schema());
            EXECUTE format('GRANT USAGE ON SCHEMA public TO brain_app');
        END
        $$;
        """,
    )


def _tenant_policy_statements(table: str) -> tuple[str, ...]:
    policy = f"{table}_tenant_isolation"
    fence = (
        "tenant_id = current_setting('app.current_tenant', true) "
        "OR current_setting('app.current_tenant', true) = '*'"
    )
    return (
        f"ALTER TABLE IF EXISTS {table} ENABLE ROW LEVEL SECURITY;",
        f"ALTER TABLE IF EXISTS {table} FORCE ROW LEVEL SECURITY;",
        f"DROP POLICY IF EXISTS {policy} ON {table};",
        f"CREATE POLICY {policy} ON {table} USING ({fence}) WITH CHECK ({fence});",
        f"GRANT SELECT, INSERT, UPDATE, DELETE ON {table} TO brain_app;",
        f"GRANT ALL ON {table} TO brain_admin;",
    )


def _append_only_tenant_policy_statements(table: str) -> tuple[str, ...]:
    """Install tenant RLS with only read and append privileges for capability rows."""
    read_policy = f"{table}_tenant_read"
    insert_policy = f"{table}_tenant_insert"
    fence = (
        "tenant_id = current_setting('app.current_tenant', true) "
        "OR current_setting('app.current_tenant', true) = '*'"
    )
    return (
        f"ALTER TABLE IF EXISTS {table} ENABLE ROW LEVEL SECURITY;",
        f"ALTER TABLE IF EXISTS {table} FORCE ROW LEVEL SECURITY;",
        f"DROP POLICY IF EXISTS {read_policy} ON {table};",
        f"DROP POLICY IF EXISTS {insert_policy} ON {table};",
        f"CREATE POLICY {read_policy} ON {table} FOR SELECT USING ({fence});",
        f"CREATE POLICY {insert_policy} ON {table} FOR INSERT WITH CHECK ({fence});",
        f"GRANT SELECT, INSERT ON {table} TO brain_app;",
        f"GRANT ALL ON {table} TO brain_admin;",
    )


def _graph_job_statements() -> tuple[str, ...]:
    statements = list(_tenant_policy_statements("graph_enrichment_jobs"))
    # Replace the generic policy with the catalog-defined policy pair.
    statements[2:4] = graph_enrichment_job_policy_statements()
    return tuple(statements)


def _cells_policy_statements() -> tuple[str, ...]:
    return (
        "ALTER TABLE IF EXISTS cells ENABLE ROW LEVEL SECURITY;",
        "ALTER TABLE IF EXISTS cells FORCE ROW LEVEL SECURITY;",
        *cells_policy_statements(),
    )


def _source_lifecycle_policy_statements(table: str) -> tuple[str, ...]:
    return (
        f"ALTER TABLE IF EXISTS {table} ENABLE ROW LEVEL SECURITY;",
        f"ALTER TABLE IF EXISTS {table} FORCE ROW LEVEL SECURITY;",
        *source_lifecycle_policy_statements(table),
    )


def _graph_batch_policy_statements(table: str) -> tuple[str, ...]:
    return (
        f"ALTER TABLE IF EXISTS {table} ENABLE ROW LEVEL SECURITY;",
        f"ALTER TABLE IF EXISTS {table} FORCE ROW LEVEL SECURITY;",
        *graph_batch_policy_statements(table),
    )


def build_rls_sql() -> Sequence[str]:
    """Return canonical tenant RLS statements in table-catalog order."""
    statements = list(_role_statements())
    for table in _TENANT_TABLES:
        if table == "cells":
            statements.extend(_cells_policy_statements())
        elif table in {"cell_sources", "cell_source_revisions", "cell_source_revision_cells"}:
            statements.extend(_source_lifecycle_policy_statements(table))
        elif table in GRAPH_BATCH_TABLES:
            statements.extend(_graph_batch_policy_statements(table))
        elif table == "graph_enrichment_jobs":
            statements.extend(_graph_job_statements())
        elif table == "consolidation_evidence_snapshots":
            statements.extend(_append_only_tenant_policy_statements(table))
        else:
            statements.extend(_tenant_policy_statements(table))
    return statements


__all__ = ("build_rls_sql",)
