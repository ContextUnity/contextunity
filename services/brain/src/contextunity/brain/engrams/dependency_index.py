"""Typed immutable reverse-index rows for BrainEngram provenance."""

from __future__ import annotations

from dataclasses import dataclass
from enum import Enum
from uuid import UUID

from contextunity.core.engrams import EngramProvenanceReceipt


class EngramDependencyKind(str, Enum):
    """Closed identities that can reach an Engram revision."""

    BRAIN_CELL = "brain_cell"
    CELL_EDGE_REVISION = "cell_edge_revision"


@dataclass(frozen=True)
class EngramDependencyLookup:
    """Internal bounded selector for one exact dependency identity."""

    project_id: str
    kind: EngramDependencyKind
    dependency_id: UUID
    source_id: UUID | None = None
    source_revision_id: UUID | None = None
    source_content_hash: str | None = None
    source_manifest_hash: str | None = None
    edge_revision_id: UUID | None = None
    content_hash: str | None = None
    source_cell_id: UUID | None = None
    target_cell_id: UUID | None = None

    def __post_init__(self) -> None:
        cell_fields = (
            self.source_id,
            self.source_revision_id,
            self.source_content_hash,
            self.source_manifest_hash,
        )
        edge_fields = (
            self.edge_revision_id,
            self.content_hash,
            self.source_cell_id,
            self.target_cell_id,
        )
        if not self.project_id:
            raise ValueError("Engram dependency lookup project id is required")
        if self.kind is EngramDependencyKind.BRAIN_CELL:
            if any(value is None for value in cell_fields) or any(
                value is not None for value in edge_fields
            ):
                raise ValueError("exact BrainCell lookup requires only immutable source fields")
        elif any(value is not None for value in cell_fields) or any(
            value is None for value in edge_fields
        ):
            raise ValueError("exact CellEdge lookup requires only immutable edge fields")


@dataclass(frozen=True)
class EngramDependencyTarget:
    """One immutable Engram revision reached by an internal dependency lookup."""

    engram_id: UUID
    revision: int


@dataclass(frozen=True)
class EngramDependencyRow:
    """One normalized immutable dependency row ready for backend persistence."""

    kind: EngramDependencyKind
    dependency_id: str
    source_id: str | None = None
    source_revision_id: str | None = None
    source_content_hash: str | None = None
    source_manifest_hash: str | None = None
    edge_revision_id: str | None = None
    content_hash: str | None = None
    source_cell_id: str | None = None
    target_cell_id: str | None = None

    def __post_init__(self) -> None:
        cell_fields = (
            self.source_id,
            self.source_revision_id,
            self.source_content_hash,
            self.source_manifest_hash,
        )
        edge_fields = (
            self.edge_revision_id,
            self.content_hash,
            self.source_cell_id,
            self.target_cell_id,
        )
        if not self.dependency_id:
            raise ValueError("Engram dependency id is required")
        if self.kind is EngramDependencyKind.BRAIN_CELL:
            if any(value is None for value in cell_fields) or any(
                value is not None for value in edge_fields
            ):
                raise ValueError("BrainCell dependency row has impossible immutable fields")
        elif any(value is not None for value in cell_fields) or any(
            value is None for value in edge_fields
        ):
            raise ValueError("CellEdge dependency row has impossible immutable fields")


@dataclass(frozen=True)
class EngramEdgeDependencyReceipt:
    """Owner-resolved immutable CellEdge revision used only by reverse-index writes."""

    edge_id: UUID
    revision_id: UUID
    content_hash: str
    source_cell_id: UUID
    target_cell_id: UUID


@dataclass(frozen=True)
class EngramResolvedDependencies:
    """Current receipts resolved by storage before an atomic Engram write."""

    provenance: EngramProvenanceReceipt
    edge_dependencies: tuple[EngramEdgeDependencyReceipt, ...]

    def __post_init__(self) -> None:
        edge_ids = tuple(receipt.edge_id for receipt in self.edge_dependencies)
        if len(set(edge_ids)) != len(edge_ids):
            raise ValueError("Engram dependencies contain conflicting CellEdge heads")


def dependency_rows(resolved: EngramResolvedDependencies) -> tuple[EngramDependencyRow, ...]:
    """Project owner-resolved receipt rows without caller JSON re-parsing."""
    cells = tuple(
        EngramDependencyRow(
            kind=EngramDependencyKind.BRAIN_CELL,
            dependency_id=str(receipt.cell_id),
            source_id=str(receipt.source_id),
            source_revision_id=str(receipt.source_revision_id),
            source_content_hash=receipt.content_hash,
            source_manifest_hash=receipt.manifest_hash,
        )
        for receipt in resolved.provenance.dependencies
    )
    edges = tuple(
        EngramDependencyRow(
            kind=EngramDependencyKind.CELL_EDGE_REVISION,
            dependency_id=str(receipt.edge_id),
            edge_revision_id=str(receipt.revision_id),
            content_hash=receipt.content_hash,
            source_cell_id=str(receipt.source_cell_id),
            target_cell_id=str(receipt.target_cell_id),
        )
        for receipt in resolved.edge_dependencies
    )
    return cells + tuple(
        sorted(edges, key=lambda row: (row.dependency_id, row.edge_revision_id or ""))
    )


__all__ = (
    "EngramDependencyKind",
    "EngramDependencyLookup",
    "EngramDependencyRow",
    "EngramDependencyTarget",
    "EngramEdgeDependencyReceipt",
    "EngramResolvedDependencies",
    "dependency_rows",
)
