"""SQLite proofs for Project/Tenant canonical Engram ownership."""

from __future__ import annotations

import time
from datetime import datetime, timedelta, timezone
from pathlib import Path
from uuid import UUID, uuid4

import pytest
from contextunity.core.authz.context import VerifiedAuthContext
from contextunity.core.engram_audience import ProjectEngramAudience, TenantEngramAudience
from contextunity.core.engram_operations import RecordEngramOperationAttemptRequest
from contextunity.core.engram_resolution import (
    BrainCellResolutionRef,
    ResolveEngramsByEvidenceRefsRequest,
)
from contextunity.core.engram_service_binding import EngramServiceBinding
from contextunity.core.engram_sources import (
    GrantEngramSourceInput,
    RevokeEngramSourceGrantInput,
    SelectEngramSourcesReceipt,
    SelectEngramSourcesRequest,
    SetTenantEngramAuthorityInput,
)
from contextunity.core.engrams import EngramQuery
from contextunity.core.project_binding import ProjectBound
from contextunity.core.search_cells import SearchScope
from contextunity.core.tokens import ContextToken
from services.brain.tests.conftest import EngramSubjectFactory
from services.brain.tests.engram_sqlite_test_support import command, source_managed_cell

from contextunity.brain.core.exceptions import BrainValidationError
from contextunity.brain.engrams import EngramCurator, EngramPolicySettings
from contextunity.brain.engrams.edge_evidence_receipts import EngramVerifiedSubject
from contextunity.brain.engrams.owner import EngramOperationCommit, EngramOwner
from contextunity.brain.storage.sqlite import SqliteBrainStore

_PROJECT_ID = "project-a"
_TENANT_ID = "tenant-a"
pytestmark = [pytest.mark.integration, pytest.mark.inproc]


def _service_subject(
    audience: ProjectEngramAudience | TenantEngramAudience,
    *,
    project_id: str = _PROJECT_ID,
) -> EngramVerifiedSubject:
    now = time.time()
    producer_project_id = project_id
    binding = EngramServiceBinding(
        issuer="contextunity.router",
        service_id="contextunity.router",
        purpose="engram_consolidation",
        tenant_id=_TENANT_ID,
        producer_project_id=producer_project_id,
        audience=audience,
    )
    token = ContextToken(
        token_id=str(uuid4()),
        project_binding=ProjectBound(producer_project_id),
        permissions=("brain:engram:consolidate",),
        allowed_tenants=(_TENANT_ID,),
        exp_unix=now + 60,
        iat=now,
        service_binding=binding,
    )
    auth_context = VerifiedAuthContext.from_token(
        token,
        "verified-service-token",
        caller_kind="service",
        active_tenant=_TENANT_ID,
    )
    return EngramVerifiedSubject.from_auth_context(auth_context, tenant_id=_TENANT_ID)


async def _reserve_operation(
    store: SqliteBrainStore,
    *,
    audience: ProjectEngramAudience | TenantEngramAudience,
    source_id: UUID,
    source_revision_id: UUID,
    producer_project_id: str = _PROJECT_ID,
) -> tuple[EngramOwner, SelectEngramSourcesReceipt, UUID, str]:
    """Grant one source, freeze its selection, and persist the running receipt."""
    owner = EngramOwner.from_audience(audience, producer_project_id=producer_project_id)
    if audience.kind == "tenant":
        await store.set_tenant_engram_authority(
            command=SetTenantEngramAuthorityInput(
                tenant_id=_TENANT_ID,
                publisher_project_id=producer_project_id,
                expected_revision=0,
            ),
            actor_user_id="admin-a",
            actor_project_id="admin-project",
        )
    grant = GrantEngramSourceInput(
        tenant_id=_TENANT_ID,
        audience_kind=audience.kind,
        audience_id=audience.project_id if audience.kind == "project" else audience.tenant_id,
        source_kind="cell_source",
        source_id=str(source_id),
        source_revision_id=str(source_revision_id),
        expected_revision=0,
    )
    await store.grant_engram_source(
        command=grant,
        actor_user_id="admin-a",
        actor_project_id=producer_project_id,
    )
    now = datetime.now(timezone.utc)
    selection = await store.select_engram_sources(
        request=SelectEngramSourcesRequest(
            audience=audience,
            accepted_at_start=now - timedelta(days=2),
            accepted_at_end=now + timedelta(days=2),
            max_source_refs=16,
        ),
        producer_project_id=producer_project_id,
    )
    assert len(selection.cells) == 1
    operation_id = uuid4()
    input_digest = "a" * 64
    await store.record_engram_operation_attempt(
        owner=owner,
        request=RecordEngramOperationAttemptRequest(
            operation_id=operation_id,
            audience=audience,
            input_digest_version=2,
            input_digest=input_digest,
            selection=selection,
            previous_engram_id=None,
            expected_revision=None,
            initiator_user_id=None,
        ),
    )
    return owner, selection, operation_id, input_digest


