"""Authoritative PostgreSQL RLS policy catalog."""

from __future__ import annotations

from dataclasses import dataclass


@dataclass(frozen=True)
class RlsPolicy:
    """One policy's installer and ``pg_policies`` identity."""

    name: str
    command: str
    using: str
    with_check: str = ""
    permissive: str = "PERMISSIVE"
    roles: tuple[str, ...] = ("public",)


_TENANT = """
    (tenant_id = current_setting('app.current_tenant', true)
     OR current_setting('app.current_tenant', true) = '*')
"""
_OWNER = """
    current_setting('app.current_user', true) = '*'
    OR user_id = current_setting('app.current_user', true)
"""
_VISIBLE = """
    current_setting('app.current_user', true) = '*'
    OR user_id = current_setting('app.current_user', true)
    OR visibility IN ('tenant', 'public')
"""
_CURRENT_SOURCE = """
    (
        (
            source_id IS NULL
            AND source_revision_id IS NULL
            AND source_record_key IS NULL
            AND NOT EXISTS (
                SELECT 1 FROM graph_enrichment_batch_cells AS graph_cell
                WHERE graph_cell.tenant_id = cells.tenant_id
                  AND graph_cell.cell_id = cells.id
            )
        )
        OR EXISTS (
            SELECT 1
            FROM cell_sources AS current_source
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
                AND current_source.current_revision_id = cells.source_revision_id
        )
    )
"""
_PURGE = "current_setting('app.source_purge_authorized', true) = 'allow'"


def _and(*terms: str) -> str:
    return " AND ".join(f"({term.strip()})" for term in terms)


CELLS_POLICIES = (
    RlsPolicy("cells_tenant_isolation_select", "SELECT", _and(_TENANT, _VISIBLE, _CURRENT_SOURCE)),
    RlsPolicy("cells_source_purge_select", "SELECT", _and(_PURGE, _TENANT, _VISIBLE)),
    RlsPolicy("cells_tenant_isolation_insert", "INSERT", "", _and(_TENANT, _OWNER)),
    RlsPolicy(
        "cells_tenant_isolation_update",
        "UPDATE",
        _and(_TENANT, _VISIBLE, _CURRENT_SOURCE),
        _and(_TENANT, _OWNER, _CURRENT_SOURCE),
    ),
    RlsPolicy(
        "cells_tenant_isolation_delete",
        "DELETE",
        _and(
            "(source_id IS NULL AND source_revision_id IS NULL AND source_record_key IS NULL) "
            f"OR {_PURGE}",
            _TENANT,
            _OWNER,
        ),
    ),
)
CELLS_UPDATE_COLUMNS = (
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
)
SOURCE_LIFECYCLE_TABLES = (
    "cell_sources",
    "cell_source_revisions",
    "cell_source_revision_cells",
)


def _source_policy_expression(table: str, *, visible: bool) -> str:
    user_clause = (
        "source.visibility = 'tenant' OR source.user_id = current_setting('app.current_user', true)"
        if visible
        else "source.user_id IS NULL OR source.user_id = current_setting('app.current_user', true)"
    )
    return f"""
        EXISTS (
            SELECT 1
            FROM cell_sources AS source
            WHERE source.tenant_id = {table}.tenant_id
              AND source.source_id = {table}.source_id
              AND (
                  current_setting('app.current_user', true) = '*'
                  OR {user_clause}
              )
        )
    """


