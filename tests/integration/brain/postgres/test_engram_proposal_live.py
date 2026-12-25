"""Real PostgreSQL/RLS parity for review-required Engram proposals."""

from __future__ import annotations

from collections.abc import AsyncGenerator
from contextlib import asynccontextmanager
from uuid import UUID, uuid4

import pytest
import pytest_asyncio
from contextunity.brain.core.exceptions import BrainValidationError
from contextunity.brain.engrams.edge_evidence_receipts import EngramVerifiedSubject
from contextunity.brain.storage.postgres import PostgresBrainStore
from contextunity.brain.storage.postgres.store.helpers import fetch_all
from contextunity.core import ContextToken
from contextunity.core.authz.context import VerifiedAuthContext
from contextunity.core.engrams import (
    EngramEvidenceRef,
    EngramEvidenceUuidRef,
    EngramKind,
    EngramQuery,
    ProposeEngramInput,
)
from contextunity.core.permissions import Permissions
from contextunity.core.tokens import ProjectBound, TokenBuilder
from psycopg import AsyncConnection, errors, sql

from services.brain.tests.engram_evidence_test_support import (
    TENANT_ID,
    USER_ID,
    advance_edge,
    advance_source_cell,
    create_edge,
    delete_source_cell,
    source_cell,
    source_cell_id,
)

from .support import migrated_postgres_store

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
        agent_id="engram-proposal-postgres-live",
    )
    auth_context = VerifiedAuthContext.from_token(
        token, "engram-proposal-postgres-live", project_binding=project, active_tenant=tenant_id
    )
    return EngramVerifiedSubject.from_auth_context(auth_context, tenant_id=tenant_id)


@pytest_asyncio.fixture
async def postgres_store(brain_test_dsn: str) -> AsyncGenerator[PostgresBrainStore, None]:
    async with migrated_postgres_store(brain_test_dsn, f"engram_proposal_{uuid4().hex}") as store:
        yield store


def _proposal(
    cell_id: UUID,
    *,
    operation_id: UUID | None = None,
    markdown: str = "# review draft",
    evidence_refs: tuple[EngramEvidenceRef, ...] | None = None,
) -> ProposeEngramInput:
    return ProposeEngramInput(
        operation_id=operation_id or uuid4(),
        markdown=markdown,
        kind=EngramKind.RUNBOOK,
        linked_cell_ids=(cell_id,),
        evidence_refs=evidence_refs or (EngramEvidenceUuidRef(kind="brain_cell", id=cell_id),),
        submitted_confidence=0.8,
    )


async def _engram_counts(store: PostgresBrainStore, *, tenant_id: str) -> tuple[int, int, int, int, int, int, int]:
    """Read all aggregate, child, replay, and history tables through RLS."""
    async with await store.tenant_connection(tenant_id) as connection:
        counts: list[int] = []
        for table in (
            "engrams",
            "engram_revisions",
            "engram_links",
            "engram_evidence",
            "engram_dependencies",
            "engram_replays",
            "engram_transitions",
        ):
            rows = await fetch_all(connection, f"SELECT COUNT(*)::integer AS count FROM {table}", {})
            assert len(rows) == 1
            value = rows[0].get("count")
            assert isinstance(value, int)
            counts.append(value)
    assert len(counts) == 7
    return counts[0], counts[1], counts[2], counts[3], counts[4], counts[5], counts[6]


@asynccontextmanager
async def _engram_replay_failure_trigger(dsn: str, schema: str, tenant_id: str) -> AsyncGenerator[None, None]:
    """Install a later-child failure trigger and always remove it afterward."""
    connection = await AsyncConnection.connect(dsn, autocommit=True)
    try:
        await connection.execute(sql.SQL("SET search_path TO {}, public").format(sql.Identifier(schema)))
        await connection.execute(
            sql.SQL(
                """
                CREATE OR REPLACE FUNCTION test_fail_engram_replay()
                RETURNS trigger LANGUAGE plpgsql AS $$
                BEGIN
                    IF NEW.tenant_id = {} THEN
                        RAISE EXCEPTION 'late Engram child failure';
                    END IF;
                    RETURN NEW;
                END
                $$
                """
            ).format(sql.Literal(tenant_id))
        )
        await connection.execute(
            """
                CREATE TRIGGER test_fail_engram_replay_trigger
                BEFORE INSERT ON engram_replays
                FOR EACH ROW EXECUTE FUNCTION test_fail_engram_replay()
            """
        )
        yield
    finally:
        try:
            await connection.execute("DROP TRIGGER IF EXISTS test_fail_engram_replay_trigger ON engram_replays")
            await connection.execute("DROP FUNCTION IF EXISTS test_fail_engram_replay()")
        finally:
            await connection.close()


