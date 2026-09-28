"""Live PostgreSQL RLS proof for every durable Engram table."""

from __future__ import annotations

from uuid import uuid4

import pytest
from contextunity.brain.engrams.edge_evidence_receipts import EngramVerifiedSubject
from contextunity.brain.storage.postgres import PostgresBrainStore
from contextunity.brain.storage.postgres.store.helpers import fetch_all
from contextunity.core import ContextToken
from contextunity.core.authz.context import VerifiedAuthContext
from contextunity.core.permissions import Permissions
from contextunity.core.tokens import ProjectBound, TokenBuilder

from services.brain.tests.engram_source_purge_support import (
    apply_source,
    command,
)

pytestmark = [pytest.mark.integration, pytest.mark.integration_live]


def _subject(tenant_id: str, user_id: str, project_id: str) -> EngramVerifiedSubject:
    project = ProjectBound(project_id)
    token: ContextToken = TokenBuilder().mint_root(
        user_ctx={},
        permissions=(Permissions.BRAIN_WRITE,),
        ttl_s=60,
        project_binding=project,
        allowed_tenants=(tenant_id,),
        user_id=user_id,
        agent_id="engram-rls-postgres-live",
    )
    auth_context = VerifiedAuthContext.from_token(
        token, "engram-rls-postgres-live", project_binding=project, active_tenant=tenant_id
    )
    return EngramVerifiedSubject.from_auth_context(auth_context, tenant_id=tenant_id)


_ENGRAM_TABLES = (
    "engrams",
    "engram_revisions",
    "engram_links",
    "engram_evidence",
    "engram_dependencies",
    "engram_replays",
    "engram_operations",
    "engram_transitions",
)


async def _table_counts(store: PostgresBrainStore, tenant_id: str) -> dict[str, int]:
    async with await store.tenant_connection(tenant_id, "operator") as connection:
        rows = await fetch_all(
            connection,
            """SELECT
                (SELECT COUNT(*)::integer FROM engrams) AS engrams,
                (SELECT COUNT(*)::integer FROM engram_revisions) AS engram_revisions,
                (SELECT COUNT(*)::integer FROM engram_links) AS engram_links,
                (SELECT COUNT(*)::integer FROM engram_evidence) AS engram_evidence,
                (SELECT COUNT(*)::integer FROM engram_dependencies) AS engram_dependencies,
                (SELECT COUNT(*)::integer FROM engram_replays) AS engram_replays,
                (SELECT COUNT(*)::integer FROM engram_operations) AS engram_operations,
                (SELECT COUNT(*)::integer FROM engram_transitions) AS engram_transitions""",
            {},
        )
    assert len(rows) == 1
    values = rows[0]
    counts = {table: values.get(table) for table in _ENGRAM_TABLES}
    assert all(isinstance(count, int) for count in counts.values())
    return {table: count for table, count in counts.items() if isinstance(count, int)}


