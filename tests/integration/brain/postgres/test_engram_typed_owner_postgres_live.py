"""Live PostgreSQL proofs for typed Project/Tenant Engram ownership."""

from __future__ import annotations

from datetime import UTC, datetime, timedelta
from uuid import UUID, uuid4

import pytest
from contextunity.brain.core.exceptions import BrainValidationError
from contextunity.brain.engrams.edge_evidence_receipts import EngramVerifiedSubject
from contextunity.brain.engrams.owner import EngramOperationCommit, EngramOwner
from contextunity.brain.storage.postgres import PostgresBrainStore
from contextunity.brain.storage.postgres.store.helpers import fetch_all
from contextunity.core import ContextToken
from contextunity.core.authz.context import VerifiedAuthContext
from contextunity.core.cell_source import (
    CellSourceCommand,
    CellSourceRecord,
    CellSourceRef,
    CellSourceSubject,
    NormalizationProfile,
)
from contextunity.core.engram_audience import ProjectEngramAudience, TenantEngramAudience
from contextunity.core.engram_operations import RecordEngramOperationAttemptRequest
from contextunity.core.engram_resolution import (
    BrainCellResolutionRef,
    ResolveEngramsByEvidenceRefsRequest,
)
from contextunity.core.engram_sources import (
    GrantEngramSourceInput,
    RevokeEngramSourceGrantInput,
    SelectEngramSourcesReceipt,
    SelectEngramSourcesRequest,
    SetTenantEngramAuthorityInput,
)
from contextunity.core.engrams import EngramCommand, EngramEvidenceUuidRef, EngramKind, EngramQuery
from contextunity.core.permissions import Permissions
from contextunity.core.search_cells import SearchScope
from contextunity.core.tokens import ProjectBound, TokenBuilder

pytestmark = [pytest.mark.integration, pytest.mark.integration_live]


def _service_subject(tenant_id: str, project_id: str) -> EngramVerifiedSubject:
    """Build a verified project-bound service subject without a user row key."""
    project = ProjectBound(project_id)
    token: ContextToken = TokenBuilder().mint_root(
        user_ctx={},
        permissions=(Permissions.BRAIN_WRITE, Permissions.BRAIN_READ, Permissions.ADMIN_WRITE),
        ttl_s=60,
        project_binding=project,
        allowed_tenants=(tenant_id,),
        user_id=None,
        agent_id="engram-typed-owner-postgres-live",
    )
    auth_context = VerifiedAuthContext.from_token(
        token,
        "engram-typed-owner-postgres-live",
        project_binding=project,
        active_tenant=tenant_id,
    )
    return EngramVerifiedSubject.from_auth_context(auth_context, tenant_id=tenant_id)


def _user_subject(tenant_id: str, user_id: str, project_id: str) -> EngramVerifiedSubject:
    """Build a separate user-bound subject for legacy User read assertions."""
    project = ProjectBound(project_id)
    token: ContextToken = TokenBuilder().mint_root(
        user_ctx={},
        permissions=(Permissions.BRAIN_WRITE, Permissions.BRAIN_READ),
        ttl_s=60,
        project_binding=project,
        allowed_tenants=(tenant_id,),
        user_id=user_id,
        agent_id="engram-typed-owner-postgres-live-user",
    )
    auth_context = VerifiedAuthContext.from_token(
        token,
        "engram-typed-owner-postgres-live-user",
        project_binding=project,
        active_tenant=tenant_id,
    )
    return EngramVerifiedSubject.from_auth_context(auth_context, tenant_id=tenant_id)


