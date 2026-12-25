"""Live PostgreSQL proofs for typed Engram source grants and selection."""

from __future__ import annotations

import asyncio
from datetime import UTC, datetime, timedelta
from typing import Literal
from uuid import UUID, uuid4

import pytest
from contextunity.brain.core.exceptions import BrainValidationError
from contextunity.brain.storage.postgres import PostgresBrainStore
from contextunity.brain.storage.postgres.store.helpers import fetch_all_normalized
from contextunity.core.engram_audience import ProjectEngramAudience, TenantEngramAudience
from contextunity.core.engram_sources import (
    EngramSourceGrantReceipt,
    GrantEngramSourceInput,
    RevokeEngramSourceGrantInput,
    SelectEngramSourcesRequest,
    SetTenantEngramAuthorityInput,
)

from services.brain.tests.engram_evidence_test_support import create_edge
from services.brain.tests.engram_source_purge_support import advance_source, apply_source

pytestmark = [pytest.mark.integration, pytest.mark.integration_live]


async def _source_id_for_cell(store: PostgresBrainStore, *, tenant_id: str, cell_id: UUID) -> str:
    async with await store.tenant_connection(tenant_id) as connection:
        rows = await fetch_all_normalized(
            connection,
            "SELECT source_id FROM cells WHERE tenant_id = %(tenant_id)s AND id = %(cell_id)s",
            {"tenant_id": tenant_id, "cell_id": str(cell_id)},
        )
    if len(rows) != 1 or not isinstance(rows[0].get("source_id"), str):
        raise AssertionError("source fixture cell has no exact source identity")
    return str(rows[0]["source_id"])


def _source_grant(
    *,
    tenant_id: str,
    audience_kind: Literal["project", "tenant"],
    audience_id: str,
    source_id: str,
    revision_id: UUID,
    expected_revision: int = 0,
) -> GrantEngramSourceInput:
    return GrantEngramSourceInput(
        tenant_id=tenant_id,
        audience_kind=audience_kind,
        audience_id=audience_id,
        source_kind="cell_source",
        source_id=source_id,
        source_revision_id=str(revision_id),
        expected_revision=expected_revision,
    )


async def test_postgres_grant_and_authority_initial_cas_have_one_winner(
    postgres_store: PostgresBrainStore,
) -> None:
    """Conditional upserts reject a losing first writer before grant history diverges."""
    tenant_id = f"grant-first-write-{uuid4().hex}"
    _, source_revision, cell_id = await apply_source(
        postgres_store, tenant_id=tenant_id, source_key="grant-first-write-source"
    )
    source_id = await _source_id_for_cell(postgres_store, tenant_id=tenant_id, cell_id=cell_id)

    async def set_authority(project_id: str) -> object:
        try:
            return await postgres_store.set_tenant_engram_authority(
                command=SetTenantEngramAuthorityInput(
                    tenant_id=tenant_id,
                    publisher_project_id=project_id,
                    expected_revision=0,
                ),
                actor_user_id="authority-actor",
                actor_project_id="authority-admin",
            )
        except BrainValidationError as error:
            return error

    authority_results = await asyncio.gather(
        set_authority(f"publisher-a-{uuid4().hex}"),
        set_authority(f"publisher-b-{uuid4().hex}"),
    )
    authorities = [result for result in authority_results if not isinstance(result, BrainValidationError)]
    conflicts = [result for result in authority_results if isinstance(result, BrainValidationError)]
    assert len(authorities) == len(conflicts) == 1
    assert "revision conflict" in str(conflicts[0])

    project_id = f"grant-project-{uuid4().hex}"
    command = _source_grant(
        tenant_id=tenant_id,
        audience_kind="project",
        audience_id=project_id,
        source_id=source_id,
        revision_id=source_revision,
    )

    async def grant() -> EngramSourceGrantReceipt | BrainValidationError:
        try:
            return await postgres_store.grant_engram_source(
                command=command,
                actor_user_id="grant-actor",
                actor_project_id=project_id,
            )
        except BrainValidationError as error:
            return error

    grant_results = await asyncio.gather(grant(), grant())
    accepted = [result for result in grant_results if not isinstance(result, BrainValidationError)]
    conflicts = [result for result in grant_results if isinstance(result, BrainValidationError)]
    assert len(accepted) == len(conflicts) == 1
    assert "revision conflict" in str(conflicts[0])

    async with await postgres_store.tenant_connection(tenant_id) as connection:
        rows = await fetch_all_normalized(
            connection,
            """SELECT g.current_revision, g.grant_id::text AS grant_id,
                      (SELECT count(*)::integer FROM engram_source_grant_revisions AS history
                       WHERE history.tenant_id = g.tenant_id AND history.grant_id = g.grant_id)
                          AS history_count
               FROM engram_source_grants AS g
               WHERE g.tenant_id = %(tenant_id)s AND g.audience_kind = 'project'
                 AND g.audience_id = %(audience_id)s AND g.source_id::text = %(source_id)s""",
            {"tenant_id": tenant_id, "audience_id": project_id, "source_id": source_id},
        )
    assert len(rows) == 1
    assert rows[0]["current_revision"] == 1
    assert rows[0]["history_count"] == 1
    assert rows[0]["grant_id"] == accepted[0].grant_id


