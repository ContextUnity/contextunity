"""SQLite audit regressions for fail-closed Engram source purge receipts."""

from __future__ import annotations

import json
from uuid import uuid4

import pytest
from services.brain.tests.conftest import EngramSubjectFactory
from services.brain.tests.engram_evidence_test_support import create_edge
from services.brain.tests.engram_source_purge_support import apply_source as apply_source_for_audit
from services.brain.tests.engram_source_purge_support import command as command_for_audit
from services.brain.tests.engram_source_purge_support import purge as purge_for_audit
from services.brain.tests.engram_source_purge_support import (
    sqlite_purge_reconciliation_snapshot as purge_reconciliation_snapshot_for_audit,
)

from contextunity.brain.core.exceptions import BrainValidationError, SourceLifecycleStateError
from contextunity.brain.engrams.provenance import provenance_from_dependencies
from contextunity.brain.storage.sqlite import SqliteBrainStore


async def _populate_unrelated_evidence_ledger(
    store: SqliteBrainStore,
    *,
    tenant_id: str,
    count: int,
    engram_subject_factory: EngramSubjectFactory,
) -> None:
    """Create tenant-wide Engram evidence unrelated to the source under purge."""
    for index in range(count):
        _, _, supporting_cell_id = await apply_source_for_audit(
            store,
            tenant_id=tenant_id,
            source_key=f"unrelated-evidence-support-{index}",
            scope_path="purge.engrams.unrelated_evidence",
        )
        await store.curate_engram(
            subject=engram_subject_factory(tenant_id, "operator", "project"),
            tenant_id=tenant_id,
            user_id="operator",
            project_id="project",
            command=command_for_audit(
                cell_id=supporting_cell_id,
                markdown=f"# Unrelated evidence {index}\n",
            ),
        )


@pytest.mark.asyncio
async def test_purge_allows_exact_unrelated_engram_evidence_inventory_bound(
    sqlite_store: SqliteBrainStore,
    engram_subject_factory: EngramSubjectFactory,
) -> None:
    tenant_id = f"engram-source-purge-evidence-exact-{uuid4().hex}"
    source, revision_id, _ = await apply_source_for_audit(
        sqlite_store, tenant_id=tenant_id, source_key="unrelated-evidence-target"
    )
    await _populate_unrelated_evidence_ledger(
        sqlite_store, tenant_id=tenant_id, count=4, engram_subject_factory=engram_subject_factory
    )
    before = purge_reconciliation_snapshot_for_audit(
        sqlite_store, tenant_id=tenant_id, revision_id=revision_id
    )

    await purge_for_audit(
        sqlite_store,
        tenant_id=tenant_id,
        source=source,
        revision_id=revision_id,
        max_dependency_rows=7,
    )

    after = purge_reconciliation_snapshot_for_audit(
        sqlite_store, tenant_id=tenant_id, revision_id=revision_id
    )
    assert after[:7] == before[:7]
    assert after[7:] == (0, 0, 0)


@pytest.mark.asyncio
async def test_purge_rejects_overbound_unrelated_engram_evidence_without_mutation(
    sqlite_store: SqliteBrainStore,
    engram_subject_factory: EngramSubjectFactory,
) -> None:
    tenant_id = f"engram-source-purge-evidence-overbound-{uuid4().hex}"
    source, revision_id, _ = await apply_source_for_audit(
        sqlite_store, tenant_id=tenant_id, source_key="unrelated-evidence-target"
    )
    await _populate_unrelated_evidence_ledger(
        sqlite_store, tenant_id=tenant_id, count=4, engram_subject_factory=engram_subject_factory
    )
    snapshot = purge_reconciliation_snapshot_for_audit(
        sqlite_store, tenant_id=tenant_id, revision_id=revision_id
    )

    with pytest.raises(BrainValidationError, match="dependency bound"):
        await purge_for_audit(
            sqlite_store,
            tenant_id=tenant_id,
            source=source,
            revision_id=revision_id,
            max_dependency_rows=6,
        )

    assert (
        purge_reconciliation_snapshot_for_audit(
            sqlite_store, tenant_id=tenant_id, revision_id=revision_id
        )
        == snapshot
    )


