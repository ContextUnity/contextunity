"""Backend contract behavior tests."""

from __future__ import annotations

from typing import Literal
from uuid import UUID, uuid4

import pytest
from contextunity.core.cell_edges import (
    CellEdgeReviewInput,
    CellRelation,
    CreateCellEdgeMutation,
    CreateCellEdgesInput,
    TraverseCellGraphInput,
    UuidCellEdgeEvidenceRef,
)
from contextunity.core.cell_source import (
    CellSourceCommand,
    CellSourceRecord,
    CellSourceSubject,
    DeleteCellSourceCommand,
    KnowledgePresentation,
    KnowledgeSourceRef,
    NormalizationProfile,
)
from contextunity.core.search_cells import SearchScope

from contextunity.brain.core.config import reset_core_config, set_core_config
from contextunity.brain.core.config.main import BrainConfig, SourceLifecycleConfig
from contextunity.brain.search_cells import AuthorizedSearchScope
from contextunity.brain.source_lifecycle import SourceLifecycleUseCase
from contextunity.brain.storage.postgres import PostgresBrainStore
from contextunity.brain.storage.postgres.store.helpers import fetch_all
from contextunity.brain.storage.sqlite import SqliteBrainStore


async def _assert_purge_removes_cell_edge_evidence_dependency(
    store: SqliteBrainStore | PostgresBrainStore,
    *,
    tenant_id: str,
) -> None:
    """Purge removes an edge whose only source dependency is immutable evidence."""
    subject = CellSourceSubject(tenant_id=tenant_id)
    source = KnowledgeSourceRef(source_key="purge-evidence-dependency")
    created = await store.apply_cell_source_command(
        command=CellSourceCommand(
            operation_id=uuid4(),
            subject=subject,
            expected_revision_id=None,
            source=source,
            scope_path="wave2.purge.evidence",
            visibility="tenant",
            normalization_profile=NormalizationProfile(
                profile_id="knowledge", profile_version="1.0.0"
            ),
            records=(
                CellSourceRecord(
                    record_key="root",
                    search_text="purge-bound source evidence",
                    presentation=KnowledgePresentation(filename="purge-evidence.md"),
                ),
            ),
        ),
        producer_source_type="manual",
    )
    [source_cell] = await store.query_cells(tenant_id=tenant_id, scope_path="wave2.purge.evidence")
    left = await store.upsert_cell(
        tenant_id=tenant_id,
        cell_kind="concept",
        content="standalone left endpoint",
        source_type="manual",
        scope_path="wave2.purge.graph",
    )
    right = await store.upsert_cell(
        tenant_id=tenant_id,
        cell_kind="concept",
        content="standalone right endpoint",
        source_type="manual",
        scope_path="wave2.purge.graph",
    )
    left_id = UUID(str(left["id"]))
    right_id = UUID(str(right["id"]))
    source_cell_id = UUID(str(source_cell["id"]))
    assert await store.validate_cell_edge_evidence(
        tenant_id=tenant_id,
        user_id=None,
        project_id=None,
        refs=(UuidCellEdgeEvidenceRef(kind="brain_cell", id=source_cell_id),),
    )
    if isinstance(store, PostgresBrainStore):
        async with await store.tenant_connection(tenant_id) as connection:
            assert await store.resolve_cell_edge_evidence(
                connection,
                tenant_id=tenant_id,
                user_id=None,
                project_id=None,
                refs=(UuidCellEdgeEvidenceRef(kind="brain_cell", id=source_cell_id),),
                lock=True,
            )
    assert await store.validate_cell_edge_endpoints(
        tenant_id=tenant_id,
        user_id=None,
        endpoint_pairs=((left_id, right_id),),
    ) == (True,)
    edge_result = await store.create_cell_edges(
        tenant_id=tenant_id,
        user_id=None,
        request=CreateCellEdgesInput(
            tenant_id=tenant_id,
            mutations=(
                CreateCellEdgeMutation(
                    command_id=uuid4(),
                    source_cell_id=left_id,
                    target_cell_id=right_id,
                    relation=CellRelation.SUPPORTS,
                    weight=0.5,
                    evidence_refs=(UuidCellEdgeEvidenceRef(kind="brain_cell", id=source_cell_id),),
                    review=CellEdgeReviewInput(review_state="not_required"),
                ),
            ),
        ),
    )
    assert edge_result.decision == "applied", edge_result
    assert await _cell_edge_receipt_counts(store, tenant_id=tenant_id) == (1, 0)

    class AllowPurge:
        async def decide(
            self,
            *,
            command: DeleteCellSourceCommand,
            producer_source_type: str,
        ) -> Literal["allow"]:
            del command, producer_source_type
            return "allow"

    set_core_config(BrainConfig(source_lifecycle=SourceLifecycleConfig(purge_enabled=True)))
    try:
        purged = await SourceLifecycleUseCase(store, purge_policy=AllowPurge()).delete(
            command=DeleteCellSourceCommand(
                operation_id=uuid4(),
                subject=subject,
                source=source,
                scope_path="wave2.purge.evidence",
                expected_revision_id=created.revision_id,
                purge=True,
            ),
            producer_source_type="manual",
        )
    finally:
        reset_core_config()

    traversal = await store.traverse_cell_graph(
        project_id=None,
        authorized_scope=AuthorizedSearchScope(
            tenant_id=tenant_id,
            principal_id="reader",
            user_id=None,
            effective_permissions=("brain:read",),
            scope=SearchScope(mode="tenant"),
        ),
        request=TraverseCellGraphInput(
            tenant_id=tenant_id,
            entrypoint_ids=(left_id,),
            relations=(CellRelation.SUPPORTS,),
            scope=SearchScope(mode="tenant"),
            max_hops=1,
            limit=1,
        ),
        allowed_relations=(CellRelation.SUPPORTS,),
    )

    assert purged.outcome == "purged"
    assert await store.get_cell(tenant_id=tenant_id, cell_id=str(source_cell_id)) is None
    assert await _cell_edge_counts(store, tenant_id=tenant_id) == (0, 0)
    assert await _cell_edge_receipt_counts(store, tenant_id=tenant_id) == (0, 0)
    assert traversal.edges == ()


