"""Live PostgreSQL proof for internal terminal Engram curation transitions."""

from __future__ import annotations

from uuid import UUID, uuid4

import pytest
from contextunity.brain.core.exceptions import BrainValidationError
from contextunity.brain.engrams import EngramCurator, EngramPolicySettings
from contextunity.brain.engrams.edge_evidence_receipts import EngramVerifiedSubject
from contextunity.brain.storage.postgres import PostgresBrainStore
from contextunity.brain.storage.postgres.store.helpers import fetch_all
from contextunity.core import ContextToken
from contextunity.core.authz.context import VerifiedAuthContext
from contextunity.core.engrams import (
    ArchiveEngramInput,
    EngramEvidenceUuidRef,
    EngramHistoryQuery,
    EngramKind,
    EngramQuery,
    ProposeEngramInput,
    RejectEngramInput,
)
from contextunity.core.permissions import Permissions
from contextunity.core.tokens import ProjectBound, TokenBuilder

from services.brain.tests.engram_evidence_test_support import USER_ID, engram_command, source_cell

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
        agent_id="engram-admin-postgres-live",
    )
    auth_context = VerifiedAuthContext.from_token(
        token, "engram-admin-postgres-live", project_binding=project, active_tenant=tenant_id
    )
    return EngramVerifiedSubject.from_auth_context(auth_context, tenant_id=tenant_id)


def _curator(store: PostgresBrainStore) -> EngramCurator:
    return EngramCurator(storage=store, settings=EngramPolicySettings(enabled=True, policy_version="test/v1"))


def _proposal(cell_id: UUID) -> ProposeEngramInput:
    return ProposeEngramInput(
        operation_id=uuid4(),
        markdown="# review-required terminal transition\n",
        kind=EngramKind.RUNBOOK,
        linked_cell_ids=(cell_id,),
        evidence_refs=(EngramEvidenceUuidRef(kind="brain_cell", id=cell_id),),
        submitted_confidence=0.8,
    )


async def _transition_count(store: PostgresBrainStore, tenant_id: str, user_id: str) -> int:
    async with await store.tenant_connection(tenant_id, user_id) as conn:
        rows = await fetch_all(
            conn,
            "SELECT COUNT(*)::integer AS count FROM engram_transitions WHERE tenant_id = %(tenant_id)s",
            {"tenant_id": tenant_id},
        )
    assert len(rows) == 1
    count = rows[0].get("count")
    assert isinstance(count, int)
    return count


@pytest.mark.asyncio
async def test_postgres_terminal_transitions_are_cas_bound_and_metadata_only(
    postgres_store: PostgresBrainStore,
) -> None:
    tenant_id = f"engram-admin-transition-{uuid4().hex}"
    curator = _curator(postgres_store)
    source = await source_cell(postgres_store, tenant_id=tenant_id, user_id=USER_ID)
    active = await curator.curate_engram_candidate(
        subject=_subject(tenant_id, USER_ID, "project"),
        tenant_id=tenant_id,
        user_id=USER_ID,
        project_id="project",
        command=engram_command(source.cell_id),
    )
    archive = ArchiveEngramInput(operation_id=uuid4(), engram_id=active.engram_id, expected_revision=active.revision)
    archived = await curator.archive_engram(tenant_id=tenant_id, user_id=USER_ID, project_id="project", command=archive)

    assert archived.revision == 2
    assert archived.materialization_state.value == "archived"
    assert (
        await curator.archive_engram(tenant_id=tenant_id, user_id=USER_ID, project_id="project", command=archive)
        == archived
    )
    assert (
        await curator.get_engram(
            subject=_subject(tenant_id, USER_ID, "project"),
            tenant_id=tenant_id,
            user_id=USER_ID,
            project_id="project",
            engram_id=str(active.engram_id),
            scope=active.provenance.scope,
        )
        is None
    )
    assert (
        await curator.query_engrams(
            subject=_subject(tenant_id, USER_ID, "project"),
            tenant_id=tenant_id,
            user_id=USER_ID,
            project_id="project",
            query=EngramQuery(),
        )
        == ()
    )
    assert await _transition_count(postgres_store, tenant_id, USER_ID) == 1
    async with await postgres_store.tenant_connection(tenant_id, USER_ID) as conn:
        rows = await fetch_all(
            conn,
            "SELECT transition, revision, expected_revision FROM engram_transitions WHERE tenant_id = %(tenant_id)s",
            {"tenant_id": tenant_id},
        )
    assert rows == [{"transition": "archive", "revision": 2, "expected_revision": 1}]
    with pytest.raises(BrainValidationError, match="different request"):
        await curator.archive_engram(
            tenant_id=tenant_id,
            user_id=USER_ID,
            project_id="project",
            command=archive.model_copy(update={"expected_revision": 2}),
        )


