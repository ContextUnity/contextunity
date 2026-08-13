"""Private document-graph publication authority tests."""

from __future__ import annotations

import json
from datetime import UTC, datetime
from hashlib import sha256
from pathlib import Path
from typing import TYPE_CHECKING, Literal, cast
from uuid import uuid4

import pytest

from contextunity.brain.core.config import GraphEnrichmentConfig
from contextunity.brain.graph_enrichment import (
    DerivedDocumentGraphBatch,
    DerivedDocumentGraphNode,
    DocumentGraphAuthorityRejected,
    GraphEnrichmentBatchRejected,
    GraphEnrichmentLease,
    GraphEnrichmentLeaseLost,
    GraphUnavailable,
    ImmutableSourceRevisionSnapshot,
    SnapshotMember,
)
from contextunity.brain.graph_enrichment._models import document_graph_batch_canonical_bytes
from contextunity.brain.graph_enrichment.extractor import extract_document_graph
from contextunity.brain.graph_enrichment.publication import (
    DocumentGraphCellEdgeAuthorityResolver,
    DocumentGraphPublicationPort,
)
from contextunity.brain.storage.sqlite.connection import (
    _ClosingSqliteConnection,  # pyright: ignore[reportPrivateUsage]
)
from contextunity.brain.storage.sqlite.source_lifecycle import (
    insert_derived_document_graph_cells_in_transaction,
)
from contextunity.brain.storage.sqlite.store import SqliteBrainStore

if TYPE_CHECKING:
    from contextunity.brain._cell_edge_use_case import CellEdgeUseCase


def _snapshot(
    *, visibility: Literal["user", "tenant"], owner: str | None
) -> ImmutableSourceRevisionSnapshot:
    content = "locked source"
    return ImmutableSourceRevisionSnapshot(
        tenant_id="tenant-a",
        source_id=uuid4(),
        source_revision_id=uuid4(),
        source_owner_user_id=owner,
        source_visibility=visibility,
        scope_path="documents.private",
        manifest_digest="sha256:" + "0" * 64,
        members=(
            SnapshotMember(
                ordinal=0,
                record_key="document:1",
                content=content,
                content_hash=sha256(content.encode()).hexdigest(),
                manifest_cell_id=uuid4(),
                scope_path="documents.private",
                source_visibility=visibility,
            ),
        ),
    )


def test_resolver_preserves_private_owner() -> None:
    authority = DocumentGraphCellEdgeAuthorityResolver.resolve(
        snapshot=_snapshot(visibility="user", owner="user-a")
    )

    assert authority.tenant_id == "tenant-a"
    assert authority.principal_id == (
        f"document-graph-source-owner:{authority.source_id}:{authority.source_revision_id}"
    )
    assert authority.user_id == "user-a"
    assert authority.project_id is None


def test_resolver_maps_tenant_source_to_tenant_authority() -> None:
    authority = DocumentGraphCellEdgeAuthorityResolver.resolve(
        snapshot=_snapshot(visibility="tenant", owner="user-a")
    )

    assert authority.principal_id == (
        f"document-graph-source-owner:{authority.source_id}:{authority.source_revision_id}"
    )
    assert authority.user_id == "user-a"
    assert authority.cell_visibility == "tenant"


@pytest.mark.parametrize("owner", [None, "*", "system", "project"])
def test_resolver_rejects_absent_or_synthetic_owner(owner: str | None) -> None:
    with pytest.raises(DocumentGraphAuthorityRejected):
        DocumentGraphCellEdgeAuthorityResolver.resolve(
            snapshot=_snapshot(visibility="tenant", owner=owner)
        )


class _NoWriteStorage:
    def __init__(self) -> None:
        self.calls = 0

    async def publish_fenced_in_transaction(self, **_kwargs: object) -> None:
        self.calls += 1