async def _cell_edge_counts(
    store: SqliteBrainStore | PostgresBrainStore,
    *,
    tenant_id: str,
) -> tuple[int, int]:
    if isinstance(store, SqliteBrainStore):
        with store.get_sqlite_connection() as connection:
            edges = connection.execute(
                "SELECT COUNT(*) FROM cell_edges WHERE tenant_id = ?", (tenant_id,)
            ).fetchone()
            revisions = connection.execute(
                "SELECT COUNT(*) FROM cell_edge_revisions WHERE tenant_id = ?", (tenant_id,)
            ).fetchone()
        assert edges is not None
        assert revisions is not None
        return int(edges[0]), int(revisions[0])
    async with await store.tenant_connection(tenant_id) as connection:
        rows = await fetch_all(
            connection,
            """
            SELECT
                (SELECT COUNT(*)::integer FROM cell_edges WHERE tenant_id = %(tenant_id)s)
                    AS edge_count,
                (SELECT COUNT(*)::integer FROM cell_edge_revisions WHERE tenant_id = %(tenant_id)s)
                    AS revision_count
            """,
            {"tenant_id": tenant_id},
        )
    assert len(rows) == 1
    edge_count = rows[0].get("edge_count")
    revision_count = rows[0].get("revision_count")
    assert isinstance(edge_count, int)
    assert isinstance(revision_count, int)
    return edge_count, revision_count


async def _cell_edge_receipt_counts(
    store: SqliteBrainStore | PostgresBrainStore,
    *,
    tenant_id: str,
) -> tuple[int, int]:
    """Count CellEdge replay receipts for purge dependency parity."""
    if isinstance(store, SqliteBrainStore):
        with store.get_sqlite_connection() as connection:
            commands = connection.execute(
                "SELECT COUNT(*) FROM cell_edge_commands WHERE tenant_id = ?", (tenant_id,)
            ).fetchone()
            ingestions = connection.execute(
                "SELECT COUNT(*) FROM cell_edge_ingestions WHERE tenant_id = ?", (tenant_id,)
            ).fetchone()
        assert commands is not None
        assert ingestions is not None
        return int(commands[0]), int(ingestions[0])
    async with await store.tenant_connection(tenant_id) as connection:
        rows = await fetch_all(
            connection,
            """
            SELECT
                (SELECT COUNT(*)::integer FROM cell_edge_commands WHERE tenant_id = %(tenant_id)s)
                    AS command_count,
                (SELECT COUNT(*)::integer FROM cell_edge_ingestions WHERE tenant_id = %(tenant_id)s)
                    AS ingestion_count
            """,
            {"tenant_id": tenant_id},
        )
    assert len(rows) == 1
    command_count = rows[0].get("command_count")
    ingestion_count = rows[0].get("ingestion_count")
    assert isinstance(command_count, int)
    assert isinstance(ingestion_count, int)
    return command_count, ingestion_count


@pytest.mark.asyncio
async def test_sqlite_purge_removes_cell_edge_evidence_dependency(
    sqlite_store: SqliteBrainStore,
) -> None:
    await _assert_purge_removes_cell_edge_evidence_dependency(
        sqlite_store,
        tenant_id=f"sqlite-wave2-purge-evidence-{uuid4().hex}",
    )


@pytest.mark.asyncio
async def test_postgres_purge_removes_cell_edge_evidence_dependency(
    postgres_store: PostgresBrainStore,
) -> None:
    await _assert_purge_removes_cell_edge_evidence_dependency(
        postgres_store,
        tenant_id=f"postgres-wave2-purge-evidence-{uuid4().hex}",
    )
