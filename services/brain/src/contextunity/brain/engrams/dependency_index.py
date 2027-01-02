"""Typed immutable reverse-index rows for BrainEngram provenance."""

from __future__ import annotations

from dataclasses import dataclass
from enum import Enum
from typing import Literal, Self
from uuid import UUID

from contextunity.core.cell_edges import CellRelation
from contextunity.core.engrams import EngramDependencyReceipt, EngramProvenanceReceipt
from contextunity.core.sdk.types import StrictPayloadModel
from contextunity.core.search_cells import CellVisibility, SearchScope
from contextunity.core.tokens import ProjectBound
from pydantic import ConfigDict, Field, field_validator, model_validator

_PIN_ASSOCIATION_ORDER: dict[str, int] = {
    "source_cell_id": 0,
    "target_cell_id": 1,
    "supporting": 2,
}
_VISIBILITY_RANK: dict[CellVisibility, int] = {"private": 0, "tenant": 1, "public": 2}


class CellEdgeSourcePin(StrictPayloadModel):
    """One immutable source-lifecycle pin for a CellEdge endpoint or support Cell."""

    model_config = ConfigDict(extra="forbid", frozen=True, hide_input_in_errors=True)

    tenant_id: str = Field(min_length=1, max_length=128)
    owner_user_id: str | None = Field(default=None, min_length=1, max_length=256)
    project_id: str = Field(min_length=1)
    cell_id: UUID
    source_id: UUID
    source_revision_id: UUID
    manifest_hash: str = Field(pattern=r"^sha256:[0-9a-f]{64}$")
    cell_content_hash: str = Field(pattern=r"^sha256:[0-9a-f]{64}$")
    search_scope: SearchScope
    visibility: CellVisibility
    association: Literal["source_cell_id", "target_cell_id", "supporting"]

    @field_validator("project_id")
    @classmethod
    def validate_project_id(cls, value: str) -> str:
        """Require the same normalized project identity as signed Brain subjects."""
        return ProjectBound(value).project_id


class EngramCellEdgeSubjectReceipt(StrictPayloadModel):
    """Immutable subject and source evidence needed to materialize one CellEdge row."""

    model_config = ConfigDict(extra="forbid", frozen=True, hide_input_in_errors=True)

    tenant_id: str = Field(min_length=1, max_length=128)
    owner_user_id: str | None = Field(default=None, min_length=1, max_length=256)
    project: ProjectBound
    search_scope: SearchScope
    visibility: CellVisibility
    edge_id: UUID
    edge_revision_id: UUID
    edge_content_hash: str = Field(pattern=r"^[0-9a-f]{64}$")
    pins: tuple[CellEdgeSourcePin, ...] = Field(min_length=2)
    relation: CellRelation = CellRelation.SUPPORTS

    @model_validator(mode="after")
    def validate_pins(self) -> Self:
        """Require canonical endpoint/support evidence without widening source policy."""
        if self.pins != tuple(sorted(self.pins, key=_pin_order)):
            raise ValueError("CellEdge source pins must use canonical association and Cell order")
        if sum(pin.association == "source_cell_id" for pin in self.pins) != 1:
            raise ValueError("CellEdge receipt requires one source endpoint pin")
        if sum(pin.association == "target_cell_id" for pin in self.pins) != 1:
            raise ValueError("CellEdge receipt requires one target endpoint pin")
        cell_ids = tuple(pin.cell_id for pin in self.pins)
        if len(set(cell_ids)) != len(cell_ids):
            raise ValueError("CellEdge receipt Cell pins must not cross associations")
        if any(pin.tenant_id != self.tenant_id for pin in self.pins):
            raise ValueError("CellEdge source pins must match the verified receipt subject")
        if any(pin.owner_user_id != self.owner_user_id for pin in self.pins):
            raise ValueError("CellEdge source pins must match the verified receipt subject")
        if any(pin.project_id != self.project.project_id for pin in self.pins):
            raise ValueError("CellEdge source pins must match the verified receipt subject")
        if any(not _scope_contains(pin.search_scope, self.search_scope) for pin in self.pins):
            raise ValueError("CellEdge receipt scope must not widen a source pin")
        if any(
            _VISIBILITY_RANK[self.visibility] > _VISIBILITY_RANK[pin.visibility]
            for pin in self.pins
        ):
            raise ValueError("CellEdge receipt visibility must not widen a source pin")
        return self

    @property
    def source_cell_id(self) -> UUID:
        """Return the exact source endpoint named by the canonical pin sequence."""
        return self.pins[0].cell_id

    @property
    def target_cell_id(self) -> UUID:
        """Return the exact target endpoint named by the canonical pin sequence."""
        return self.pins[1].cell_id

    @property
    def supporting_cell_ids(self) -> tuple[UUID, ...]:
        """Return supporting Cells in their canonical immutable order."""
        return tuple(pin.cell_id for pin in self.pins[2:])


def _pin_order(pin: CellEdgeSourcePin) -> tuple[int, str]:
    return _PIN_ASSOCIATION_ORDER[pin.association], str(pin.cell_id)


def _scope_contains(source: SearchScope, effective: SearchScope) -> bool:
    """Return whether the effective scope is no wider than one source pin."""
    if source.mode == "tenant":
        return True
    if effective.mode == "tenant" or source.path is None or effective.path is None:
        return False
    if not (effective.path == source.path or effective.path.startswith(f"{source.path}.")):
        return False
    if source.mode == "exact":
        return effective.mode == "exact"
    if source.max_depth is None:
        return False
    effective_base_depth = len(effective.path.split(".")) - len(source.path.split("."))
    if effective.mode == "exact":
        return effective_base_depth <= source.max_depth
    if effective.max_depth is None:
        return False
    return effective_base_depth + effective.max_depth <= source.max_depth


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
    relation: CellRelation
    supporting_cell_ids: tuple[UUID, ...] = ()

    @property
    def cell_ids(self) -> tuple[UUID, ...]:
        """Return every endpoint and supporting Cell whose currentness this edge needs."""
        return self.source_cell_id, self.target_cell_id, *self.supporting_cell_ids


@dataclass(frozen=True)
class EngramResolvedDependencies:
    """Current receipts resolved by storage before an atomic Engram write."""

    provenance: EngramProvenanceReceipt
    edge_dependencies: tuple[EngramEdgeDependencyReceipt, ...]
    current_dependencies: tuple[EngramDependencyReceipt, ...]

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
    "CellEdgeSourcePin",
    "EngramDependencyKind",
    "EngramCellEdgeSubjectReceipt",
    "EngramDependencyLookup",
    "EngramDependencyRow",
    "EngramDependencyTarget",
    "EngramEdgeDependencyReceipt",
    "EngramResolvedDependencies",
    "dependency_rows",
)