@pytest.mark.asyncio
async def test_postgres_revoke_uses_persisted_pins_after_source_supersession(
    postgres_store: PostgresBrainStore,
) -> None:
    """A current publisher can revoke a grant after its source head advances."""
    tenant_id = f"grant-revoke-stale-{uuid4().hex}"
    source, source_revision, cell_id = await apply_source(
        postgres_store, tenant_id=tenant_id, source_key="grant-revoke-source"
    )
    source_id = await _source_id_for_cell(postgres_store, tenant_id=tenant_id, cell_id=cell_id)
    project_id = f"grant-revoke-project-{uuid4().hex}"
    grant_command = _source_grant(
        tenant_id=tenant_id,
        audience_kind="project",
        audience_id=project_id,
        source_id=source_id,
        revision_id=source_revision,
    )
    accepted = await postgres_store.grant_engram_source(
        command=grant_command,
        actor_user_id="grant-actor",
        actor_project_id=project_id,
    )
    _ = await advance_source(postgres_store, tenant_id=tenant_id, source=source, revision_id=source_revision)

    revoked = await postgres_store.revoke_engram_source_grant(
        command=RevokeEngramSourceGrantInput.model_validate({**grant_command.model_dump(), "expected_revision": 1}),
        actor_user_id="grant-actor",
        actor_project_id=project_id,
    )
    assert revoked.state == "revoked"
    assert revoked.current_revision == 2
    assert revoked.grant_id == accepted.grant_id
    assert revoked.source_hash == accepted.source_hash
    assert revoked.source_pins == accepted.source_pins