@pytest.mark.asyncio
async def test_purge_rejects_tenant_evidence_audit_plus_doomed_closure_over_bound_without_mutation(
    sqlite_store: SqliteBrainStore,
    engram_subject_factory: EngramSubjectFactory,
) -> None:
    """Kill accounting that omits tenant-wide audit rows from the purge bound."""
    tenant_id = f"engram-source-purge-audit-closure-{uuid4().hex}"
    source, revision_id, source_cell_id = await apply_source_for_audit(
        sqlite_store, tenant_id=tenant_id, source_key="audit-closure-target"
    )
    original = await sqlite_store.curate_engram(
        subject=engram_subject_factory(tenant_id, "operator", "project"),
        tenant_id=tenant_id,
        user_id="operator",
        project_id="project",
        command=command_for_audit(cell_id=source_cell_id),
    )
    successor = await sqlite_store.curate_engram(
        subject=engram_subject_factory(tenant_id, "operator", "project"),
        tenant_id=tenant_id,
        user_id="operator",
        project_id="project",
        command=command_for_audit(
            cell_id=source_cell_id,
            previous=original.engram_id,
            revision=original.revision,
        ),
    )
    await _populate_unrelated_evidence_ledger(
        sqlite_store, tenant_id=tenant_id, count=2, engram_subject_factory=engram_subject_factory
    )
    snapshot = purge_reconciliation_snapshot_for_audit(
        sqlite_store, tenant_id=tenant_id, revision_id=revision_id
    )

    with pytest.raises(BrainValidationError, match="dependency bound"):
        await purge_for_audit(
            sqlite_store,
            tenant_id=tenant_id,
            source=source,
            revision_id=revision_id,
            max_dependency_rows=16,
        )

    assert (
        purge_reconciliation_snapshot_for_audit(
            sqlite_store, tenant_id=tenant_id, revision_id=revision_id
        )
        == snapshot
    )
    assert successor.engram_id != original.engram_id


@pytest.mark.asyncio
async def test_purge_rejects_malformed_unrelated_engram_evidence_within_bound_without_mutation(
    sqlite_store: SqliteBrainStore,
    engram_subject_factory: EngramSubjectFactory,
) -> None:
    tenant_id = f"engram-source-purge-evidence-malformed-{uuid4().hex}"
    source, revision_id, _ = await apply_source_for_audit(
        sqlite_store, tenant_id=tenant_id, source_key="unrelated-evidence-target"
    )
    await _populate_unrelated_evidence_ledger(
        sqlite_store, tenant_id=tenant_id, count=4, engram_subject_factory=engram_subject_factory
    )
    with sqlite_store.get_sqlite_connection() as connection:
        connection.execute(
            "UPDATE engram_evidence SET reference_json = ? WHERE tenant_id = ?",
            (json.dumps({"kind": "unknown_evidence"}), tenant_id),
        )
    snapshot = purge_reconciliation_snapshot_for_audit(
        sqlite_store, tenant_id=tenant_id, revision_id=revision_id
    )

    with pytest.raises(SourceLifecycleStateError, match="Engram purge dependency reconciliation"):
        await purge_for_audit(
            sqlite_store,
            tenant_id=tenant_id,
            source=source,
            revision_id=revision_id,
            max_dependency_rows=8,
        )

    assert (
        purge_reconciliation_snapshot_for_audit(
            sqlite_store, tenant_id=tenant_id, revision_id=revision_id
        )
        == snapshot
    )


@pytest.mark.asyncio
async def test_purge_rejects_malformed_or_overbound_receipts_without_mutation(
    sqlite_store: SqliteBrainStore,
) -> None:
    for case in ("malformed", "overbound"):
        tenant_id = f"engram-source-purge-receipt-{case}-{uuid4().hex}"
        source, revision_id, source_cell_id = await apply_source_for_audit(
            sqlite_store, tenant_id=tenant_id, source_key=f"receipt-{case}"
        )
        _, _, supporting_cell_id = await apply_source_for_audit(
            sqlite_store,
            tenant_id=tenant_id,
            source_key=f"receipt-support-{case}",
            scope_path=f"purge.engrams.receipt_{case}",
        )
        for _ in range(5 if case == "overbound" else 1):
            await create_edge(
                sqlite_store,
                tenant_id=tenant_id,
                source_cell_id=source_cell_id,
                target_cell_id=supporting_cell_id,
            )
        if case == "malformed":
            with sqlite_store.get_sqlite_connection() as connection:
                connection.execute(
                    "UPDATE cell_edge_commands SET canonical_payload_bytes = ? WHERE tenant_id = ?",
                    (b"not-a-canonical-cell-edge-receipt", tenant_id),
                )
        snapshot = purge_reconciliation_snapshot_for_audit(
            sqlite_store, tenant_id=tenant_id, revision_id=revision_id
        )

        with pytest.raises(
            SourceLifecycleStateError if case == "malformed" else BrainValidationError
        ):
            await purge_for_audit(
                sqlite_store,
                tenant_id=tenant_id,
                source=source,
                revision_id=revision_id,
                max_dependency_rows=4 if case == "overbound" else 50_000,
                scope_path=f"purge.engrams.receipt_{case}",
            )

        assert (
            purge_reconciliation_snapshot_for_audit(
                sqlite_store, tenant_id=tenant_id, revision_id=revision_id
            )
            == snapshot
        )