@pytest.mark.asyncio
async def test_disabled_publication_returns_unavailable_without_storage_transaction() -> None:
    snapshot = _snapshot(visibility="user", owner="user-a")
    node = DerivedDocumentGraphNode(
        source_local_node_key="r:" + sha256(b"document:1").hexdigest(),
        cell_id=uuid4(),
        cell_kind="document",
        content="locked source",
        content_hash=sha256(b"locked source").hexdigest(),
        scope_path=snapshot.scope_path,
        visibility="private",
        tenant_id=snapshot.tenant_id,
        source_id=snapshot.source_id,
        source_revision_id=snapshot.source_revision_id,
        record_key="document:1",
        manifest_cell_id=snapshot.members[0].manifest_cell_id,
    )
    batch_bytes = document_graph_batch_canonical_bytes(
        tenant_id=snapshot.tenant_id,
        source_id=snapshot.source_id,
        source_revision_id=snapshot.source_revision_id,
        snapshot_digest=snapshot.snapshot_digest(),
        nodes=(node,),
        edges=(),
    )
    batch = DerivedDocumentGraphBatch(
        tenant_id=snapshot.tenant_id,
        source_id=snapshot.source_id,
        source_revision_id=snapshot.source_revision_id,
        snapshot_digest=snapshot.snapshot_digest(),
        nodes=(node,),
        edges=(),
        batch_bytes=len(batch_bytes),
    )
    storage = _NoWriteStorage()
    publication = DocumentGraphPublicationPort(
        storage=storage,
        cell_edges=None,
        config=GraphEnrichmentConfig(enabled=False),
    )
    lease = GraphEnrichmentLease(
        job_id=uuid4(),
        tenant_id=snapshot.tenant_id,
        source_id=snapshot.source_id,
        source_revision_id=snapshot.source_revision_id,
        state="publishing",
        lease_epoch=1,
        claimant_id="brain-test",
        expires_at=datetime(2026, 8, 13, tzinfo=UTC),
    )

    result = await publication.publish_fenced_in_transaction(
        snapshot=snapshot,
        batch=batch,
        lease=lease,
    )

    assert result == GraphUnavailable()
    assert storage.calls == 0


@pytest.mark.asyncio
async def test_publication_rejects_noncanonical_batch_without_storage_mutation() -> None:
    snapshot = _snapshot(visibility="user", owner="user-a")
    config = GraphEnrichmentConfig(enabled=True)
    batch = extract_document_graph(snapshot=snapshot, config=config)
    storage = _NoWriteStorage()
    publication = DocumentGraphPublicationPort(
        storage=storage,
        cell_edges=None,
        config=config,
    )
    lease = GraphEnrichmentLease(
        job_id=uuid4(),
        tenant_id=snapshot.tenant_id,
        source_id=snapshot.source_id,
        source_revision_id=snapshot.source_revision_id,
        state="publishing",
        lease_epoch=1,
        claimant_id="brain-test",
        expires_at=datetime(2026, 8, 13, tzinfo=UTC),
    )

    with pytest.raises(GraphEnrichmentBatchRejected):
        await publication.publish_fenced_in_transaction(
            snapshot=snapshot,
            batch=batch.model_copy(update={"snapshot_digest": "f" * 64}),
            lease=lease,
        )

    assert storage.calls == 0


