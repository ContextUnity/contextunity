"""Live PostgreSQL parity for unavailable Engram evidence owners."""

from __future__ import annotations

from collections.abc import AsyncGenerator
from typing import Literal
from uuid import UUID, uuid4

import pytest
import pytest_asyncio
from contextunity.brain.core.exceptions import BrainValidationError
from contextunity.brain.engrams.edge_evidence_receipts import EngramVerifiedSubject
from contextunity.brain.storage.postgres import PostgresBrainStore
from contextunity.brain.storage.postgres.store.helpers import fetch_all
from contextunity.core import ContextToken
from contextunity.core.authz.context import VerifiedAuthContext
from contextunity.core.engrams import EngramCommand, EngramKind, ProposeEngramInput
from contextunity.core.permissions import Permissions
from contextunity.core.tokens import ProjectBound, TokenBuilder

from services.brain.tests.engram_evidence_test_support import (
    TENANT_ID,
    UNAVAILABLE_EVIDENCE_KINDS,
    USER_ID,
    UnavailableEvidenceKind,
    source_cell_id,
    unavailable_evidence,
)

from .support import migrated_postgres_store

pytestmark = [pytest.mark.integration, pytest.mark.integration_live]
Operation = Literal["command", "proposal"]


def _subject(tenant_id: str, user_id: str, project_id: str) -> EngramVerifiedSubject:
    project = ProjectBound(project_id)
    token: ContextToken = TokenBuilder().mint_root(
        user_ctx={},
        permissions=(Permissions.BRAIN_WRITE,),
        ttl_s=60,
        project_binding=project,
        allowed_tenants=(tenant_id,),
        user_id=user_id,
        agent_id="engram-unavailable-postgres-live",
    )
    auth_context = VerifiedAuthContext.from_token(
        token, "engram-unavailable-postgres-live", project_binding=project, active_tenant=tenant_id
    )
    return EngramVerifiedSubject.from_auth_context(auth_context, tenant_id=tenant_id)


@pytest_asyncio.fixture
async def postgres_store(brain_test_dsn: str) -> AsyncGenerator[PostgresBrainStore, None]:
    async with migrated_postgres_store(brain_test_dsn, f"engram_unavailable_{uuid4().hex}") as store:
        yield store


def _command(cell_id: UUID, *, kind: UnavailableEvidenceKind) -> EngramCommand:
    return EngramCommand(
        operation_id=uuid4(),
        markdown="SECRET unavailable-evidence live command",
        kind=EngramKind.RUNBOOK,
        linked_cell_ids=(cell_id,),
        evidence_refs=(unavailable_evidence(kind),),
        submitted_confidence=0.8,
    )


def _proposal(cell_id: UUID, *, kind: UnavailableEvidenceKind) -> ProposeEngramInput:
    return ProposeEngramInput(
        operation_id=uuid4(),
        markdown="SECRET unavailable-evidence live proposal",
        kind=EngramKind.RUNBOOK,
        linked_cell_ids=(cell_id,),
        evidence_refs=(unavailable_evidence(kind),),
        submitted_confidence=0.8,
    )


async def _counts(store: PostgresBrainStore, *, tenant_id: str) -> tuple[int, ...]:
    async with await store.tenant_connection(tenant_id) as connection:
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
    values = tuple(
        rows[0].get(key)
        for key in ("engrams", "revisions", "links", "evidence", "dependencies", "replays", "transitions")
    )
    assert all(isinstance(value, int) for value in values)
    return tuple(value for value in values if isinstance(value, int))


@pytest.mark.asyncio
@pytest.mark.parametrize(
    ("operation", "evidence_kind"),
    [(operation, kind) for operation in ("command", "proposal") for kind in UNAVAILABLE_EVIDENCE_KINDS],
)
async def test_live_postgres_unavailable_evidence_rejects_without_mutation(
    postgres_store: PostgresBrainStore,
    operation: Operation,
    evidence_kind: UnavailableEvidenceKind,
) -> None:
    cell_id = await source_cell_id(postgres_store)
    before = await _counts(postgres_store, tenant_id=TENANT_ID)

    with pytest.raises(BrainValidationError) as error:
        if operation == "command":
            await postgres_store.curate_engram(
                subject=_subject(TENANT_ID, USER_ID, "platform"),
                tenant_id=TENANT_ID,
                user_id=USER_ID,
                project_id="platform",
                command=_command(cell_id, kind=evidence_kind),
            )
        else:
            await postgres_store.propose_engram(
                subject=_subject(TENANT_ID, USER_ID, "platform"),
                tenant_id=TENANT_ID,
                user_id=USER_ID,
                project_id="platform",
                proposal=_proposal(cell_id, kind=evidence_kind),
            )

    assert "SECRET unavailable-evidence" not in str(error.value)
    assert await _counts(postgres_store, tenant_id=TENANT_ID) == before