@pytest.mark.asyncio
async def test_purge_rejects_consistent_extra_provenance_and_index_without_mutation(
    sqlite_store: SqliteBrainStore, engram_subject_factory: EngramSubjectFactory
) -> None:
    tenant_id = f"engram-source-purge-extra-{uuid4().hex}"
    source, revision_id, source_cell_id = await apply_source_for_audit(
        sqlite_store, tenant_id=tenant_id, source_key="extra-source"
    )
    _, _, unrelated_cell_id = await apply_source_for_audit(
        sqlite_store,
        tenant_id=tenant_id,
        source_key="extra-unrelated",
        scope_path="purge.engrams.extra_source",
    )
    created = await sqlite_store.curate_engram(
        subject=engram_subject_factory(tenant_id, "operator", "project"),
        tenant_id=tenant_id,
        user_id="operator",
        project_id="project",
        command=command_for_audit(cell_id=source_cell_id),
    )
    unrelated = await sqlite_store.curate_engram(
        subject=engram_subject_factory(tenant_id, "operator", "project"),
        tenant_id=tenant_id,
        user_id="operator",
        project_id="project",
        command=command_for_audit(
            cell_id=unrelated_cell_id,
            markdown="# Purge extra unrelated\n",
        ),
    )
    extra = unrelated.provenance.dependencies[0]
    provenance = provenance_from_dependencies(
        (*created.provenance.dependencies, extra), created.evidence_refs
    )
    with sqlite_store.get_sqlite_connection() as connection:
        connection.execute(
            "UPDATE engram_revisions SET provenance = ? WHERE tenant_id = ? AND engram_id = ?",
            (json.dumps([provenance.model_dump(mode="json")]), tenant_id, str(created.engram_id)),
        )
        connection.execute(
            """INSERT INTO engram_dependencies (
                engram_id, revision, tenant_id, project_id, dependency_kind, dependency_id,
                source_id, source_revision_id, source_content_hash, source_manifest_hash
            ) VALUES (?, 1, ?, 'project', 'brain_cell', ?, ?, ?, ?, ?)""",
            (
                str(created.engram_id),
                tenant_id,
                str(extra.cell_id),
                str(extra.source_id),
                str(extra.source_revision_id),
                extra.content_hash,
                extra.manifest_hash,
            ),
        )
    snapshot = purge_reconciliation_snapshot_for_audit(
        sqlite_store, tenant_id=tenant_id, revision_id=revision_id
    )

    with pytest.raises(SourceLifecycleStateError, match="Engram purge dependency reconciliation"):
        await purge_for_audit(
            sqlite_store,
            tenant_id=tenant_id,
            source=source,
            revision_id=revision_id,
            max_dependency_rows=50_000,
            scope_path="purge.engrams.extra_source",
        )

    assert (
        purge_reconciliation_snapshot_for_audit(
            sqlite_store, tenant_id=tenant_id, revision_id=revision_id
        )
        == snapshot
    )