async def _granted_selection(
    store: PostgresBrainStore,
    *,
    audience: ProjectEngramAudience | TenantEngramAudience,
    project_id: str,
) -> tuple[EngramOwner, UUID, SelectEngramSourcesRequest, SelectEngramSourcesReceipt]:
    """Create one current tenant Cell source, grant it, and select its pinned snapshot."""
    tenant_id = audience.tenant_id
    source_key = f"typed-owner-{uuid4().hex}"
    scope_path = f"typed_owner.{uuid4().hex}"
    source = CellSourceRef(
        source_key=source_key,
        source_uri=f"source://{source_key}",
        kind="knowledge",
    )
    created = await store.apply_cell_source_command(
        command=CellSourceCommand(
            operation_id=uuid4(),
            subject=CellSourceSubject(tenant_id=tenant_id),
            expected_revision_id=None,
            source=source,
            scope_path=scope_path,
            visibility="tenant",
            normalization_profile=NormalizationProfile(profile_id="knowledge", profile_version="1.0.0"),
            records=(
                CellSourceRecord(
                    record_key="source",
                    search_text=f"Selected source for typed owner {source_key}",
                    title="owner-source.md",
                    payload={"filename": "owner-source.md"},
                ),
            ),
        ),
        producer_source_type="manual",
    )
    selected = await store.query_cells(tenant_id=tenant_id, scope_path=scope_path)
    [cell] = [row for row in selected if row["content"] == f"Selected source for typed owner {source_key}"]
    cell_id = UUID(str(cell["id"]))
    audience_kind = audience.kind
    audience_id = audience.project_id if isinstance(audience, ProjectEngramAudience) else tenant_id
    if isinstance(audience, TenantEngramAudience):
        await store.set_tenant_engram_authority(
            command=SetTenantEngramAuthorityInput(
                tenant_id=tenant_id,
                publisher_project_id=project_id,
                expected_revision=0,
            ),
            actor_user_id="typed-owner-grant-auditor",
            actor_project_id=project_id,
        )
    grant = GrantEngramSourceInput(
        tenant_id=tenant_id,
        audience_kind=audience_kind,
        audience_id=audience_id,
        source_kind="cell_source",
        source_id=str(created.source_id),
        source_revision_id=str(created.revision_id),
        expected_revision=0,
    )
    await store.grant_engram_source(
        command=grant,
        actor_user_id="typed-owner-grant-auditor",
        actor_project_id=project_id,
    )
    now = datetime.now(UTC)
    request = SelectEngramSourcesRequest(
        audience=audience,
        accepted_at_start=now - timedelta(minutes=5),
        accepted_at_end=now + timedelta(minutes=5),
        max_source_refs=4,
    )
    selection = await store.select_engram_sources(
        request=request,
        producer_project_id=project_id,
    )
    assert any(item.cell_id == str(cell_id) for item in selection.cells)
    return EngramOwner.from_audience(audience, producer_project_id=project_id), cell_id, request, selection


async def _begin_operation(
    store: PostgresBrainStore,
    *,
    owner: EngramOwner,
    request: SelectEngramSourcesRequest,
    selection: SelectEngramSourcesReceipt,
) -> EngramOperationCommit:
    operation_id = uuid4()
    input_digest = "a" * 64
    await store.record_engram_operation_attempt(
        owner=owner,
        request=RecordEngramOperationAttemptRequest(
            operation_id=operation_id,
            audience=request.audience,
            input_digest_version=2,
            input_digest=input_digest,
            selection=selection,
            previous_engram_id=None,
            expected_revision=None,
        ),
    )
    return EngramOperationCommit(
        operation_id=operation_id,
        input_digest_version=2,
        input_digest=input_digest,
        selection=selection,
    )