def _curator(store: SqliteBrainStore) -> EngramCurator:
    return EngramCurator(
        storage=store,
        settings=EngramPolicySettings(enabled=True, policy_version="typed-owner-test/v1"),
    )


@pytest.mark.asyncio
@pytest.mark.parametrize("owner_kind", ("project", "tenant"))
async def test_service_commit_uses_exact_typed_owner_and_is_hidden_from_user_reads(
    tmp_path: Path,
    owner_kind: str,
    engram_subject_factory: EngramSubjectFactory,
) -> None:
    store = SqliteBrainStore(str(tmp_path / f"owned-{owner_kind}.sqlite3"))
    source_id, source_revision_id = uuid4(), uuid4()
    cell_id = source_managed_cell(
        store,
        source_id=source_id,
        source_revision_id=source_revision_id,
    )
    audience = (
        ProjectEngramAudience(kind="project", tenant_id=_TENANT_ID, project_id=_PROJECT_ID)
        if owner_kind == "project"
        else TenantEngramAudience(kind="tenant", tenant_id=_TENANT_ID)
    )
    owner, selection, operation_id, input_digest = await _reserve_operation(
        store,
        audience=audience,
        source_id=source_id,
        source_revision_id=source_revision_id,
    )
    service_subject = _service_subject(audience)
    candidate = command(cell_id=cell_id, operation_id=operation_id)
    operation_commit = EngramOperationCommit(
        operation_id=operation_id,
        input_digest_version=2,
        input_digest=input_digest,
        selection=selection,
    )
    outcome = await _curator(store).curate_owned_engram_candidate_with_outcome(
        subject=service_subject,
        owner=owner,
        command=candidate,
        operation_commit=operation_commit,
    )
    replayed = await _curator(store).curate_owned_engram_candidate_with_outcome(
        subject=service_subject,
        owner=owner,
        command=candidate,
        operation_commit=operation_commit,
    )
    assert replayed.record == outcome.record

    with store.get_sqlite_connection() as db:
        owner_row = db.execute(
            "SELECT owner_kind, owner_id, owner_user_id, project_id FROM engrams WHERE engram_id=?",
            (str(outcome.record.engram_id),),
        ).fetchone()
        operation_row = db.execute(
            "SELECT status, engram_id, outcome_revision, output_digest FROM engram_operations "
            "WHERE tenant_id=? AND owner_kind=? AND owner_id=? AND operation_id=?",
            (_TENANT_ID, owner.kind, owner.id, str(operation_id)),
        ).fetchone()
        canonical_count = db.execute(
            "SELECT COUNT(*) FROM engrams WHERE tenant_id=? AND owner_kind=? AND owner_id=?",
            (_TENANT_ID, owner.kind, owner.id),
        ).fetchone()[0]
    assert owner_row is not None
    assert tuple(owner_row) == (owner_kind, owner.id, None, _PROJECT_ID)
    assert canonical_count == 1
    assert operation_row is not None
    assert operation_row["status"] == "committed"
    assert operation_row["engram_id"] == str(outcome.record.engram_id)
    assert operation_row["outcome_revision"] == outcome.record.revision
    assert operation_row["output_digest"]

    receipt = await store.get_engram_operation_receipt(
        owner=owner,
        operation_id=operation_id,
        audience=audience,
    )
    assert receipt is not None and receipt.status == "committed"
    assert (
        await _curator(store).get_owned_engram(
            subject=service_subject,
            owner=owner,
            engram_id=str(outcome.record.engram_id),
        )
        == outcome.record
    )
    resolution_request = ResolveEngramsByEvidenceRefsRequest(
        evidence_refs=(BrainCellResolutionRef(id=UUID(cell_id)),),
        scope=SearchScope(mode="tenant"),
        audience=audience,
    )
    resolved = await _curator(store).resolve_owned_engrams_by_evidence_refs(
        subject=service_subject,
        owner=owner,
        request=resolution_request,
    )
    assert tuple(match.engram_id for match in resolved.matches) == (outcome.record.engram_id,)
    if owner_kind == "tenant":
        await store.set_tenant_engram_authority(
            command=SetTenantEngramAuthorityInput(
                tenant_id=_TENANT_ID,
                publisher_project_id="project-b",
                expected_revision=1,
            ),
            actor_user_id="admin-a",
            actor_project_id="admin-project",
        )
        transferred_owner = EngramOwner(
            tenant_id=_TENANT_ID,
            kind="tenant",
            id=_TENANT_ID,
            project_id="project-b",
        )
        transferred_subject = _service_subject(audience, project_id="project-b")
        assert (
            await _curator(store).get_owned_engram(
                subject=transferred_subject,
                owner=transferred_owner,
                engram_id=str(outcome.record.engram_id),
            )
            == outcome.record
        )
        transferred_resolution = await _curator(store).resolve_owned_engrams_by_evidence_refs(
            subject=transferred_subject,
            owner=transferred_owner,
            request=resolution_request,
        )
        assert tuple(match.engram_id for match in transferred_resolution.matches) == (
            outcome.record.engram_id,
        )

    legacy_subject = engram_subject_factory(_TENANT_ID, "legacy-user", _PROJECT_ID)
    assert (
        await store.get_engram(
            subject=legacy_subject,
            tenant_id=_TENANT_ID,
            user_id="legacy-user",
            project_id=_PROJECT_ID,
            engram_id=str(outcome.record.engram_id),
        )
        is None
    )
    assert (
        await store.query_engrams(
            subject=legacy_subject,
            tenant_id=_TENANT_ID,
            user_id="legacy-user",
            project_id=_PROJECT_ID,
            query=EngramQuery(),
        )
        == ()
    )
    assert not (
        await store.resolve_engrams_by_evidence_refs(
            subject=legacy_subject,
            tenant_id=_TENANT_ID,
            user_id="legacy-user",
            project_id=_PROJECT_ID,
            request=resolution_request,
        )
    ).matches


