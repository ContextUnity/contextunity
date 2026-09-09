"""Canonical provenance derivation proof for curated Engrams."""

from __future__ import annotations

from uuid import UUID

import pytest
from contextunity.core.cell_source import CellSourceVisibility
from contextunity.core.engrams import EngramDependencyReceipt

from contextunity.brain.engrams.provenance import provenance_from_dependencies


def _dependency(
    *,
    cell: int,
    scope_path: str | None,
    source_visibility: CellSourceVisibility = "tenant",
) -> EngramDependencyReceipt:
    return EngramDependencyReceipt(
        cell_id=UUID(int=cell),
        content_hash="sha256:" + f"{cell:064x}",
        source_id=UUID(int=cell + 100),
        source_revision_id=UUID(int=cell + 200),
        manifest_hash="sha256:" + f"{cell + 300:064x}",
        scope_path=scope_path,
        visibility="tenant",
        owner_user_id=None,
        source_visibility=source_visibility,
    )


@pytest.mark.unit
@pytest.mark.parametrize(
    "paths",
    (
        ("project", "project.child"),
        ("project.child", "project"),
        (None, "project.child"),
        ("project.child", None),
    ),
)
def test_provenance_derives_the_narrowest_compatible_scope_path(
    paths: tuple[str | None, str | None],
) -> None:
    provenance = provenance_from_dependencies(
        tuple(_dependency(cell=index + 1, scope_path=path) for index, path in enumerate(paths))
    )

    assert provenance.scope.mode == "exact"
    assert provenance.scope.path == "project.child"


@pytest.mark.unit
def test_provenance_rejects_disjoint_scope_paths() -> None:
    with pytest.raises(ValueError, match="compatible scope path"):
        provenance_from_dependencies(
            (
                _dependency(cell=1, scope_path="project.left"),
                _dependency(cell=2, scope_path="project.right"),
            )
        )


@pytest.mark.unit
def test_provenance_source_visibility_mutation_changes_canonical_source_hash() -> None:
    tenant = provenance_from_dependencies((_dependency(cell=1, scope_path="project"),))
    user = provenance_from_dependencies(
        (_dependency(cell=1, scope_path="project", source_visibility="user"),)
    )

    assert tenant.source_visibility == "tenant"
    assert user.source_visibility == "user"
    assert user.visibility == "private"
    assert user.source_hash != tenant.source_hash