@pytest.mark.asyncio
async def test_project_owner_commit_read_resolution_and_user_isolation(
    postgres_store: PostgresBrainStore,
) -> None:
    """Project writes commit a receipt, read by exact owner, and stay outside User queries."""
    tenant_id = f"engram-owner-project-{uuid4().hex}"
    project_id = f"project-{uuid4().hex}"
    audience = ProjectEngramAudience(kind="project", tenant_id=tenant_id, project_id=project_id)
    owner, cell_id, selection_request, selection = await _granted_selection(
        postgres_store,
        audience=audience,
        project_id=project_id,
    )
    operation_commit = await _begin_operation(
        postgres_store,
        owner=owner,
        request=selection_request,
        selection=selection,
    )
    command = EngramCommand(
        operation_id=operation_commit.operation_id,
        markdown="# Project owned runbook\n",
        kind=EngramKind.TOPOLOGY,
        linked_cell_ids=(cell_id,),
        evidence_refs=(EngramEvidenceUuidRef(kind="brain_cell", id=cell_id),),
        submitted_confidence=0.8,
    )
    subject = _service_subject(tenant_id, project_id)

    record = await postgres_store.curate_owned_engram(
        subject=subject,
        owner=owner,
        command=command,
        operation_commit=operation_commit,
    )
    replayed = await postgres_store.curate_owned_engram(
        subject=subject,
        owner=owner,
        command=command,
        operation_commit=operation_commit,
    )
    assert replayed == record

    assert (
        await postgres_store.get_owned_engram(
            subject=subject,
            owner=owner,
            engram_id=str(record.engram_id),
        )
        == record
    )
    operation = await postgres_store.get_engram_operation_receipt(
        owner=owner,
        operation_id=operation_commit.operation_id,
        audience=audience,
    )
    assert operation is not None
    assert operation.status == "committed"
    assert operation.engram_id == record.engram_id
    request = ResolveEngramsByEvidenceRefsRequest(
        evidence_refs=(BrainCellResolutionRef(id=cell_id),),
        scope=SearchScope(mode="tenant"),
        audience=audience,
        limit=4,
    )
    resolved = await postgres_store.resolve_owned_engrams_by_evidence_refs(
        subject=subject,
        owner=owner,
        request=request,
    )
    assert tuple(match.engram_id for match in resolved.matches) == (record.engram_id,)

    other_project = f"project-{uuid4().hex}"
    other_owner = EngramOwner(tenant_id, "project", other_project, other_project)
    assert (
        await postgres_store.get_owned_engram(
            subject=_service_subject(tenant_id, other_project),
            owner=other_owner,
            engram_id=str(record.engram_id),
        )
        is None
    )
    assert (
        await postgres_store.get_engram(
            subject=_user_subject(tenant_id, "reader", project_id),
            tenant_id=tenant_id,
            user_id="reader",
            project_id=project_id,
            engram_id=str(record.engram_id),
        )
        is None
    )
    assert (
        await postgres_store.query_engrams(
            subject=_user_subject(tenant_id, "reader", project_id),
            tenant_id=tenant_id,
            user_id="reader",
            project_id=project_id,
            query=EngramQuery(limit=4),
        )
        == ()
    )
    user_resolution = await postgres_store.resolve_engrams_by_evidence_refs(
        subject=_user_subject(tenant_id, "reader", project_id),
        tenant_id=tenant_id,
        user_id="reader",
        project_id=project_id,
        request=ResolveEngramsByEvidenceRefsRequest(
            evidence_refs=(BrainCellResolutionRef(id=cell_id),),
            scope=SearchScope(mode="tenant"),
            limit=4,
        ),
    )
    assert user_resolution.matches == ()
    async with await postgres_store.tenant_connection(tenant_id) as connection:
        rows = await fetch_all(
            connection,
            """SELECT owner_kind, owner_id, owner_user_id, project_id FROM engrams
               WHERE tenant_id = %(tenant_id)s AND engram_id = %(engram_id)s""",
            {"tenant_id": tenant_id, "engram_id": record.engram_id},
        )
        counts = await fetch_all(
            connection,
            """SELECT
                 (SELECT COUNT(*)::integer FROM engram_replays WHERE tenant_id = %(tenant_id)s) AS replays,
                 (SELECT COUNT(*)::integer FROM engram_operations WHERE tenant_id = %(tenant_id)s) AS operations""",
            {"tenant_id": tenant_id},
        )
    assert rows == [
        {
            "owner_kind": "project",
            "owner_id": project_id,
            "owner_user_id": None,
            "project_id": project_id,
        }
    ]
    assert counts == [{"replays": 0, "operations": 1}]


@pytest.mark.asyncio
async def test_tenant_owner_read_and_resolution_ignore_producer_project_audit(
    postgres_store: PostgresBrainStore,
) -> None:
    """Tenant owner lookups use the tenant tuple even when audit project columns differ."""
    tenant_id = f"engram-owner-tenant-{uuid4().hex}"
    publisher_project = f"publisher-{uuid4().hex}"
    audience = TenantEngramAudience(kind="tenant", tenant_id=tenant_id)
    owner, cell_id, selection_request, selection = await _granted_selection(
        postgres_store,
        audience=audience,
        project_id=publisher_project,
    )
    operation_commit = await _begin_operation(
        postgres_store,
        owner=owner,
        request=selection_request,
        selection=selection,
    )
    command = EngramCommand(
        operation_id=operation_commit.operation_id,
        markdown="# Tenant owned runbook\n",
        kind=EngramKind.TOPOLOGY,
        linked_cell_ids=(cell_id,),
        evidence_refs=(EngramEvidenceUuidRef(kind="brain_cell", id=cell_id),),
        submitted_confidence=0.8,
    )
    subject = _service_subject(tenant_id, publisher_project)
    record = await postgres_store.curate_owned_engram(
        subject=subject,
        owner=owner,
        command=command,
        operation_commit=operation_commit,
    )
    other_project = f"unrelated-audit-{uuid4().hex}"
    async with await postgres_store.tenant_connection(tenant_id) as connection:
        row = await fetch_all(
            connection,
            "SELECT owner_kind, owner_id, owner_user_id, project_id FROM engrams WHERE tenant_id = %(tenant_id)s AND engram_id::text = %(engram_id)s",
            {"tenant_id": tenant_id, "engram_id": str(record.engram_id)},
        )
    assert row == [
        {
            "owner_kind": "tenant",
            "owner_id": tenant_id,
            "owner_user_id": None,
            "project_id": publisher_project,
        }
    ]
    # For a tenant owner the producer project is audit context; it is not part of
    # the canonical owner tuple used by current reads or evidence resolution.
    reader_owner = EngramOwner(tenant_id, "tenant", tenant_id, other_project)
    reader_subject = _service_subject(tenant_id, other_project)

    assert (
        await postgres_store.get_owned_engram(
            subject=reader_subject,
            owner=reader_owner,
            engram_id=str(record.engram_id),
        )
        == record
    )
    resolved = await postgres_store.resolve_owned_engrams_by_evidence_refs(
        subject=reader_subject,
        owner=reader_owner,
        request=ResolveEngramsByEvidenceRefsRequest(
            evidence_refs=(BrainCellResolutionRef(id=cell_id),),
            scope=SearchScope(mode="tenant"),
            audience=audience,
            limit=4,
        ),
    )
    assert tuple(match.engram_id for match in resolved.matches) == (record.engram_id,)