@pytest.mark.asyncio
async def test_postgres_source_selection_caps_cells_and_edges_together(
    postgres_store: PostgresBrainStore,
) -> None:
    """Cell rows consume the source-reference budget before any CellEdge rows."""
    tenant_id = f"grant-selection-cap-{uuid4().hex}"
    _, revision_a, cell_a = await apply_source(postgres_store, tenant_id=tenant_id, source_key="grant-cap-source-a")
    _, revision_b, cell_b = await apply_source(postgres_store, tenant_id=tenant_id, source_key="grant-cap-source-b")
    project_id = "platform"
    source_a = await _source_id_for_cell(postgres_store, tenant_id=tenant_id, cell_id=cell_a)
    source_b = await _source_id_for_cell(postgres_store, tenant_id=tenant_id, cell_id=cell_b)
    for source_id, revision_id in ((source_a, revision_a), (source_b, revision_b)):
        await postgres_store.grant_engram_source(
            command=_source_grant(
                tenant_id=tenant_id,
                audience_kind="project",
                audience_id=project_id,
                source_id=source_id,
                revision_id=revision_id,
            ),
            actor_user_id="grant-actor",
            actor_project_id=project_id,
        )
    edge = await create_edge(
        postgres_store,
        tenant_id=tenant_id,
        source_cell_id=cell_a,
        target_cell_id=cell_b,
    )
    await postgres_store.grant_engram_source(
        command=GrantEngramSourceInput(
            tenant_id=tenant_id,
            audience_kind="project",
            audience_id=project_id,
            source_kind="cell_edge_revision",
            source_id=str(edge.edge_id),
            source_revision_id=str(edge.revision_id),
            expected_revision=0,
        ),
        actor_user_id="grant-actor",
        actor_project_id=project_id,
    )
    audience = ProjectEngramAudience(kind="project", tenant_id=tenant_id, project_id=project_id)
    now = datetime.now(UTC)
    capped_at_cells = await postgres_store.select_engram_sources(
        request=SelectEngramSourcesRequest(
            audience=audience,
            accepted_at_start=now - timedelta(days=1),
            accepted_at_end=now + timedelta(days=1),
            max_source_refs=2,
        ),
        producer_project_id=project_id,
    )
    assert len(capped_at_cells.cells) == 2
    assert capped_at_cells.edges == ()
    assert len(capped_at_cells.cells) + len(capped_at_cells.edges) <= 2

    room_for_edge = await postgres_store.select_engram_sources(
        request=SelectEngramSourcesRequest(
            audience=audience,
            accepted_at_start=now - timedelta(days=1),
            accepted_at_end=now + timedelta(days=1),
            max_source_refs=3,
        ),
        producer_project_id=project_id,
    )
    assert len(room_for_edge.cells) == 2
    assert len(room_for_edge.edges) == 1
    assert len(room_for_edge.cells) + len(room_for_edge.edges) <= 3


@pytest.mark.asyncio
async def test_postgres_tenant_selection_skips_old_authority_grants_until_regranted(
    postgres_store: PostgresBrainStore,
) -> None:
    """Publisher transfer invalidates old grants until an exact new-authority regrant."""
    tenant_id = f"grant-transfer-{uuid4().hex}"
    _, source_revision, cell_id = await apply_source(
        postgres_store, tenant_id=tenant_id, source_key="grant-transfer-source"
    )
    source_id = await _source_id_for_cell(postgres_store, tenant_id=tenant_id, cell_id=cell_id)
    publisher_a = f"publisher-a-{uuid4().hex}"
    publisher_b = f"publisher-b-{uuid4().hex}"
    await postgres_store.set_tenant_engram_authority(
        command=SetTenantEngramAuthorityInput(
            tenant_id=tenant_id, publisher_project_id=publisher_a, expected_revision=0
        ),
        actor_user_id="authority-actor",
        actor_project_id="authority-admin",
    )
    tenant_command = _source_grant(
        tenant_id=tenant_id,
        audience_kind="tenant",
        audience_id=tenant_id,
        source_id=source_id,
        revision_id=source_revision,
    )
    await postgres_store.grant_engram_source(
        command=tenant_command,
        actor_user_id="publisher-a-actor",
        actor_project_id=publisher_a,
    )
    await postgres_store.set_tenant_engram_authority(
        command=SetTenantEngramAuthorityInput(
            tenant_id=tenant_id, publisher_project_id=publisher_b, expected_revision=1
        ),
        actor_user_id="authority-actor",
        actor_project_id="authority-admin",
    )
    audience = TenantEngramAudience(kind="tenant", tenant_id=tenant_id)
    now = datetime.now(UTC)
    request = SelectEngramSourcesRequest(
        audience=audience,
        accepted_at_start=now - timedelta(days=1),
        accepted_at_end=now + timedelta(days=1),
        max_source_refs=2,
    )
    stale = await postgres_store.select_engram_sources(request=request, producer_project_id=publisher_b)
    assert stale.tenant_authority_revision == 2
    assert stale.cells == ()

    regranted = await postgres_store.grant_engram_source(
        command=_source_grant(
            tenant_id=tenant_id,
            audience_kind="tenant",
            audience_id=tenant_id,
            source_id=source_id,
            revision_id=source_revision,
            expected_revision=1,
        ),
        actor_user_id="publisher-b-actor",
        actor_project_id=publisher_b,
    )
    assert regranted.tenant_authority_revision == 2
    current = await postgres_store.select_engram_sources(request=request, producer_project_id=publisher_b)
    assert len(current.cells) == 1
    assert current.cells[0].tenant_authority_revision == 2