@pytest.mark.asyncio
async def test_sqlite_publication_rejects_mismatched_lease_before_connection(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    snapshot = _snapshot(visibility="user", owner="user-a")
    config = GraphEnrichmentConfig(enabled=True)
    batch = extract_document_graph(snapshot=snapshot, config=config)
    store = SqliteBrainStore(db_path=str(tmp_path / "brain.sqlite3"))
    monkeypatch.setattr(
        store,
        "_get_connection",
        lambda: (_ for _ in ()).throw(AssertionError("must not open connection")),
    )
    lease = GraphEnrichmentLease(
        job_id=uuid4(),
        tenant_id=snapshot.tenant_id,
        source_id=uuid4(),
        source_revision_id=snapshot.source_revision_id,
        state="publishing",
        lease_epoch=1,
        claimant_id="brain-test",
        expires_at=datetime(2026, 8, 13, tzinfo=UTC),
    )

    with pytest.raises(GraphEnrichmentLeaseLost):
        await store.publish_fenced_in_transaction(
            snapshot=snapshot,
            batch=batch,
            lease=lease,
            cell_edges=cast("CellEdgeUseCase", object()),
            config=config,
        )


@pytest.mark.asyncio
async def test_sqlite_tenant_connection_preserves_primary_failure_when_close_fails(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    store = SqliteBrainStore(db_path=":memory:")

    class BrokenCloseConnection:
        def close(self) -> None:
            raise RuntimeError("close failed")

    monkeypatch.setattr(store, "_get_connection", lambda: BrokenCloseConnection())

    with pytest.raises(ValueError, match="primary failure") as error:
        async with await store.tenant_connection("tenant-a"):
            raise ValueError("primary failure")

    assert isinstance(error.value.__cause__, RuntimeError)


def test_closing_sqlite_connection_preserves_body_failure_when_close_fails() -> None:
    class BrokenCloseConnection(_ClosingSqliteConnection):
        def close(self) -> None:
            raise RuntimeError("close failed")

    connection = BrokenCloseConnection(":memory:")
    with pytest.raises(ValueError, match="primary failure") as error:
        with connection:
            raise ValueError("primary failure")

    assert isinstance(error.value.__cause__, RuntimeError)


def test_derived_cell_preserves_presentation_fields_in_canonical_storage(tmp_path: Path) -> None:
    import sqlite3

    snapshot = _snapshot(visibility="user", owner="user-a")
    member = snapshot.members[0].model_copy(
        update={
            "title": "Source title",
            "reference_label": "Source label",
            "reference_locator": "https://example.test/source",
            "reference_anchor": "section-1",
        }
    )
    snapshot = snapshot.model_copy(update={"members": (member,)})
    node = DerivedDocumentGraphNode(
        source_local_node_key="r:" + sha256(b"document:1").hexdigest(),
        cell_id=uuid4(),
        cell_kind="document",
        content=member.content,
        content_hash=member.content_hash,
        title=member.title,
        reference_label=member.reference_label,
        reference_locator=member.reference_locator,
        reference_anchor=member.reference_anchor,
        scope_path=snapshot.scope_path,
        visibility="private",
        tenant_id=snapshot.tenant_id,
        source_id=snapshot.source_id,
        source_revision_id=snapshot.source_revision_id,
        record_key=member.record_key,
        manifest_cell_id=member.manifest_cell_id,
    )
    connection = sqlite3.connect(tmp_path / "graph.sqlite3")
    connection.execute(
        "CREATE TABLE cells (id TEXT, tenant_id TEXT, user_id TEXT, cell_kind TEXT, source_type TEXT, "
        "source_id TEXT, source_revision_id TEXT, source_record_key TEXT, source_ref TEXT, title TEXT, "
        "content TEXT, struct_data TEXT, scope_path TEXT, content_hash TEXT, confidence REAL, visibility TEXT, updated_at TEXT)"
    )

    insert_derived_document_graph_cells_in_transaction(
        transaction=connection,
        snapshot=snapshot,
        nodes=(node,),
    )

    title, struct_data = connection.execute("SELECT title, struct_data FROM cells").fetchone()
    connection.close()
    assert title == member.title
    assert json.loads(struct_data) == {
        "manifest_cell_id": str(member.manifest_cell_id),
        "reference_anchor": member.reference_anchor,
        "reference_label": member.reference_label,
        "reference_locator": member.reference_locator,
        "source_id": str(snapshot.source_id),
        "source_local_node_key": node.source_local_node_key,
        "source_record_key": member.record_key,
        "source_revision_id": str(snapshot.source_revision_id),
        "title": member.title,
    }