@pytest.mark.asyncio
async def test_postgres_proposal_replays_durable_draft_without_default_read_visibility(
    postgres_store: PostgresBrainStore,
) -> None:
    cell_id = await source_cell_id(postgres_store)
    proposal = _proposal(cell_id)

    created = await postgres_store.propose_engram(
        subject=_subject(TENANT_ID, USER_ID, "platform"),
        tenant_id=TENANT_ID,
        user_id=USER_ID,
        project_id="platform",
        proposal=proposal,
    )
    replayed = await postgres_store.propose_engram(
        subject=_subject(TENANT_ID, USER_ID, "platform"),
        tenant_id=TENANT_ID,
        user_id=USER_ID,
        project_id="platform",
        proposal=proposal,
    )
    second = await postgres_store.propose_engram(
        subject=_subject(TENANT_ID, USER_ID, "platform"),
        tenant_id=TENANT_ID,
        user_id=USER_ID,
        project_id="platform",
        proposal=_proposal(cell_id),
    )

    assert replayed == created
    assert second.engram_id != created.engram_id
    assert created.materialization_state == "draft"
    assert created.governance_state == "review_required"
    assert created.eligibility.eligible is False
    assert created.eligibility.reason == "review_required"
    assert (
        await postgres_store.get_engram(
            subject=_subject(TENANT_ID, USER_ID, "platform"),
            tenant_id=TENANT_ID,
            user_id=USER_ID,
            project_id="platform",
            engram_id=str(created.engram_id),
        )
        is None
    )
    assert (
        await postgres_store.query_engrams(
            subject=_subject(TENANT_ID, USER_ID, "platform"),
            tenant_id=TENANT_ID,
            user_id=USER_ID,
            project_id="platform",
            query=EngramQuery(),
        )
        == ()
    )


@pytest.mark.asyncio
async def test_postgres_proposal_replays_same_digest_after_reopen(
    postgres_store: PostgresBrainStore, brain_test_dsn: str
) -> None:
    cell_id = await source_cell_id(postgres_store)
    proposal = _proposal(cell_id)
    created = await postgres_store.propose_engram(
        subject=_subject(TENANT_ID, USER_ID, "platform"),
        tenant_id=TENANT_ID,
        user_id=USER_ID,
        project_id="platform",
        proposal=proposal,
    )
    before = await _engram_counts(postgres_store, tenant_id=TENANT_ID)
    schema = postgres_store.schema
    await postgres_store.close()
    reopened = PostgresBrainStore(dsn=brain_test_dsn, schema=schema, pool_min_size=1, pool_max_size=1)
    try:
        await reopened.ensure_schema()
        replayed = await reopened.propose_engram(
            subject=_subject(TENANT_ID, USER_ID, "platform"),
            tenant_id=TENANT_ID,
            user_id=USER_ID,
            project_id="platform",
            proposal=proposal,
        )
        assert replayed == created
        assert await _engram_counts(reopened, tenant_id=TENANT_ID) == before
    finally:
        await reopened.close()


@pytest.mark.asyncio
async def test_postgres_proposal_changed_digest_conflict_does_not_mutate(
    postgres_store: PostgresBrainStore,
) -> None:
    cell_id = await source_cell_id(postgres_store)
    operation_id = uuid4()
    await postgres_store.propose_engram(
        subject=_subject(TENANT_ID, USER_ID, "platform"),
        tenant_id=TENANT_ID,
        user_id=USER_ID,
        project_id="platform",
        proposal=_proposal(cell_id, operation_id=operation_id),
    )
    before = await _engram_counts(postgres_store, tenant_id=TENANT_ID)
    with pytest.raises(BrainValidationError, match="different request"):
        await postgres_store.propose_engram(
            subject=_subject(TENANT_ID, USER_ID, "platform"),
            tenant_id=TENANT_ID,
            user_id=USER_ID,
            project_id="platform",
            proposal=_proposal(cell_id, operation_id=operation_id, markdown="# changed"),
        )
    assert await _engram_counts(postgres_store, tenant_id=TENANT_ID) == before


