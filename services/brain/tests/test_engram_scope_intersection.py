"""Model-level containment proof for mixed Engram dependency scopes."""

from __future__ import annotations

from uuid import UUID

import pytest
from contextunity.core.engrams import EngramDependencyReceipt
from contextunity.core.search_cells import SearchScope

from contextunity.brain.engrams.provenance import (
    provenance_from_dependencies,
    scope_allows_dependencies,
)


def _dependency(*, cell: int, scope_path: str | None) -> EngramDependencyReceipt:
    return EngramDependencyReceipt(
        cell_id=UUID(int=cell),
        content_hash="sha256:" + f"{cell:064x}",
        source_id=UUID(int=cell + 100),
        source_revision_id=UUID(int=cell + 200),
        manifest_hash="sha256:" + f"{cell + 300:064x}",
        scope_path=scope_path,
        visibility="tenant",
        owner_user_id=None,
        source_visibility="tenant",
    )


@pytest.mark.unit
def test_scope_intersection_contains_tenant_wide_dependency_in_child_scope() -> None:
    provenance = provenance_from_dependencies(
        (
            _dependency(cell=1, scope_path=None),
            _dependency(cell=2, scope_path="project.child"),
        )
    )

    assert provenance.scope == SearchScope(mode="exact", path="project.child")
    assert scope_allows_dependencies(SearchScope(mode="exact", path="project.child"), provenance)
