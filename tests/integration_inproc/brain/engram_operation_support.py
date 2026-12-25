"""Shared harness, service principal, and request builders for Engram operation transport tests."""

from __future__ import annotations

import time
from datetime import UTC, datetime, timedelta
from uuid import UUID, uuid4

from contextunity.brain.engrams.edge_evidence_receipts import EngramVerifiedSubject
from contextunity.brain.engrams.owner import EngramOwner
from contextunity.brain.storage.sqlite import SqliteBrainStore
from contextunity.core import ContextToken
from contextunity.core.authz.context import VerifiedAuthContext
from contextunity.core.engram_audience import ProjectEngramAudience, TenantEngramAudience
from contextunity.core.engram_operations import (
    CommitEngramConsolidation,
    FinishEngramConsolidation,
    RecordEngramOperationAttemptRequest,
    ServiceEngramDraftV2,
)
from contextunity.core.engram_resolution import BrainCellResolutionRef
from contextunity.core.engram_service_binding import EngramServiceBinding
from contextunity.core.engram_sources import (
    GrantEngramSourceInput,
    SelectEngramSourcesReceipt,
    SelectEngramSourcesRequest,
    SetTenantEngramAuthorityInput,
)
from contextunity.core.engrams import EngramKind, EngramRecord
from contextunity.core.project_binding import ProjectBound
from contextunity.core.sdk.clients.brain import BrainClient
from contextunity.core.search_cells import terminal_project_scope_path
from contextunity.core.signing import HmacBackend

from services.brain.tests.engram_evidence_test_support import TENANT_ID, EdgeFixture, SourceCellFixture, source_cell
from tests.integration.brain.engram_test_support import engram_config
from tests.integration_inproc.brain.harness import BrainHarness

type EngramAudience = ProjectEngramAudience | TenantEngramAudience

PROJECT_ID = "platform"
INPUT_DIGEST = "a" * 64
PROJECT_AUDIENCE = ProjectEngramAudience(kind="project", tenant_id=TENANT_ID, project_id=PROJECT_ID)
TENANT_AUDIENCE = TenantEngramAudience(kind="tenant", tenant_id=TENANT_ID)
PROJECT_SCOPE_PATH = terminal_project_scope_path(tenant_id=TENANT_ID, project_id=PROJECT_ID)


def engram_operation_harness(storage: SqliteBrainStore | None = None) -> BrainHarness:
    """Build an Engram-enabled Brain harness with its own platform secret."""
    return BrainHarness(config=engram_config(), storage=storage)


def service_token(audience: EngramAudience, *, producer_project_id: str = PROJECT_ID) -> ContextToken:
    """Mint the Router consolidation service principal bound to one audience."""
    now = time.time()
    return ContextToken(
        token_id=str(uuid4()),
        project_binding=ProjectBound(producer_project_id),
        permissions=("brain:engram:consolidate",),
        allowed_tenants=(audience.tenant_id,),
        exp_unix=now + 240,
        iat=now,
        service_binding=EngramServiceBinding(
            issuer="contextunity.router",
            service_id="contextunity.router",
            purpose="engram_consolidation",
            tenant_id=audience.tenant_id,
            producer_project_id=producer_project_id,
            audience=audience,
        ),
    )


def service_client(
    harness: BrainHarness, audience: EngramAudience, *, producer_project_id: str = PROJECT_ID
) -> BrainClient:
    """Build the caller-closed SDK client a Router consolidation service uses."""
    return BrainClient(
        host=harness.address,
        token=service_token(audience, producer_project_id=producer_project_id),
        tenant_id=audience.tenant_id,
        auth_backend=HmacBackend(PROJECT_ID, project_secret=harness.config.security.platform_secret),
    )


async def set_tenant_authority(harness: BrainHarness, *, expected_revision: int = 0) -> None:
    """Publish the tenant's Engram authority through the operator RPC."""
    async with harness.client(tenant=TENANT_ID, role="curator", project_id=PROJECT_ID) as admin:
        await admin.set_tenant_engram_authority(
            SetTenantEngramAuthorityInput(
                tenant_id=TENANT_ID, publisher_project_id=PROJECT_ID, expected_revision=expected_revision
            )
        )