@pytest.mark.asyncio
async def test_typed_owner_commit_rolls_back_when_selected_grant_is_revoked(
    postgres_store: PostgresBrainStore,
) -> None:
    """A stale selection cannot leave its canonical Engram without a committed receipt."""
    tenant_id = f"engram-owner-stale-{uuid4().hex}"
    project_id = f"project-{uuid4().hex}"
    audience = ProjectEngramAudience(kind="project", tenant_id=tenant_id, project_id=project_id)
    owner, cell_id, selection_request, selection = await _granted_selection(
        postgres_store,
        audience=audience,
        project_id=project_id,
    )
    operation_commit = await _begin_operation(
        postgres_store,
        owner=owner,
        request=selection_request,
        selection=selection,
    )
    grant_id = selection.cells[0].grant_id
    async with await postgres_store.tenant_connection(tenant_id) as connection:
        grants = await fetch_all(
            connection,
            """SELECT source_id::text AS source_id, source_revision_id::text AS source_revision_id,
                      current_revision, audience_id
               FROM engram_source_grants WHERE tenant_id = %(tenant_id)s AND grant_id::text = %(grant_id)s""",
            {"tenant_id": tenant_id, "grant_id": grant_id},
        )
    assert len(grants) == 1
    grant = grants[0]
    grant_revision = grant["current_revision"]
    assert isinstance(grant_revision, int)
    grant_input = RevokeEngramSourceGrantInput(
        tenant_id=tenant_id,
        audience_kind="project",
        audience_id=project_id,
        source_kind="cell_source",
        source_id=str(grant["source_id"]),
        source_revision_id=str(grant["source_revision_id"]),
        expected_revision=grant_revision,
    )
    await postgres_store.revoke_engram_source_grant(
        command=grant_input,
        actor_user_id="typed-owner-grant-auditor",
        actor_project_id=project_id,
    )
    command = EngramCommand(
        operation_id=operation_commit.operation_id,
        markdown="# Stale selected runbook\n",
        kind=EngramKind.TOPOLOGY,
        linked_cell_ids=(cell_id,),
        evidence_refs=(EngramEvidenceUuidRef(kind="brain_cell", id=cell_id),),
        submitted_confidence=0.8,
    )

    with pytest.raises(BrainValidationError):
        await postgres_store.curate_owned_engram(
            subject=_service_subject(tenant_id, project_id),
            owner=owner,
            command=command,
            operation_commit=operation_commit,
        )

    receipt = await postgres_store.get_engram_operation_receipt(
        owner=owner,
        operation_id=operation_commit.operation_id,
        audience=audience,
    )
    assert receipt is not None
    assert receipt.status == "running"
    async with await postgres_store.tenant_connection(tenant_id) as connection:
        rows = await fetch_all(
            connection,
            "SELECT COUNT(*)::integer AS count FROM engrams WHERE tenant_id = %(tenant_id)s AND owner_kind = 'project' AND owner_id = %(owner_id)s",
            {"tenant_id": tenant_id, "owner_id": owner.id},
        )
    assert rows == [{"count": 0}]