@pytest.mark.asyncio
async def test_postgres_source_eligibility_requires_current_grants_and_authority(
    postgres_store: PostgresBrainStore,
) -> None:
    """Eligibility is true only for a current visible grant under current authority."""
    tenant_id = f"grant-eligibility-{uuid4().hex}"
    source, source_revision, cell_id = await apply_source(
        postgres_store, tenant_id=tenant_id, source_key="grant-eligibility-source"
    )
    source_id = await _source_id_for_cell(postgres_store, tenant_id=tenant_id, cell_id=cell_id)
    publisher_a = f"eligibility-publisher-a-{uuid4().hex}"
    publisher_b = f"eligibility-publisher-b-{uuid4().hex}"
    project_audience = ProjectEngramAudience(kind="project", tenant_id=tenant_id, project_id=publisher_a)

    assert not await postgres_store.check_engram_source_eligibility(
        audience=project_audience, producer_project_id=publisher_a
    )
    project_grant = _source_grant(
        tenant_id=tenant_id,
        audience_kind="project",
        audience_id=publisher_a,
        source_id=source_id,
        revision_id=source_revision,
    )
    await postgres_store.grant_engram_source(
        command=project_grant,
        actor_user_id="grant-actor",
        actor_project_id=publisher_a,
    )
    assert await postgres_store.check_engram_source_eligibility(
        audience=project_audience, producer_project_id=publisher_a
    )

    await postgres_store.revoke_engram_source_grant(
        command=RevokeEngramSourceGrantInput.model_validate({**project_grant.model_dump(), "expected_revision": 1}),
        actor_user_id="grant-actor",
        actor_project_id=publisher_a,
    )
    assert not await postgres_store.check_engram_source_eligibility(
        audience=project_audience, producer_project_id=publisher_a
    )

    project_regrant = _source_grant(
        tenant_id=tenant_id,
        audience_kind="project",
        audience_id=publisher_a,
        source_id=source_id,
        revision_id=source_revision,
        expected_revision=2,
    )
    await postgres_store.grant_engram_source(
        command=project_regrant,
        actor_user_id="grant-actor",
        actor_project_id=publisher_a,
    )
    assert await postgres_store.check_engram_source_eligibility(
        audience=project_audience, producer_project_id=publisher_a
    )
    current_source_revision = await advance_source(
        postgres_store, tenant_id=tenant_id, source=source, revision_id=source_revision
    )
    assert not await postgres_store.check_engram_source_eligibility(
        audience=project_audience, producer_project_id=publisher_a
    )

    await postgres_store.set_tenant_engram_authority(
        command=SetTenantEngramAuthorityInput(
            tenant_id=tenant_id, publisher_project_id=publisher_a, expected_revision=0
        ),
        actor_user_id="authority-actor",
        actor_project_id="authority-admin",
    )
    await postgres_store.grant_engram_source(
        command=_source_grant(
            tenant_id=tenant_id,
            audience_kind="tenant",
            audience_id=tenant_id,
            source_id=source_id,
            revision_id=current_source_revision,
        ),
        actor_user_id="publisher-a-actor",
        actor_project_id=publisher_a,
    )
    tenant_audience = TenantEngramAudience(kind="tenant", tenant_id=tenant_id)
    assert await postgres_store.check_engram_source_eligibility(
        audience=tenant_audience, producer_project_id=publisher_a
    )

    await postgres_store.set_tenant_engram_authority(
        command=SetTenantEngramAuthorityInput(
            tenant_id=tenant_id, publisher_project_id=publisher_b, expected_revision=1
        ),
        actor_user_id="authority-actor",
        actor_project_id="authority-admin",
    )
    assert not await postgres_store.check_engram_source_eligibility(
        audience=tenant_audience, producer_project_id=publisher_b
    )