@pytest.mark.asyncio
@pytest.mark.parametrize("owner_kind", ("project", "tenant"))
async def test_revoked_selection_rolls_back_canonical_owner_and_receipt_commit(
    tmp_path: Path,
    owner_kind: str,
) -> None:
    store = SqliteBrainStore(str(tmp_path / f"revoked-{owner_kind}.sqlite3"))
    source_id, source_revision_id = uuid4(), uuid4()
    cell_id = source_managed_cell(
        store,
        source_id=source_id,
        source_revision_id=source_revision_id,
    )
    audience = (
        ProjectEngramAudience(kind="project", tenant_id=_TENANT_ID, project_id=_PROJECT_ID)
        if owner_kind == "project"
        else TenantEngramAudience(kind="tenant", tenant_id=_TENANT_ID)
    )
    owner, selection, operation_id, input_digest = await _reserve_operation(
        store,
        audience=audience,
        source_id=source_id,
        source_revision_id=source_revision_id,
    )
    await store.revoke_engram_source_grant(
        command=RevokeEngramSourceGrantInput(
            tenant_id=_TENANT_ID,
            audience_kind=audience.kind,
            audience_id=audience.project_id if audience.kind == "project" else audience.tenant_id,
            source_kind="cell_source",
            source_id=str(source_id),
            source_revision_id=str(source_revision_id),
            expected_revision=1,
        ),
        actor_user_id="admin-a",
        actor_project_id=_PROJECT_ID,
    )

    with pytest.raises(BrainValidationError, match="stale or revoked"):
        await _curator(store).curate_owned_engram_candidate_with_outcome(
            subject=_service_subject(audience),
            owner=owner,
            command=command(cell_id=cell_id, operation_id=operation_id),
            operation_commit=EngramOperationCommit(
                operation_id=operation_id,
                input_digest_version=2,
                input_digest=input_digest,
                selection=selection,
            ),
        )

    with store.get_sqlite_connection() as db:
        assert db.execute("SELECT COUNT(*) FROM engrams").fetchone()[0] == 0
        row = db.execute(
            "SELECT status, engram_id, outcome_revision FROM engram_operations "
            "WHERE tenant_id=? AND owner_kind=? AND owner_id=? AND operation_id=?",
            (_TENANT_ID, owner.kind, owner.id, str(operation_id)),
        ).fetchone()
    assert row is not None
    assert tuple(row) == ("running", None, None)
