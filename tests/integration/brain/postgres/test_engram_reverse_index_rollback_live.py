"""Live PostgreSQL rollback proof for late Engram reverse-index writes."""

from __future__ import annotations

from collections.abc import AsyncGenerator
from contextlib import asynccontextmanager
from uuid import UUID, uuid4

import pytest
from contextunity.brain.engrams.edge_evidence_receipts import EngramVerifiedSubject
from contextunity.brain.storage.postgres import PostgresBrainStore
from contextunity.brain.storage.postgres.store.helpers import fetch_all
from contextunity.core import ContextToken
from contextunity.core.authz.context import VerifiedAuthContext
from contextunity.core.engrams import (
    ArchiveEngramInput,
    EngramEvidenceUuidRef,
    EngramKind,
    ProposeEngramInput,
    RejectEngramInput,
)
from contextunity.core.permissions import Permissions
from contextunity.core.tokens import ProjectBound, TokenBuilder
from psycopg import AsyncConnection, errors, sql

from services.brain.tests.engram_evidence_test_support import TENANT_ID, USER_ID, engram_command, source_cell_id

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
        agent_id="engram-rollback-postgres-live",
    )
    auth_context = VerifiedAuthContext.from_token(
        token, "engram-rollback-postgres-live", project_binding=project, active_tenant=tenant_id
    )
    return EngramVerifiedSubject.from_auth_context(auth_context, tenant_id=tenant_id)


def _count(value: object) -> int:
    assert isinstance(value, int)
    return value


async def _engram_counts(store: PostgresBrainStore) -> tuple[int, int, int, int, int, int, int]:
    async with await store.tenant_connection(TENANT_ID, USER_ID) as connection:
        rows = await fetch_all(
            connection,
            """
            SELECT
                (SELECT COUNT(*)::integer FROM engrams) AS engrams,
                (SELECT COUNT(*)::integer FROM engram_revisions) AS revisions,
                (SELECT COUNT(*)::integer FROM engram_links) AS links,
                (SELECT COUNT(*)::integer FROM engram_evidence) AS evidence,
                (SELECT COUNT(*)::integer FROM engram_dependencies) AS dependencies,
                (SELECT COUNT(*)::integer FROM engram_replays) AS replays,
                (SELECT COUNT(*)::integer FROM engram_transitions) AS transitions
            """,
            {},
        )
    assert len(rows) == 1
    row = rows[0]
    return (
        _count(row.get("engrams")),
        _count(row.get("revisions")),
        _count(row.get("links")),
        _count(row.get("evidence")),
        _count(row.get("dependencies")),
        _count(row.get("replays")),
        _count(row.get("transitions")),
    )


@asynccontextmanager
async def _late_child_failure(
    dsn: str,
    schema: str,
    *,
    table: str,
) -> AsyncGenerator[None, None]:
    connection = await AsyncConnection.connect(dsn, autocommit=True)
    try:
        await connection.execute(sql.SQL("SET search_path TO {}, public").format(sql.Identifier(schema)))
        await connection.execute(
            """
            CREATE FUNCTION test_fail_late_engram_child()
            RETURNS trigger LANGUAGE plpgsql AS $$
            BEGIN
                RAISE EXCEPTION 'late Engram child failure';
            END
            $$
            """
        )
        await connection.execute(
            sql.SQL(
                "CREATE TRIGGER test_fail_late_engram_child_trigger "
                "BEFORE INSERT ON {} FOR EACH ROW EXECUTE FUNCTION test_fail_late_engram_child()"
            ).format(sql.Identifier(table))
        )
        yield
    finally:
        try:
            await connection.execute(
                sql.SQL("DROP TRIGGER IF EXISTS test_fail_late_engram_child_trigger ON {}").format(
                    sql.Identifier(table)
                )
            )
            await connection.execute("DROP FUNCTION IF EXISTS test_fail_late_engram_child()")
        finally:
            await connection.close()


@pytest.mark.asyncio
async def test_postgres_curation_replay_failure_rolls_back_reverse_index_rows(
    postgres_store: PostgresBrainStore, brain_test_dsn: str
) -> None:
    cell_id = await source_cell_id(postgres_store)
    async with _late_child_failure(brain_test_dsn, postgres_store.schema, table="engram_replays"):
        with pytest.raises(errors.RaiseException, match="late Engram child failure"):
            await postgres_store.curate_engram(
                subject=_subject(TENANT_ID, USER_ID, "project"),
                tenant_id=TENANT_ID,
                user_id=USER_ID,
                project_id="project",
                command=engram_command(cell_id),
            )

    assert await _engram_counts(postgres_store) == (0, 0, 0, 0, 0, 0, 0)