def _source_lifecycle_policies(table: str) -> tuple[RlsPolicy, ...]:
    if table == "cell_sources":
        owner = _and(
            _TENANT,
            "current_setting('app.current_user', true) = '*' "
            "OR user_id IS NULL "
            "OR user_id = current_setting('app.current_user', true)",
        )
        visible = _and(
            _TENANT,
            "current_setting('app.current_user', true) = '*' "
            "OR visibility = 'tenant' "
            "OR user_id = current_setting('app.current_user', true)",
        )
        return (
            RlsPolicy(f"{table}_tenant_isolation_delete", "DELETE", owner),
            RlsPolicy(f"{table}_tenant_isolation_insert", "INSERT", "", owner),
            RlsPolicy(f"{table}_tenant_isolation_select", "SELECT", visible),
            RlsPolicy(f"{table}_tenant_isolation_update", "UPDATE", owner, owner),
        )
    owner = _source_policy_expression(table, visible=False)
    return (
        RlsPolicy(f"{table}_purge_delete_guard", "DELETE", _PURGE, permissive="RESTRICTIVE"),
        RlsPolicy(f"{table}_tenant_isolation_delete", "DELETE", owner),
        RlsPolicy(f"{table}_tenant_isolation_insert", "INSERT", "", owner),
        RlsPolicy(
            f"{table}_tenant_isolation_select",
            "SELECT",
            _source_policy_expression(table, visible=True),
        ),
    )


SOURCE_LIFECYCLE_POLICIES = {
    table: _source_lifecycle_policies(table) for table in SOURCE_LIFECYCLE_TABLES
}
SOURCE_LIFECYCLE_TABLE_GRANTS = {
    table: (
        {
            "brain_app": ("INSERT", "SELECT"),
            "brain_admin": ("SELECT",),
        }
        if table == "cell_sources"
        else {
            "brain_app": ("DELETE", "INSERT", "SELECT"),
            "brain_admin": ("SELECT",),
        }
    )
    for table in SOURCE_LIFECYCLE_TABLES
}
SOURCE_LIFECYCLE_UPDATE_COLUMNS = {
    table: (
        {
            "brain_app": (
                "state",
                "current_revision_id",
                "revision_number",
                "visibility",
                "deleted_at",
                "purged_at",
                "updated_at",
            ),
            "brain_admin": (),
        }
        if table == "cell_sources"
        else {"brain_app": (), "brain_admin": ()}
    )
    for table in SOURCE_LIFECYCLE_TABLES
}

_TENANT_FENCE = (
    "((tenant_id = current_setting('app.current_tenant'::text, true)) OR "
    "(current_setting('app.current_tenant'::text, true) = '*'::text))"
)
_PURGE_AUTHORIZATION = (
    "(current_setting('app.source_purge_authorized'::text, true) = 'allow'::text)"
)
GRAPH_ENRICHMENT_JOB_POLICIES = (
    RlsPolicy(
        "graph_enrichment_jobs_purge_delete_guard",
        "DELETE",
        _PURGE_AUTHORIZATION,
        permissive="RESTRICTIVE",
    ),
    RlsPolicy(
        "graph_enrichment_jobs_tenant_isolation",
        "ALL",
        _TENANT_FENCE,
        _TENANT_FENCE,
    ),
)
GRAPH_BATCH_TABLES = (
    "graph_enrichment_batches",
    "graph_enrichment_batch_cells",
    "graph_enrichment_batch_edges",
    "graph_enrichment_heads",
)


def graph_batch_policy_statements(table: str) -> tuple[str, ...]:
    """Return canonical RLS policies and grants for one graph batch table."""
    policies = (
        RlsPolicy(
            f"{table}_purge_delete_guard", "DELETE", _PURGE_AUTHORIZATION, permissive="RESTRICTIVE"
        ),
        RlsPolicy(f"{table}_tenant_isolation", "ALL", _TENANT_FENCE, _TENANT_FENCE),
    )
    grants = [
        f"REVOKE ALL ON {table} FROM brain_app;",
        f"GRANT SELECT, INSERT, DELETE ON {table} TO brain_app;",
        f"REVOKE ALL ON {table} FROM brain_admin;",
        f"GRANT ALL ON {table} TO brain_admin;",
    ]
    if table == "graph_enrichment_heads":
        grants.append(
            "GRANT UPDATE (batch_id, source_revision_id, updated_at) "
            "ON graph_enrichment_heads TO brain_app;"
        )
    return (
        tuple(f"DROP POLICY IF EXISTS {policy.name} ON {table};" for policy in policies)
        + tuple(_create_policy_sql(table, policy) for policy in policies)
        + tuple(grants)
    )