@pytest.mark.asyncio
async def test_postgres_proposal_rejects_mismatched_verified_subject_for_new_and_replay(
    postgres_store: PostgresBrainStore,
) -> None:
    proposal = _proposal(await source_cell_id(postgres_store))
    subject = _subject(TENANT_ID, USER_ID, "platform")
    await postgres_store.propose_engram(
        subject=subject, tenant_id=TENANT_ID, user_id=USER_ID, project_id="platform", proposal=proposal
    )
    before = await _engram_counts(postgres_store, tenant_id=TENANT_ID)
    mismatch = _subject(TENANT_ID, "different-user", "platform")

    for candidate in (proposal, proposal.model_copy(update={"operation_id": uuid4()})):
        with pytest.raises(BrainValidationError, match="verified subject"):
            await postgres_store.propose_engram(
                subject=mismatch,
                tenant_id=TENANT_ID,
                user_id=USER_ID,
                project_id="platform",
                proposal=candidate,
            )
        assert await _engram_counts(postgres_store, tenant_id=TENANT_ID) == before


@pytest.mark.asyncio
async def test_postgres_proposal_late_replay_failure_rolls_back_all_rows(
    postgres_store: PostgresBrainStore, brain_test_dsn: str
) -> None:
    cell_id = await source_cell_id(postgres_store)
    before = await _engram_counts(postgres_store, tenant_id=TENANT_ID)
    async with _engram_replay_failure_trigger(brain_test_dsn, postgres_store.schema, TENANT_ID):
        with pytest.raises(errors.RaiseException, match="late Engram child failure"):
            await postgres_store.propose_engram(
                subject=_subject(TENANT_ID, USER_ID, "platform"),
                tenant_id=TENANT_ID,
                user_id=USER_ID,
                project_id="platform",
                proposal=_proposal(cell_id),
            )
    assert await _engram_counts(postgres_store, tenant_id=TENANT_ID) == before


@pytest.mark.asyncio
async def test_postgres_rls_isolates_tenant_engram_aggregates(
    postgres_store: PostgresBrainStore,
) -> None:
    tenant_a = f"engram-rls-a-{uuid4().hex}"
    foreign_tenant = f"engram-rls-foreign-{uuid4().hex}"
    source_a = await source_cell(postgres_store, tenant_id=tenant_a, user_id=None, visibility="tenant")
    created_a = await postgres_store.propose_engram(
        subject=_subject(tenant_a, "operator-a", "platform"),
        tenant_id=tenant_a,
        user_id="operator-a",
        project_id="platform",
        proposal=_proposal(source_a.cell_id),
    )

    assert await _engram_counts(postgres_store, tenant_id=tenant_a) == (1, 1, 1, 1, 1, 1, 0)
    assert await _engram_counts(postgres_store, tenant_id=foreign_tenant) == (0, 0, 0, 0, 0, 0, 0)
    assert (
        await postgres_store.get_engram(
            subject=_subject(foreign_tenant, "operator-foreign", "platform"),
            tenant_id=foreign_tenant,
            user_id="operator-foreign",
            project_id="platform",
            engram_id=str(created_a.engram_id),
        )
        is None
    )


