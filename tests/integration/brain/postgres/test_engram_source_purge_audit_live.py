"""Live PostgreSQL audit regressions for fail-closed Engram source purge receipts."""

from __future__ import annotations

import json
from uuid import uuid4

import pytest
from contextunity.brain.core.exceptions import BrainValidationError, SourceLifecycleStateError
from contextunity.brain.engrams.edge_evidence_receipts import EngramVerifiedSubject
from contextunity.brain.engrams.provenance import provenance_from_dependencies
from contextunity.brain.storage.postgres import PostgresBrainStore
from contextunity.brain.storage.postgres.store.helpers import fetch_all
from contextunity.core import ContextToken
from contextunity.core.authz.context import VerifiedAuthContext
from contextunity.core.permissions import Permissions
from contextunity.core.tokens import ProjectBound, TokenBuilder

from services.brain.tests.engram_evidence_test_support import create_edge
from services.brain.tests.engram_source_purge_support import apply_source as apply_source_for_audit
from services.brain.tests.engram_source_purge_support import command as command_for_audit
from services.brain.tests.engram_source_purge_support import purge as purge_for_audit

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
        agent_id="engram-purge-audit-postgres-live",
    )
    auth_context = VerifiedAuthContext.from_token(
        token, "engram-purge-audit-postgres-live", project_binding=project, active_tenant=tenant_id
    )
    return EngramVerifiedSubject.from_auth_context(auth_context, tenant_id=tenant_id)


async def _populate_unrelated_evidence_ledger(store: PostgresBrainStore, *, tenant_id: str, count: int) -> None:
    """Create tenant-wide Engram evidence unrelated to the source under purge."""
    for index in range(count):
        _, _, supporting_cell_id = await apply_source_for_audit(
            store,
            tenant_id=tenant_id,
            source_key=f"unrelated-evidence-support-{index}",
            scope_path="purge.engrams.unrelated_evidence",
        )
        await store.curate_engram(
            subject=_subject(tenant_id, "operator", "project"),
            tenant_id=tenant_id,
            user_id="operator",
            project_id="project",
            command=command_for_audit(
                cell_id=supporting_cell_id,
                markdown=f"# Unrelated evidence {index}\n",
            ),
        )


@pytest.mark.asyncio
async def test_live_purge_allows_exact_unrelated_engram_evidence_inventory_bound(
    postgres_store: PostgresBrainStore,
) -> None:
    tenant_id = f"engram-source-purge-evidence-exact-{uuid4().hex}"
    source, revision_id, _ = await apply_source_for_audit(
        postgres_store, tenant_id=tenant_id, source_key="unrelated-evidence-target"
    )
    await _populate_unrelated_evidence_ledger(postgres_store, tenant_id=tenant_id, count=4)
    before = await _snapshot(postgres_store, tenant_id=tenant_id, revision_id=str(revision_id))

    await purge_for_audit(
        postgres_store,
        tenant_id=tenant_id,
        source=source,
        revision_id=revision_id,
        max_dependency_rows=11,
    )

    after = await _snapshot(postgres_store, tenant_id=tenant_id, revision_id=str(revision_id))
    assert after[:7] == before[:7]
    assert after[7:] == (0, 0, 0)


@pytest.mark.asyncio
async def test_live_purge_rejects_overbound_unrelated_engram_evidence_without_mutation(
    postgres_store: PostgresBrainStore,
) -> None:
    tenant_id = f"engram-source-purge-evidence-overbound-{uuid4().hex}"
    source, revision_id, _ = await apply_source_for_audit(
        postgres_store, tenant_id=tenant_id, source_key="unrelated-evidence-target"
    )
    await _populate_unrelated_evidence_ledger(postgres_store, tenant_id=tenant_id, count=4)
    snapshot = await _snapshot(postgres_store, tenant_id=tenant_id, revision_id=str(revision_id))

    with pytest.raises(BrainValidationError, match="dependency bound"):
        await purge_for_audit(
            postgres_store,
            tenant_id=tenant_id,
            source=source,
            revision_id=revision_id,
            max_dependency_rows=10,
        )

    assert await _snapshot(postgres_store, tenant_id=tenant_id, revision_id=str(revision_id)) == snapshot