def cells_update_grant_sql() -> str:
    """Return the exact column-limited Cells UPDATE grant."""
    columns = ",\n        ".join(CELLS_UPDATE_COLUMNS)
    return f"GRANT UPDATE (\n        {columns}\n    ) ON cells TO brain_app;"


def _create_policy_sql(table: str, policy: RlsPolicy) -> str:
    parts = [f"CREATE POLICY {policy.name} ON {table}"]
    if policy.permissive == "RESTRICTIVE":
        parts.append("AS RESTRICTIVE")
    parts.append(f"FOR {policy.command}")
    if policy.using:
        parts.append(f"USING ({policy.using})")
    if policy.with_check:
        parts.append(f"WITH CHECK ({policy.with_check})")
    return "\n".join(parts) + ";"


def cells_policy_statements() -> tuple[str, ...]:
    """Return canonical Cells policy and grant statements."""
    drops = (
        "DROP POLICY IF EXISTS cells_tenant_isolation ON cells;",
        *(f"DROP POLICY IF EXISTS {policy.name} ON cells;" for policy in CELLS_POLICIES),
    )
    grants = (
        f"""
        DO $$
        BEGIN
            IF EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'brain_app') THEN
                REVOKE UPDATE ON cells FROM brain_app;
                GRANT SELECT, INSERT, DELETE ON cells TO brain_app;
                {cells_update_grant_sql()}
            END IF;
        END
        $$;
        """,
        "GRANT ALL ON cells TO brain_admin;",
    )
    return (*drops, *(_create_policy_sql("cells", policy) for policy in CELLS_POLICIES), *grants)


def source_lifecycle_policy_statements(table: str) -> tuple[str, ...]:
    """Return canonical source visibility and ownership policies for one table."""
    policies = SOURCE_LIFECYCLE_POLICIES[table]
    creates = "\n".join(_create_policy_sql(table, policy) for policy in policies)
    grants = SOURCE_LIFECYCLE_TABLE_GRANTS[table]
    grant_statements = tuple(
        statement
        for role, privileges in grants.items()
        for statement in (
            f"REVOKE ALL ON {table} FROM {role};",
            f"GRANT {', '.join(privileges)} ON {table} TO {role};",
        )
    )
    update_grant_statements = tuple(
        source_lifecycle_update_grant_sql(table, role)
        for role, columns in SOURCE_LIFECYCLE_UPDATE_COLUMNS[table].items()
        if columns
    )
    return (
        tuple(f"DROP POLICY IF EXISTS {policy.name} ON {table};" for policy in policies)
        + (creates,)
        + grant_statements
        + update_grant_statements
    )


def source_lifecycle_update_grant_sql(table: str, role: str) -> str:
    """Return the exact source lifecycle column-limited UPDATE grant."""
    columns = ",\n        ".join(SOURCE_LIFECYCLE_UPDATE_COLUMNS[table][role])
    return f"GRANT UPDATE (\n        {columns}\n    ) ON {table} TO {role};"


def graph_enrichment_job_policy_statements() -> tuple[str, ...]:
    """Return installer statements in the canonical graph-job policy order."""
    return tuple(
        f"DROP POLICY IF EXISTS {policy.name} ON graph_enrichment_jobs;"
        for policy in GRAPH_ENRICHMENT_JOB_POLICIES
    ) + tuple(
        _create_policy_sql("graph_enrichment_jobs", policy)
        for policy in GRAPH_ENRICHMENT_JOB_POLICIES
    )


__all__ = (
    "CELLS_POLICIES",
    "CELLS_UPDATE_COLUMNS",
    "GRAPH_ENRICHMENT_JOB_POLICIES",
    "GRAPH_BATCH_TABLES",
    "RlsPolicy",
    "SOURCE_LIFECYCLE_POLICIES",
    "SOURCE_LIFECYCLE_TABLES",
    "SOURCE_LIFECYCLE_TABLE_GRANTS",
    "SOURCE_LIFECYCLE_UPDATE_COLUMNS",
    "cells_policy_statements",
    "cells_update_grant_sql",
    "graph_enrichment_job_policy_statements",
    "graph_batch_policy_statements",
    "source_lifecycle_policy_statements",
    "source_lifecycle_update_grant_sql",
)
