"""Typed shared harness for SQLite and live source-purge proofs."""

from __future__ import annotations

from uuid import UUID, uuid4

from contextunity.core.cell_source import (
    CellSourceCommand,
    CellSourceRecord,
    CellSourceRef,
    CellSourceSubject,
    DeleteCellSourceCommand,
    NormalizationProfile,
)
from contextunity.core.engrams import EngramCommand, EngramEvidenceUuidRef, EngramKind

from contextunity.brain.core.config import reset_core_config, set_core_config
from contextunity.brain.core.config.main import BrainConfig, SourceLifecycleConfig
from contextunity.brain.core.exceptions import SourceLifecycleStateError
from contextunity.brain.source_lifecycle import PurgeDecision, SourceLifecycleUseCase
from contextunity.brain.storage.contracts import BrainStorageProtocol
from contextunity.brain.storage.postgres import PostgresBrainStore
from contextunity.brain.storage.postgres.store.helpers import fetch_all
from contextunity.brain.storage.sqlite import SqliteBrainStore


class AllowPurge:
    """Permit the lifecycle operation while the test owns policy proof."""

    async def decide(
        self, *, command: DeleteCellSourceCommand, producer_source_type: str
    ) -> PurgeDecision:
        del command, producer_source_type
        return "allow"


async def apply_source(
    store: BrainStorageProtocol, *, tenant_id: str, source_key: str, scope_path: str | None = None
) -> tuple[CellSourceRef, UUID, UUID]:
    """Create one canonical source member through the storage boundary."""
    source = CellSourceRef(
        source_key=source_key,
        source_uri=f"source://{source_key}",
        kind="knowledge",
    )
    source_scope = scope_path or f"purge.engrams.{source_key.replace('-', '_')}"
    created = await store.apply_cell_source_command(
        command=CellSourceCommand(
            operation_id=uuid4(),
            subject=CellSourceSubject(tenant_id=tenant_id),
            expected_revision_id=None,
            source=source,
            scope_path=source_scope,
            visibility="tenant",
            normalization_profile=NormalizationProfile(
                profile_id="knowledge", profile_version="1.0.0"
            ),
            records=(
                CellSourceRecord(
                    record_key="source",
                    search_text=f"Source bytes compiled into an Engram: {source_key}",
                    title="source.md",
                    payload={"filename": "source.md"},
                ),
            ),
        ),
        producer_source_type="manual",
    )
    cells = await store.query_cells(tenant_id=tenant_id, scope_path=source_scope)
    [cell] = [
        row
        for row in cells
        if row["content"] == f"Source bytes compiled into an Engram: {source_key}"
    ]
    return source, created.revision_id, UUID(str(cell["id"]))


async def advance_source(
    store: BrainStorageProtocol,
    *,
    tenant_id: str,
    source: CellSourceRef,
    revision_id: UUID,
    scope_path: str | None = None,
) -> UUID:
    """Advance a source head through the public source command."""
    source_scope = scope_path or f"purge.engrams.{source.source_key.replace('-', '_')}"
    replaced = await store.apply_cell_source_command(
        command=CellSourceCommand(
            operation_id=uuid4(),
            subject=CellSourceSubject(tenant_id=tenant_id),
            expected_revision_id=revision_id,
            source=source,
            scope_path=source_scope,
            visibility="tenant",
            normalization_profile=NormalizationProfile(
                profile_id="knowledge", profile_version="1.0.0"
            ),
            records=(
                CellSourceRecord(
                    record_key="replacement",
                    search_text="Replacement source member",
                    title="replacement.md",
                    payload={"filename": "replacement.md"},
                ),
            ),
        ),
        producer_source_type="manual",
    )
    return replaced.revision_id


def command(
    *,
    cell_id: UUID,
    previous: UUID | None = None,
    revision: int | None = None,
    markdown: str = "# Purge-bound Engram\n",
    operation_id: UUID | None = None,
) -> EngramCommand:
    """Build a typed Engram command, optionally retaining its operation identity."""
    return EngramCommand(
        operation_id=operation_id or uuid4(),
        markdown=markdown,
        kind=EngramKind.TOPOLOGY,
        linked_cell_ids=(cell_id,),
        evidence_refs=(EngramEvidenceUuidRef(kind="brain_cell", id=cell_id),),
        submitted_confidence=0.8,
        previous_engram_id=previous,
        expected_revision=revision,
    )


async def purge(
    store: BrainStorageProtocol,
    *,
    tenant_id: str,
    source: CellSourceRef,
    revision_id: UUID,
    max_dependency_rows: int,
    scope_path: str | None = None,
) -> None:
    """Run an allowed physical purge and assert its observable outcome."""
    set_core_config(
        BrainConfig(
            source_lifecycle=SourceLifecycleConfig(
                purge_enabled=True, max_dependency_rows=max_dependency_rows
            )
        )
    )
    try:
        result = await SourceLifecycleUseCase(store, purge_policy=AllowPurge()).delete(
            command=DeleteCellSourceCommand(
                operation_id=uuid4(),
                subject=CellSourceSubject(tenant_id=tenant_id),
                source=source,
                scope_path=scope_path or f"purge.engrams.{source.source_key.replace('-', '_')}",
                expected_revision_id=revision_id,
                purge=True,
            ),
            producer_source_type="manual",
        )
    finally:
        reset_core_config()
    if result.outcome != "purged":
        raise SourceLifecycleStateError(message=f"unexpected purge outcome: {result.outcome}")