@pytest.mark.asyncio
async def test_postgres_supersession_transition_failure_rolls_back_predecessor_and_children(
    postgres_store: PostgresBrainStore, brain_test_dsn: str
) -> None:
    cell_id = await source_cell_id(postgres_store)
    original = await postgres_store.curate_engram(
        subject=_subject(TENANT_ID, USER_ID, "project"),
        tenant_id=TENANT_ID,
        user_id=USER_ID,
        project_id="project",
        command=engram_command(cell_id),
    )
    before = await _engram_counts(postgres_store)

    async with _late_child_failure(brain_test_dsn, postgres_store.schema, table="engram_transitions"):
        with pytest.raises(errors.RaiseException, match="late Engram child failure"):
            await postgres_store.curate_engram(
                subject=_subject(TENANT_ID, USER_ID, "project"),
                tenant_id=TENANT_ID,
                user_id=USER_ID,
                project_id="project",
                command=engram_command(
                    cell_id,
                    operation_id=uuid4(),
                    markdown="# corrected rollback",
                ).model_copy(
                    update={
                        "previous_engram_id": original.engram_id,
                        "expected_revision": original.revision,
                    }
                ),
            )

    assert await _engram_counts(postgres_store) == before
    async with await postgres_store.tenant_connection(TENANT_ID, USER_ID) as connection:
        rows = await fetch_all(
            connection,
            """
            SELECT aggregate_revision, lifecycle, eligibility FROM engrams
            WHERE engram_id::text = %(engram_id)s
            """,
            {"engram_id": str(original.engram_id)},
        )
    assert rows == [{"aggregate_revision": 1, "lifecycle": "active", "eligibility": "provisional"}]


def _proposal(cell_id: UUID) -> ProposeEngramInput:
    return ProposeEngramInput(
        operation_id=uuid4(),
        markdown="# rollback draft",
        kind=EngramKind.RUNBOOK,
        linked_cell_ids=(cell_id,),
        evidence_refs=(EngramEvidenceUuidRef(kind="brain_cell", id=cell_id),),
        submitted_confidence=0.8,
    )


@pytest.mark.asyncio
@pytest.mark.parametrize(
    ("transition", "lifecycle", "eligibility"),
    (
        ("archive", "active", "provisional"),
        ("reject", "draft", "review_required"),
    ),
)
async def test_postgres_terminal_transition_insert_failure_rolls_back_aggregate_and_children(
    postgres_store: PostgresBrainStore,
    brain_test_dsn: str,
    transition: str,
    lifecycle: str,
    eligibility: str,
) -> None:
    cell_id = await source_cell_id(postgres_store)
    if transition == "archive":
        original = await postgres_store.curate_engram(
            subject=_subject(TENANT_ID, USER_ID, "project"),
            tenant_id=TENANT_ID,
            user_id=USER_ID,
            project_id="project",
            command=engram_command(cell_id),
        )
        command = ArchiveEngramInput(
            operation_id=uuid4(), engram_id=original.engram_id, expected_revision=original.revision
        )
        before = await _engram_counts(postgres_store)
        async with _late_child_failure(brain_test_dsn, postgres_store.schema, table="engram_transitions"):
            with pytest.raises(errors.RaiseException, match="late Engram child failure"):
                await postgres_store.archive_engram(
                    tenant_id=TENANT_ID,
                    user_id=USER_ID,
                    project_id="project",
                    command=command,
                )
    else:
        original = await postgres_store.propose_engram(
            subject=_subject(TENANT_ID, USER_ID, "project"),
            tenant_id=TENANT_ID,
            user_id=USER_ID,
            project_id="project",
            proposal=_proposal(cell_id),
        )
        command = RejectEngramInput(
            operation_id=uuid4(), engram_id=original.engram_id, expected_revision=original.revision
        )
        before = await _engram_counts(postgres_store)
        async with _late_child_failure(brain_test_dsn, postgres_store.schema, table="engram_transitions"):
            with pytest.raises(errors.RaiseException, match="late Engram child failure"):
                await postgres_store.reject_engram(
                    tenant_id=TENANT_ID,
                    user_id=USER_ID,
                    project_id="project",
                    command=command,
                )

    assert await _engram_counts(postgres_store) == before
    async with await postgres_store.tenant_connection(TENANT_ID, USER_ID) as connection:
        rows = await fetch_all(
            connection,
            """
            SELECT aggregate_revision, lifecycle, eligibility FROM engrams
            WHERE engram_id::text = %(engram_id)s
            """,
            {"engram_id": str(original.engram_id)},
        )
    assert rows == [{"aggregate_revision": 1, "lifecycle": lifecycle, "eligibility": eligibility}]