@pytest.mark.asyncio
async def test_live_purge_rejects_malformed_unrelated_engram_evidence_within_bound_without_mutation(
    postgres_store: PostgresBrainStore,
) -> None:
    tenant_id = f"engram-source-purge-evidence-malformed-{uuid4().hex}"
    source, revision_id, _ = await apply_source_for_audit(
        postgres_store, tenant_id=tenant_id, source_key="unrelated-evidence-target"
    )
    await _populate_unrelated_evidence_ledger(postgres_store, tenant_id=tenant_id, count=4)
    async with await postgres_store.tenant_connection(tenant_id) as connection:
        await connection.execute(
            "UPDATE engram_evidence SET reference_json = %(reference_json)s::jsonb WHERE tenant_id = %(tenant_id)s",
            {"reference_json": json.dumps({"kind": "unknown_evidence"}), "tenant_id": tenant_id},
        )
        await connection.commit()
    snapshot = await _snapshot(postgres_store, tenant_id=tenant_id, revision_id=str(revision_id))

    with pytest.raises(SourceLifecycleStateError, match="Engram purge dependency reconciliation"):
        await purge_for_audit(
            postgres_store,
            tenant_id=tenant_id,
            source=source,
            revision_id=revision_id,
            max_dependency_rows=8,
        )

    assert await _snapshot(postgres_store, tenant_id=tenant_id, revision_id=str(revision_id)) == snapshot


async def _snapshot(store: PostgresBrainStore, *, tenant_id: str, revision_id: str) -> tuple[int, ...]:
    async with await store.tenant_connection(tenant_id) as connection:
        rows = await fetch_all(
            connection,
            """SELECT
                (SELECT COUNT(*)::integer FROM engrams WHERE tenant_id = %(tenant_id)s) AS engrams,
                (SELECT COUNT(*)::integer FROM engram_revisions WHERE tenant_id = %(tenant_id)s) AS revisions,
                (SELECT COUNT(*)::integer FROM engram_links WHERE tenant_id = %(tenant_id)s) AS links,
                (SELECT COUNT(*)::integer FROM engram_evidence WHERE tenant_id = %(tenant_id)s) AS evidence,
                (SELECT COUNT(*)::integer FROM engram_dependencies WHERE tenant_id = %(tenant_id)s) AS dependencies,
                (SELECT COUNT(*)::integer FROM engram_replays WHERE tenant_id = %(tenant_id)s) AS replays,
                (SELECT COUNT(*)::integer FROM engram_transitions WHERE tenant_id = %(tenant_id)s) AS transitions,
                (SELECT COUNT(*)::integer FROM cell_sources WHERE tenant_id = %(tenant_id)s AND current_revision_id::text = %(revision_id)s) AS sources,
                (SELECT COUNT(*)::integer FROM cell_source_revisions WHERE tenant_id = %(tenant_id)s AND revision_id::text = %(revision_id)s) AS revisions_for_source,
                (SELECT COUNT(*)::integer FROM cells WHERE tenant_id = %(tenant_id)s AND source_revision_id::text = %(revision_id)s) AS source_cells""",
            {"tenant_id": tenant_id, "revision_id": revision_id},
        )
    assert len(rows) == 1
    return tuple(value for value in rows[0].values() if isinstance(value, int))


@pytest.mark.asyncio
async def test_live_purge_rejects_malformed_or_overbound_receipts_without_mutation(
    postgres_store: PostgresBrainStore,
) -> None:
    for case in ("malformed", "overbound"):
        tenant_id = f"engram-source-purge-receipt-{case}-{uuid4().hex}"
        source, revision_id, source_cell_id = await apply_source_for_audit(
            postgres_store, tenant_id=tenant_id, source_key=f"receipt-{case}"
        )
        _, _, supporting_cell_id = await apply_source_for_audit(
            postgres_store,
            tenant_id=tenant_id,
            source_key=f"receipt-support-{case}",
            scope_path=f"purge.engrams.receipt_{case}",
        )
        for _ in range(5 if case == "overbound" else 1):
            await create_edge(
                postgres_store,
                tenant_id=tenant_id,
                source_cell_id=source_cell_id,
                target_cell_id=supporting_cell_id,
            )
        if case == "malformed":
            async with await postgres_store.tenant_connection(tenant_id) as connection:
                await connection.execute(
                    "UPDATE cell_edge_commands SET canonical_payload_bytes = %(payload)s WHERE tenant_id = %(tenant_id)s",
                    {"payload": b"not-a-canonical-cell-edge-receipt", "tenant_id": tenant_id},
                )
                await connection.commit()
        snapshot = await _snapshot(postgres_store, tenant_id=tenant_id, revision_id=str(revision_id))

        with pytest.raises(SourceLifecycleStateError if case == "malformed" else BrainValidationError):
            await purge_for_audit(
                postgres_store,
                tenant_id=tenant_id,
                source=source,
                revision_id=revision_id,
                max_dependency_rows=4 if case == "overbound" else 50_000,
                scope_path=f"purge.engrams.receipt_{case}",
            )

        assert await _snapshot(postgres_store, tenant_id=tenant_id, revision_id=str(revision_id)) == snapshot


