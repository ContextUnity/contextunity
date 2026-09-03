"""Document-graph authority resolver tests."""

from __future__ import annotations

import pytest
from services.brain.tests.document_graph_publication_support import snapshot

from contextunity.brain.graph_enrichment import DocumentGraphAuthorityRejected
from contextunity.brain.graph_enrichment.publication import DocumentGraphCellEdgeAuthorityResolver


def test_resolver_preserves_private_owner() -> None:
    authority = DocumentGraphCellEdgeAuthorityResolver.resolve(
        snapshot=snapshot(visibility="user", owner="user-a")
    )

    assert authority.tenant_id == "tenant-a"
    assert authority.principal_id == (
        f"document-graph-source-owner:{authority.source_id}:{authority.source_revision_id}"
    )
    assert authority.user_id == "user-a"
    assert authority.project_id is None


def test_resolver_maps_tenant_source_to_tenant_authority() -> None:
    authority = DocumentGraphCellEdgeAuthorityResolver.resolve(
        snapshot=snapshot(visibility="tenant", owner="user-a")
    )

    assert authority.principal_id == (
        f"document-graph-source-owner:{authority.source_id}:{authority.source_revision_id}"
    )
    assert authority.user_id == "user-a"
    assert authority.cell_visibility == "tenant"


@pytest.mark.parametrize("owner", [None, "*", "system", "project", "project:worker"])
def test_resolver_rejects_absent_or_synthetic_owner(owner: str | None) -> None:
    with pytest.raises(DocumentGraphAuthorityRejected):
        DocumentGraphCellEdgeAuthorityResolver.resolve(
            snapshot=snapshot(visibility="tenant", owner=owner)
        )


def test_resolver_rejects_project_prefixed_tenant() -> None:
    source_snapshot = snapshot(visibility="tenant", owner="user-a").model_copy(
        update={"tenant_id": "project:worker"}
    )

    with pytest.raises(DocumentGraphAuthorityRejected):
        DocumentGraphCellEdgeAuthorityResolver.resolve(snapshot=source_snapshot)