@pytest.mark.asyncio
async def test_postgres_same_digest_replay_denies_stale_source_head(
    postgres_store: PostgresBrainStore,
) -> None:
    source = await source_cell(postgres_store)
    proposal = _proposal(source.cell_id)
    await postgres_store.propose_engram(
        subject=_subject(TENANT_ID, USER_ID, "platform"),
        tenant_id=TENANT_ID,
        user_id=USER_ID,
        project_id="platform",
        proposal=proposal,
    )
    await advance_source_cell(postgres_store, source)
    before = await _engram_counts(postgres_store, tenant_id=TENANT_ID)
    with pytest.raises(BrainValidationError, match="current through its source manifest"):
        await postgres_store.propose_engram(
            subject=_subject(TENANT_ID, USER_ID, "platform"),
            tenant_id=TENANT_ID,
            user_id=USER_ID,
            project_id="platform",
            proposal=proposal,
        )
    assert await _engram_counts(postgres_store, tenant_id=TENANT_ID) == before
    with pytest.raises(BrainValidationError, match="current through its source manifest"):
        await postgres_store.propose_engram(
            subject=_subject(TENANT_ID, USER_ID, "platform"),
            tenant_id=TENANT_ID,
            user_id=USER_ID,
            project_id="platform",
            proposal=proposal.model_copy(update={"operation_id": uuid4()}),
        )
    assert await _engram_counts(postgres_store, tenant_id=TENANT_ID) == before


@pytest.mark.asyncio
async def test_postgres_same_digest_replay_denies_deleted_source(
    postgres_store: PostgresBrainStore,
) -> None:
    source = await source_cell(postgres_store)
    proposal = _proposal(source.cell_id)
    await postgres_store.propose_engram(
        subject=_subject(TENANT_ID, USER_ID, "platform"),
        tenant_id=TENANT_ID,
        user_id=USER_ID,
        project_id="platform",
        proposal=proposal,
    )
    await delete_source_cell(postgres_store, source)
    before = await _engram_counts(postgres_store, tenant_id=TENANT_ID)
    with pytest.raises(BrainValidationError, match="current through its source manifest"):
        await postgres_store.propose_engram(
            subject=_subject(TENANT_ID, USER_ID, "platform"),
            tenant_id=TENANT_ID,
            user_id=USER_ID,
            project_id="platform",
            proposal=proposal,
        )
    assert await _engram_counts(postgres_store, tenant_id=TENANT_ID) == before
    with pytest.raises(BrainValidationError, match="current through its source manifest"):
        await postgres_store.propose_engram(
            subject=_subject(TENANT_ID, USER_ID, "platform"),
            tenant_id=TENANT_ID,
            user_id=USER_ID,
            project_id="platform",
            proposal=proposal.model_copy(update={"operation_id": uuid4()}),
        )
    assert await _engram_counts(postgres_store, tenant_id=TENANT_ID) == before


@pytest.mark.asyncio
async def test_postgres_same_digest_replay_denies_stale_edge_head(
    postgres_store: PostgresBrainStore,
) -> None:
    source = await source_cell(postgres_store, user_id=None, visibility="tenant")
    target = await source_cell(postgres_store, user_id=None, visibility="tenant")
    edge = await create_edge(
        postgres_store,
        tenant_id=TENANT_ID,
        source_cell_id=source.cell_id,
        target_cell_id=target.cell_id,
    )
    proposal = _proposal(source.cell_id, evidence_refs=(edge.evidence_ref(),))
    await postgres_store.propose_engram(
        subject=_subject(TENANT_ID, USER_ID, "platform"),
        tenant_id=TENANT_ID,
        user_id=USER_ID,
        project_id="platform",
        proposal=proposal,
    )
    await advance_edge(postgres_store, edge)
    before = await _engram_counts(postgres_store, tenant_id=TENANT_ID)
    with pytest.raises(BrainValidationError, match="CellEdge evidence"):
        await postgres_store.propose_engram(
            subject=_subject(TENANT_ID, USER_ID, "platform"),
            tenant_id=TENANT_ID,
            user_id=USER_ID,
            project_id="platform",
            proposal=proposal,
        )
    assert await _engram_counts(postgres_store, tenant_id=TENANT_ID) == before
    with pytest.raises(BrainValidationError, match="CellEdge evidence"):
        await postgres_store.propose_engram(
            subject=_subject(TENANT_ID, USER_ID, "platform"),
            tenant_id=TENANT_ID,
            user_id=USER_ID,
            project_id="platform",
            proposal=proposal.model_copy(update={"operation_id": uuid4()}),
        )
    assert await _engram_counts(postgres_store, tenant_id=TENANT_ID) == before