@pytest.mark.asyncio
async def test_live_purge_rejects_consistent_extra_provenance_and_index_without_mutation(
    postgres_store: PostgresBrainStore,
) -> None:
    tenant_id = f"engram-source-purge-extra-{uuid4().hex}"
    source, revision_id, source_cell_id = await apply_source_for_audit(
        postgres_store, tenant_id=tenant_id, source_key="extra-source"
    )
    _, _, unrelated_cell_id = await apply_source_for_audit(
        postgres_store,
        tenant_id=tenant_id,
        source_key="extra-unrelated",
        scope_path="purge.engrams.extra_source",
    )
    created = await postgres_store.curate_engram(
        subject=_subject(tenant_id, "operator", "project"),
        tenant_id=tenant_id,
        user_id="operator",
        project_id="project",
        command=command_for_audit(cell_id=source_cell_id, markdown="# Purge extra source\n"),
    )
    unrelated = await postgres_store.curate_engram(
        subject=_subject(tenant_id, "operator", "project"),
        tenant_id=tenant_id,
        user_id="operator",
        project_id="project",
        command=command_for_audit(cell_id=unrelated_cell_id, markdown="# Purge extra unrelated\n"),
    )
    extra = unrelated.provenance.dependencies[0]
    provenance = provenance_from_dependencies((*created.provenance.dependencies, extra), created.evidence_refs)
    async with await postgres_store.tenant_connection(tenant_id) as connection:
        await connection.execute(
            "UPDATE engram_revisions SET provenance = %(provenance)s::jsonb WHERE tenant_id = %(tenant_id)s AND engram_id = %(engram_id)s::uuid",
            {
                "provenance": json.dumps([provenance.model_dump(mode="json")]),
                "tenant_id": tenant_id,
                "engram_id": str(created.engram_id),
            },
        )
        await connection.execute(
            """INSERT INTO engram_dependencies (
                engram_id, revision, tenant_id, project_id, dependency_kind, dependency_id,
                source_id, source_revision_id, source_content_hash, source_manifest_hash
            ) VALUES (%(engram_id)s::uuid, 1, %(tenant_id)s, 'project', 'brain_cell',
                %(dependency_id)s::uuid, %(source_id)s::uuid, %(source_revision_id)s::uuid,
                %(content_hash)s, %(manifest_hash)s)""",
            {
                "engram_id": str(created.engram_id),
                "tenant_id": tenant_id,
                "dependency_id": str(extra.cell_id),
                "source_id": str(extra.source_id),
                "source_revision_id": str(extra.source_revision_id),
                "content_hash": extra.content_hash,
                "manifest_hash": extra.manifest_hash,
            },
        )
        await connection.commit()
    snapshot = await _snapshot(postgres_store, tenant_id=tenant_id, revision_id=str(revision_id))

    with pytest.raises(SourceLifecycleStateError, match="Engram purge dependency reconciliation"):
        await purge_for_audit(
            postgres_store,
            tenant_id=tenant_id,
            source=source,
            revision_id=revision_id,
            max_dependency_rows=50_000,
            scope_path="purge.engrams.extra_source",
        )

    assert await _snapshot(postgres_store, tenant_id=tenant_id, revision_id=str(revision_id)) == snapshot