@pytest.mark.asyncio
async def test_postgres_archive_draft_and_reject_require_exact_internal_subject(
    postgres_store: PostgresBrainStore,
) -> None:
    tenant_id = f"engram-admin-draft-{uuid4().hex}"
    curator = _curator(postgres_store)
    source = await source_cell(postgres_store, tenant_id=tenant_id, user_id=USER_ID)
    draft = await curator.propose_engram(
        subject=_subject(tenant_id, USER_ID, "project"),
        tenant_id=tenant_id,
        user_id=USER_ID,
        project_id="project",
        proposal=_proposal(source.cell_id),
    )
    archived = await curator.archive_engram(
        tenant_id=tenant_id,
        user_id=USER_ID,
        project_id="project",
        command=ArchiveEngramInput(operation_id=uuid4(), engram_id=draft.engram_id, expected_revision=1),
    )
    assert archived.materialization_state.value == "archived"

    reject_source = await source_cell(postgres_store, tenant_id=tenant_id, user_id=USER_ID)
    rejected_draft = await curator.propose_engram(
        subject=_subject(tenant_id, USER_ID, "project"),
        tenant_id=tenant_id,
        user_id=USER_ID,
        project_id="project",
        proposal=_proposal(reject_source.cell_id),
    )
    before = await _transition_count(postgres_store, tenant_id, USER_ID)
    active_source = await source_cell(postgres_store, tenant_id=tenant_id, user_id=USER_ID)
    active = await curator.curate_engram_candidate(
        subject=_subject(tenant_id, USER_ID, "project"),
        tenant_id=tenant_id,
        user_id=USER_ID,
        project_id="project",
        command=engram_command(active_source.cell_id),
    )
    for command in (
        RejectEngramInput(operation_id=uuid4(), engram_id=active.engram_id, expected_revision=1),
        RejectEngramInput(operation_id=uuid4(), engram_id=rejected_draft.engram_id, expected_revision=2),
    ):
        with pytest.raises(BrainValidationError):
            await curator.reject_engram(tenant_id=tenant_id, user_id=USER_ID, project_id="project", command=command)
        assert await _transition_count(postgres_store, tenant_id, USER_ID) == before

    subject_command = RejectEngramInput(operation_id=uuid4(), engram_id=rejected_draft.engram_id, expected_revision=1)
    for user_id, project_id in (("other-user", "project"), (USER_ID, "other-project")):
        with pytest.raises(BrainValidationError, match="unavailable"):
            await curator.reject_engram(
                tenant_id=tenant_id, user_id=user_id, project_id=project_id, command=subject_command
            )
        assert await _transition_count(postgres_store, tenant_id, USER_ID) == before

    rejected = await curator.reject_engram(
        tenant_id=tenant_id, user_id=USER_ID, project_id="project", command=subject_command
    )
    assert rejected.materialization_state.value == "rejected"
    assert await _transition_count(postgres_store, tenant_id, USER_ID) == before + 1


@pytest.mark.asyncio
async def test_postgres_history_is_internal_subject_scoped_and_metadata_only(
    postgres_store: PostgresBrainStore,
) -> None:
    tenant_id = f"engram-history-{uuid4().hex}"
    curator = _curator(postgres_store)
    source = await source_cell(postgres_store, tenant_id=tenant_id, user_id=USER_ID)
    original = await curator.curate_engram_candidate(
        subject=_subject(tenant_id, USER_ID, "project"),
        tenant_id=tenant_id,
        user_id=USER_ID,
        project_id="project",
        command=engram_command(source.cell_id),
    )
    successor = await curator.curate_engram_candidate(
        subject=_subject(tenant_id, USER_ID, "project"),
        tenant_id=tenant_id,
        user_id=USER_ID,
        project_id="project",
        command=engram_command(source.cell_id).model_copy(
            update={
                "markdown": "# corrected PostgreSQL history",
                "previous_engram_id": original.engram_id,
                "expected_revision": original.revision,
            }
        ),
    )

    history = await postgres_store.get_engram_history(
        subject=_subject(tenant_id, USER_ID, "project"),
        tenant_id=tenant_id,
        user_id=USER_ID,
        project_id="project",
        engram_id=str(original.engram_id),
        query=EngramHistoryQuery(),
    )

    assert [(entry.transition, entry.aggregate_revision) for entry in history] == [
        ("create", 1),
        ("supersede", 2),
    ]
    assert history[1].successor_engram_id == successor.engram_id
    assert set(history[1].model_dump()).isdisjoint({"markdown", "evidence_refs", "provenance", "source_hash"})
    with pytest.raises(BrainValidationError, match="verified subject"):
        await postgres_store.get_engram_history(
            subject=_subject(tenant_id, USER_ID, "project"),
            tenant_id=tenant_id,
            user_id="other-user",
            project_id="project",
            engram_id=str(original.engram_id),
            query=EngramHistoryQuery(),
        )