@pytest.mark.asyncio
async def test_brain_app_rls_fences_every_engram_table_in_one_active_transaction(
    postgres_store: PostgresBrainStore, brain_test_dsn: str
) -> None:
    """Keep tenant A active while tenant-B writes prove every USING/WITH CHECK fence."""
    from psycopg import AsyncConnection, errors, sql

    tenant_a = f"engram-rls-a-{uuid4().hex}"
    tenant_b = f"engram-rls-b-{uuid4().hex}"
    _, _, cell_a = await apply_source(postgres_store, tenant_id=tenant_a, source_key="rls-a")
    _, _, cell_b = await apply_source(postgres_store, tenant_id=tenant_b, source_key="rls-b")
    _, _, supporting_cell_b = await apply_source(postgres_store, tenant_id=tenant_b, source_key="rls-b-support")
    original_a = await postgres_store.curate_engram(
        subject=_subject(tenant_a, "operator", "project"),
        tenant_id=tenant_a,
        user_id="operator",
        project_id="project",
        command=command(cell_id=cell_a),
    )
    await postgres_store.curate_engram(
        subject=_subject(tenant_a, "operator", "project"),
        tenant_id=tenant_a,
        user_id="operator",
        project_id="project",
        command=command(cell_id=cell_a, previous=original_a.engram_id, revision=original_a.revision),
    )
    original_b = await postgres_store.curate_engram(
        subject=_subject(tenant_b, "operator", "project"),
        tenant_id=tenant_b,
        user_id="operator",
        project_id="project",
        command=command(cell_id=cell_b),
    )
    successor_b = await postgres_store.curate_engram(
        subject=_subject(tenant_b, "operator", "project"),
        tenant_id=tenant_b,
        user_id="operator",
        project_id="project",
        command=command(cell_id=cell_b, previous=original_b.engram_id, revision=original_b.revision),
    )
    before_b = await _table_counts(postgres_store, tenant_b)

    inserts = {
        "engrams": (
            sql.SQL(
                "INSERT INTO engrams (engram_id, tenant_id, owner_user_id, project_id, current_revision, "
                "aggregate_revision, lifecycle, eligibility) VALUES (%s, %s, 'operator', 'project', 1, 1, "
                "'active', 'provisional')"
            ),
            (uuid4(), tenant_b),
        ),
        "engram_revisions": (
            sql.SQL(
                "INSERT INTO engram_revisions SELECT %s, 2, %s, kind, markdown, content_hash, "
                "source_hash, lifecycle, eligibility, submitted_confidence, confidence, cap_policy_version, "
                "scope_path, visibility, source_visibility, redaction_status, source_type, reviewer_state, "
                "cache_key, cache_scope_mode, cache_scope_path, cache_stability, provenance, created_at "
                "FROM engram_revisions WHERE tenant_id = %s AND engram_id = %s AND revision = 1"
            ),
            (original_b.engram_id, tenant_b, tenant_a, original_a.engram_id),
        ),
        "engram_links": (
            sql.SQL("INSERT INTO engram_links (engram_id, revision, tenant_id, cell_id) VALUES (%s, 1, %s, %s)"),
            (original_b.engram_id, tenant_b, supporting_cell_b),
        ),
        "engram_evidence": (
            sql.SQL(
                "INSERT INTO engram_evidence SELECT %s, 1, %s, 1, reference_json "
                "FROM engram_evidence WHERE tenant_id = %s AND engram_id = %s AND revision = 1 AND ordinal = 0"
            ),
            (original_b.engram_id, tenant_b, tenant_a, original_a.engram_id),
        ),
        "engram_dependencies": (
            sql.SQL(
                "INSERT INTO engram_dependencies SELECT %s, 1, %s, project_id, dependency_kind, "
                "dependency_id, source_id, source_revision_id, source_content_hash, source_manifest_hash, "
                "edge_revision_id, content_hash, source_cell_id, target_cell_id FROM engram_dependencies "
                "WHERE tenant_id = %s AND engram_id = %s AND revision = 1"
            ),
            (original_b.engram_id, tenant_b, tenant_a, original_a.engram_id),
        ),
        "engram_replays": (
            sql.SQL(
                "INSERT INTO engram_replays (tenant_id, owner_user_id, project_id, operation_id, request_digest, "
                "engram_id, revision) VALUES (%s, 'operator', 'project', %s, 'rls-replay', %s, 1)"
            ),
            (tenant_b, uuid4(), original_b.engram_id),
        ),
        "engram_operations": (
            sql.SQL(
                "INSERT INTO engram_operations (tenant_id, owner_kind, owner_id, owner_user_id, "
                "producer_project_id, operation_id, operation_kind, request_digest, engram_id, "
                "outcome_revision) VALUES (%s, 'user', 'operator', 'operator', 'project', %s, "
                "'curate', 'rls-operation', %s, 1)"
            ),
            (tenant_b, uuid4(), original_b.engram_id),
        ),
        "engram_transitions": (
            sql.SQL(
                "INSERT INTO engram_transitions (engram_id, revision, tenant_id, operation_id, request_digest, "
                "transition, expected_revision, previous_lifecycle, previous_eligibility, lifecycle, eligibility, "
                "successor_engram_id) VALUES (%s, 3, %s, %s, 'rls-transition', 'supersede', 2, 'active', "
                "'provisional', 'superseded', 'provisional', %s)"
            ),
            (original_b.engram_id, tenant_b, uuid4(), successor_b.engram_id),
        ),
    }

    async with await AsyncConnection.connect(brain_test_dsn) as connection:
        await connection.execute(sql.SQL("SET search_path TO {}, public").format(sql.Identifier(postgres_store.schema)))
        await connection.execute("SET LOCAL ROLE brain_app")
        await connection.execute("SELECT set_config('app.current_tenant', %s, true)", (tenant_a,))
        for table in _ENGRAM_TABLES:
            visible = await connection.execute(sql.SQL("SELECT COUNT(*) FROM {}").format(sql.Identifier(table)))
            visible_count = await visible.fetchone()
            assert visible_count is not None and visible_count[0] > 0
            update = await connection.execute(
                sql.SQL("UPDATE {} SET tenant_id = tenant_id").format(sql.Identifier(table))
            )
            assert update.rowcount == visible_count[0]
            statement, values = inserts[table]
            await connection.execute("SAVEPOINT tenant_b_insert")
            with pytest.raises(errors.InsufficientPrivilege, match="row-level security"):
                await connection.execute(statement, values)
            await connection.execute("ROLLBACK TO SAVEPOINT tenant_b_insert")
    assert await _table_counts(postgres_store, tenant_b) == before_b