@pytest.mark.asyncio
async def test_live_purge_rejects_overbound_unrelated_receipt_inventory_without_mutation(
    postgres_store: PostgresBrainStore,
) -> None:
    tenant_id = f"engram-source-purge-unrelated-receipts-{uuid4().hex}"
    source, revision_id, _ = await apply_source_for_audit(
        postgres_store, tenant_id=tenant_id, source_key="unrelated-receipts"
    )
    support_cells = [
        (
            await apply_source_for_audit(
                postgres_store,
                tenant_id=tenant_id,
                source_key=f"unrelated-receipt-support-{index}",
                scope_path="purge.engrams.unrelated_receipts",
            )
        )[2]
        for index in range(7)
    ]
    for index in range(6):
        await create_edge(
            postgres_store,
            tenant_id=tenant_id,
            source_cell_id=support_cells[index],
            target_cell_id=support_cells[index + 1],
        )
    snapshot = await _snapshot(postgres_store, tenant_id=tenant_id, revision_id=str(revision_id))

    with pytest.raises(BrainValidationError, match="dependency bound"):
        await purge_for_audit(
            postgres_store,
            tenant_id=tenant_id,
            source=source,
            revision_id=revision_id,
            max_dependency_rows=6,
        )

    assert await _snapshot(postgres_store, tenant_id=tenant_id, revision_id=str(revision_id)) == snapshot


@pytest.mark.asyncio
@pytest.mark.parametrize(
    "corruption",
    ("predecessor_lifecycle", "predecessor_revision", "transition_metadata", "successor_coherence"),
)
async def test_live_purge_rejects_corrupt_supersession_closure_without_mutation(
    postgres_store: PostgresBrainStore, corruption: str
) -> None:
    tenant_id = f"engram-source-purge-transition-{corruption}-{uuid4().hex}"
    _, _, predecessor_cell_id = await apply_source_for_audit(
        postgres_store, tenant_id=tenant_id, source_key="transition-predecessor"
    )
    source, revision_id, successor_cell_id = await apply_source_for_audit(
        postgres_store,
        tenant_id=tenant_id,
        source_key="transition-successor",
        scope_path="purge.engrams.transition_predecessor",
    )
    predecessor = await postgres_store.curate_engram(
        subject=_subject(tenant_id, "operator", "project"),
        tenant_id=tenant_id,
        user_id="operator",
        project_id="project",
        command=command_for_audit(cell_id=predecessor_cell_id),
    )
    successor = await postgres_store.curate_engram(
        subject=_subject(tenant_id, "operator", "project"),
        tenant_id=tenant_id,
        user_id="operator",
        project_id="project",
        command=command_for_audit(
            cell_id=successor_cell_id, previous=predecessor.engram_id, revision=predecessor.revision
        ),
    )
    async with await postgres_store.tenant_connection(tenant_id) as connection:
        if corruption == "predecessor_lifecycle":
            await connection.execute(
                "UPDATE engrams SET lifecycle = 'active' WHERE tenant_id = %(tenant_id)s AND engram_id = %(engram_id)s::uuid",
                {"tenant_id": tenant_id, "engram_id": str(predecessor.engram_id)},
            )
        elif corruption == "predecessor_revision":
            await connection.execute(
                "UPDATE engrams SET aggregate_revision = 3 WHERE tenant_id = %(tenant_id)s AND engram_id = %(engram_id)s::uuid",
                {"tenant_id": tenant_id, "engram_id": str(predecessor.engram_id)},
            )
        elif corruption == "transition_metadata":
            await connection.execute(
                "UPDATE engram_transitions SET previous_lifecycle = 'draft' WHERE tenant_id = %(tenant_id)s AND engram_id = %(engram_id)s::uuid",
                {"tenant_id": tenant_id, "engram_id": str(predecessor.engram_id)},
            )
        else:
            await connection.execute(
                "UPDATE engram_transitions SET request_digest = 'wrong-successor-operation' WHERE tenant_id = %(tenant_id)s AND engram_id = %(engram_id)s::uuid",
                {"tenant_id": tenant_id, "engram_id": str(predecessor.engram_id)},
            )
        await connection.commit()
    snapshot = await _snapshot(postgres_store, tenant_id=tenant_id, revision_id=str(revision_id))

    with pytest.raises(SourceLifecycleStateError, match="Engram purge dependency reconciliation"):
        await purge_for_audit(
            postgres_store,
            tenant_id=tenant_id,
            source=source,
            revision_id=revision_id,
            max_dependency_rows=50_000,
            scope_path="purge.engrams.transition_predecessor",
        )

    assert await _snapshot(postgres_store, tenant_id=tenant_id, revision_id=str(revision_id)) == snapshot
    assert successor.engram_id != predecessor.engram_id