@pytest.mark.asyncio
async def test_purge_rejects_overbound_unrelated_receipt_inventory_without_mutation(
    sqlite_store: SqliteBrainStore,
) -> None:
    tenant_id = f"engram-source-purge-unrelated-receipts-{uuid4().hex}"
    source, revision_id, _ = await apply_source_for_audit(
        sqlite_store, tenant_id=tenant_id, source_key="unrelated-receipts"
    )
    support_cells = [
        (
            await apply_source_for_audit(
                sqlite_store,
                tenant_id=tenant_id,
                source_key=f"unrelated-receipt-support-{index}",
                scope_path="purge.engrams.unrelated_receipts",
            )
        )[2]
        for index in range(7)
    ]
    for index in range(6):
        await create_edge(
            sqlite_store,
            tenant_id=tenant_id,
            source_cell_id=support_cells[index],
            target_cell_id=support_cells[index + 1],
        )
    snapshot = purge_reconciliation_snapshot_for_audit(
        sqlite_store, tenant_id=tenant_id, revision_id=revision_id
    )

    with pytest.raises(BrainValidationError, match="dependency bound"):
        await purge_for_audit(
            sqlite_store,
            tenant_id=tenant_id,
            source=source,
            revision_id=revision_id,
            max_dependency_rows=6,
        )

    assert (
        purge_reconciliation_snapshot_for_audit(
            sqlite_store, tenant_id=tenant_id, revision_id=revision_id
        )
        == snapshot
    )


@pytest.mark.asyncio
@pytest.mark.parametrize(
    "corruption",
    ("predecessor_lifecycle", "predecessor_revision", "transition_metadata", "successor_coherence"),
)
async def test_purge_rejects_corrupt_supersession_closure_without_mutation(
    sqlite_store: SqliteBrainStore, corruption: str, engram_subject_factory: EngramSubjectFactory
) -> None:
    tenant_id = f"engram-source-purge-transition-{corruption}-{uuid4().hex}"
    _, _, predecessor_cell_id = await apply_source_for_audit(
        sqlite_store, tenant_id=tenant_id, source_key="transition-predecessor"
    )
    source, revision_id, successor_cell_id = await apply_source_for_audit(
        sqlite_store,
        tenant_id=tenant_id,
        source_key="transition-successor",
        scope_path="purge.engrams.transition_predecessor",
    )
    predecessor = await sqlite_store.curate_engram(
        subject=engram_subject_factory(tenant_id, "operator", "project"),
        tenant_id=tenant_id,
        user_id="operator",
        project_id="project",
        command=command_for_audit(cell_id=predecessor_cell_id),
    )
    successor = await sqlite_store.curate_engram(
        subject=engram_subject_factory(tenant_id, "operator", "project"),
        tenant_id=tenant_id,
        user_id="operator",
        project_id="project",
        command=command_for_audit(
            cell_id=successor_cell_id,
            previous=predecessor.engram_id,
            revision=predecessor.revision,
        ),
    )
    mutations = {
        "predecessor_lifecycle": (
            "UPDATE engrams SET lifecycle = 'active' WHERE tenant_id = ? AND engram_id = ?",
            (tenant_id, str(predecessor.engram_id)),
        ),
        "predecessor_revision": (
            "UPDATE engrams SET aggregate_revision = 3 WHERE tenant_id = ? AND engram_id = ?",
            (tenant_id, str(predecessor.engram_id)),
        ),
        "transition_metadata": (
            "UPDATE engram_transitions SET previous_lifecycle = 'draft' WHERE tenant_id = ? AND engram_id = ?",
            (tenant_id, str(predecessor.engram_id)),
        ),
        "successor_coherence": (
            "UPDATE engram_transitions SET request_digest = ? WHERE tenant_id = ? AND engram_id = ?",
            ("wrong-successor-operation", tenant_id, str(predecessor.engram_id)),
        ),
    }
    with sqlite_store.get_sqlite_connection() as connection:
        statement, params = mutations[corruption]
        connection.execute(statement, params)
    snapshot = purge_reconciliation_snapshot_for_audit(
        sqlite_store, tenant_id=tenant_id, revision_id=revision_id
    )

    with pytest.raises(SourceLifecycleStateError, match="Engram purge dependency reconciliation"):
        await purge_for_audit(
            sqlite_store,
            tenant_id=tenant_id,
            source=source,
            revision_id=revision_id,
            max_dependency_rows=50_000,
            scope_path="purge.engrams.transition_predecessor",
        )

    assert (
        purge_reconciliation_snapshot_for_audit(
            sqlite_store, tenant_id=tenant_id, revision_id=revision_id
        )
        == snapshot
    )
    assert successor.engram_id != predecessor.engram_id
