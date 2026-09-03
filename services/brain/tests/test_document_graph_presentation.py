"""Private document-graph publication authority tests."""

from __future__ import annotations

import json
from hashlib import sha256
from pathlib import Path
from uuid import uuid4

from services.brain.tests.document_graph_publication_support import snapshot

from contextunity.brain.graph_enrichment import (
    DerivedDocumentGraphNode,
)
from contextunity.brain.storage.sqlite.source_lifecycle import (
    insert_derived_document_graph_cells_in_transaction,
)


def test_derived_cell_preserves_presentation_fields_in_canonical_storage(tmp_path: Path) -> None:
    import sqlite3

    source_snapshot = snapshot(visibility="user", owner="user-a")
    member = source_snapshot.members[0].model_copy(
        update={
            "title": "Source title",
            "reference_label": "Source label",
            "reference_locator": "https://example.test/source",
            "reference_anchor": "section-1",
        }
    )
    source_snapshot = source_snapshot.model_copy(update={"members": (member,)})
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
        scope_path=source_snapshot.scope_path,
        visibility="private",
        tenant_id=source_snapshot.tenant_id,
        source_id=source_snapshot.source_id,
        source_revision_id=source_snapshot.source_revision_id,
        record_key=member.record_key,
        manifest_cell_id=member.manifest_cell_id,
    )
    connection = sqlite3.connect(tmp_path / "graph.sqlite3")
    connection.execute(
        "CREATE TABLE cells (id TEXT, tenant_id TEXT, user_id TEXT, cell_kind TEXT, source_type TEXT, "
        "source_id TEXT, source_revision_id TEXT, source_record_key TEXT, source_ref TEXT, title TEXT, "
        "content TEXT, struct_data TEXT, scope_path TEXT, content_hash TEXT, confidence REAL, visibility TEXT, updated_at TEXT)"
    )

    receipt = insert_derived_document_graph_cells_in_transaction(
        transaction=connection,
        snapshot=source_snapshot,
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
        "source_id": str(source_snapshot.source_id),
        "source_local_node_key": node.source_local_node_key,
        "source_record_key": member.record_key,
        "source_revision_id": str(source_snapshot.source_revision_id),
        "title": member.title,
    }
    assert receipt.cells[0].cell_id == node.cell_id
    assert receipt.cells[0].record_key == node.record_key
    assert receipt.cells[0].content_hash == node.content_hash