async def grant_sources(
    harness: BrainHarness,
    audience: EngramAudience,
    *sources: SourceCellFixture | EdgeFixture,
    expected_revision: int = 0,
) -> None:
    """Grant exact Cell source and CellEdge revisions to one audience."""
    async with harness.client(tenant=TENANT_ID, role="curator", project_id=PROJECT_ID) as admin:
        for source in sources:
            is_edge = isinstance(source, EdgeFixture)
            await admin.grant_engram_source(
                GrantEngramSourceInput(
                    tenant_id=audience.tenant_id,
                    audience_kind=audience.kind,
                    audience_id=audience.project_id if audience.kind == "project" else audience.tenant_id,
                    source_kind="cell_edge_revision" if is_edge else "cell_source",
                    source_id=str(source.edge_id if isinstance(source, EdgeFixture) else source.source_id),
                    source_revision_id=str(source.revision_id),
                    expected_revision=expected_revision,
                )
            )


async def shared_source(harness: BrainHarness, scope_path: str = "tenant_a.shared") -> SourceCellFixture:
    """Create one tenant-visible source that no user owns."""
    return await source_cell(harness.storage, user_id=None, visibility="tenant", scope_path=scope_path)


def selection_request(audience: EngramAudience, *, max_source_refs: int = 8) -> SelectEngramSourcesRequest:
    now = datetime.now(UTC)
    return SelectEngramSourcesRequest(
        audience=audience,
        accepted_at_start=now - timedelta(days=1),
        accepted_at_end=now + timedelta(days=1),
        max_source_refs=max_source_refs,
    )


def attempt_request(
    operation_id: UUID,
    selection: SelectEngramSourcesReceipt,
    *,
    input_digest: str = INPUT_DIGEST,
) -> RecordEngramOperationAttemptRequest:
    return RecordEngramOperationAttemptRequest(
        operation_id=operation_id,
        audience=selection.audience,
        input_digest_version=2,
        input_digest=input_digest,
        selection=selection,
        previous_engram_id=None,
        expected_revision=None,
    )


def no_change_request(operation_id: UUID, selection: SelectEngramSourcesReceipt) -> FinishEngramConsolidation:
    return FinishEngramConsolidation(
        action="finish",
        operation_id=operation_id,
        audience=selection.audience,
        input_digest_version=2,
        input_digest=INPUT_DIGEST,
        selection=selection,
        status="no_change",
        failure_code="no_change",
    )


def commit_request(
    operation_id: UUID, selection: SelectEngramSourcesReceipt, cell_id: UUID, *, markdown: str
) -> CommitEngramConsolidation:
    return CommitEngramConsolidation(
        action="commit",
        operation_id=operation_id,
        audience=selection.audience,
        input_digest_version=2,
        input_digest=INPUT_DIGEST,
        selection=selection,
        previous_engram_id=None,
        expected_revision=None,
        draft=ServiceEngramDraftV2(
            markdown=markdown,
            kind=EngramKind.RUNBOOK,
            linked_cell_ids=(cell_id,),
            evidence_refs=(BrainCellResolutionRef(id=cell_id),),
            submitted_confidence=0.8,
        ),
    )


async def owned_engram(harness: BrainHarness, audience: EngramAudience, engram_id: UUID) -> EngramRecord | None:
    """Read one audience-owned Engram through the storage authority boundary."""
    auth = VerifiedAuthContext.from_token(
        service_token(audience),
        "engram-operation-readback",
        project_binding=ProjectBound(PROJECT_ID),
        active_tenant=TENANT_ID,
    )
    return await harness.storage.get_owned_engram(
        subject=EngramVerifiedSubject.from_auth_context(auth, tenant_id=TENANT_ID),
        owner=EngramOwner.from_audience(audience, producer_project_id=PROJECT_ID),
        engram_id=str(engram_id),
    )