def sqlite_purge_reconciliation_snapshot(
    store: SqliteBrainStore, *, tenant_id: str, revision_id: UUID
) -> tuple[int, int, int, int, int, int, int, int, int, int]:
    """Capture aggregate and source rows before a rejected SQLite purge."""
    with store.get_sqlite_connection() as connection:
        row = connection.execute(
            """
            SELECT
                (SELECT COUNT(*) FROM engrams WHERE tenant_id = ?) AS engrams,
                (SELECT COUNT(*) FROM engram_revisions WHERE tenant_id = ?) AS revisions,
                (SELECT COUNT(*) FROM engram_links WHERE tenant_id = ?) AS links,
                (SELECT COUNT(*) FROM engram_evidence WHERE tenant_id = ?) AS evidence,
                (SELECT COUNT(*) FROM engram_dependencies WHERE tenant_id = ?) AS dependencies,
                (SELECT COUNT(*) FROM engram_replays WHERE tenant_id = ?) AS replays,
                (SELECT COUNT(*) FROM engram_transitions WHERE tenant_id = ?) AS transitions,
                (SELECT COUNT(*) FROM cell_sources WHERE tenant_id = ? AND current_revision_id = ?) AS sources,
                (SELECT COUNT(*) FROM cell_source_revisions WHERE tenant_id = ? AND revision_id = ?) AS source_revisions,
                (SELECT COUNT(*) FROM cells WHERE tenant_id = ? AND source_revision_id = ?) AS cells
            """,
            (
                tenant_id,
                tenant_id,
                tenant_id,
                tenant_id,
                tenant_id,
                tenant_id,
                tenant_id,
                tenant_id,
                str(revision_id),
                tenant_id,
                str(revision_id),
                tenant_id,
                str(revision_id),
            ),
        ).fetchone()
    if row is None:
        raise AssertionError("SQLite purge snapshot returned no row")
    return (
        int(row[0]),
        int(row[1]),
        int(row[2]),
        int(row[3]),
        int(row[4]),
        int(row[5]),
        int(row[6]),
        int(row[7]),
        int(row[8]),
        int(row[9]),
    )


async def postgres_engram_counts(
    store: PostgresBrainStore, tenant_id: str
) -> tuple[int, int, int, int, int, int, int]:
    """Read every durable Engram aggregate table through tenant-scoped SQL."""
    async with await store.tenant_connection(tenant_id) as connection:
        rows = await fetch_all(
            connection,
            """
            SELECT
                (SELECT COUNT(*)::integer FROM engrams WHERE tenant_id = %(tenant_id)s) AS engrams,
                (SELECT COUNT(*)::integer FROM engram_revisions WHERE tenant_id = %(tenant_id)s) AS revisions,
                (SELECT COUNT(*)::integer FROM engram_links WHERE tenant_id = %(tenant_id)s) AS links,
                (SELECT COUNT(*)::integer FROM engram_evidence WHERE tenant_id = %(tenant_id)s) AS evidence,
                (SELECT COUNT(*)::integer FROM engram_dependencies WHERE tenant_id = %(tenant_id)s) AS dependencies,
                (SELECT COUNT(*)::integer FROM engram_replays WHERE tenant_id = %(tenant_id)s) AS replays,
                (SELECT COUNT(*)::integer FROM engram_transitions WHERE tenant_id = %(tenant_id)s) AS transitions
            """,
            {"tenant_id": tenant_id},
        )
    if len(rows) != 1:
        raise AssertionError(f"expected one Engram count row, got {len(rows)}")
    row = rows[0]
    engrams = row.get("engrams")
    revisions = row.get("revisions")
    links = row.get("links")
    evidence = row.get("evidence")
    dependencies = row.get("dependencies")
    replays = row.get("replays")
    transitions = row.get("transitions")
    if not isinstance(engrams, int):
        raise AssertionError(f"Engram count row is not typed: {row!r}")
    if not isinstance(revisions, int):
        raise AssertionError(f"Engram count row is not typed: {row!r}")
    if not isinstance(links, int):
        raise AssertionError(f"Engram count row is not typed: {row!r}")
    if not isinstance(evidence, int):
        raise AssertionError(f"Engram count row is not typed: {row!r}")
    if not isinstance(dependencies, int):
        raise AssertionError(f"Engram count row is not typed: {row!r}")
    if not isinstance(replays, int):
        raise AssertionError(f"Engram count row is not typed: {row!r}")
    if not isinstance(transitions, int):
        raise AssertionError(f"Engram count row is not typed: {row!r}")
    return engrams, revisions, links, evidence, dependencies, replays, transitions


__all__ = [
    "AllowPurge",
    "advance_source",
    "apply_source",
    "command",
    "purge",
    "postgres_engram_counts",
    "sqlite_purge_reconciliation_snapshot",
]
