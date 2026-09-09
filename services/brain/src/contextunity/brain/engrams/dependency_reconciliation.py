"""Canonical Engram receipt verification for bounded source-purge reconciliation."""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from dataclasses import dataclass

from contextunity.core.cell_edges import CellEdgeRevisionRef
from contextunity.core.engrams import (
    EngramEvidenceRef,
    EngramEvidenceUuidRef,
    EngramProvenanceReceipt,
)
from contextunity.core.types import is_json_dict, is_object_list
from pydantic import ValidationError

from contextunity.brain.engrams.dependency_index import (
    EngramDependencyKind,
    EngramDependencyRow,
)
from contextunity.brain.engrams.provenance import provenance_from_dependencies

type EdgeReceiptKey = tuple[str, str, str]
type EdgeEndpoints = tuple[str, str]


@dataclass(frozen=True)
class CanonicalEngramDependencies:
    """Parsed immutable receipts required to verify one normalized index projection."""

    provenance: EngramProvenanceReceipt
    links: frozenset[str]
    cell_evidence_ids: frozenset[str]
    edge_references: tuple[CellEdgeRevisionRef, ...]


def parse_canonical_dependencies(
    *, provenance_value: object, links: Sequence[str], evidence_values: Sequence[object]
) -> CanonicalEngramDependencies:
    """Fail closed unless stored links, evidence, and provenance form one canonical receipt."""
    try:
        provenance = _provenance(provenance_value)
        evidence = tuple(_evidence(value) for value in evidence_values)
        link_ids = frozenset(links)
        if len(link_ids) != len(links):
            raise ValueError("duplicate links")
        if len({_evidence_key(reference) for reference in evidence}) != len(evidence):
            raise ValueError("duplicate evidence")
        dependency_ids = frozenset(str(receipt.cell_id) for receipt in provenance.dependencies)
        if not link_ids.issubset(dependency_ids):
            raise ValueError("link is absent from provenance")
        if any(
            reference.kind == "brain_cell" and str(reference.id) not in dependency_ids
            for reference in evidence
            if isinstance(reference, EngramEvidenceUuidRef)
        ):
            raise ValueError("BrainCell evidence is absent from provenance")
        if provenance_from_dependencies(provenance.dependencies, evidence) != provenance:
            raise ValueError("provenance digest mismatch")
    except (TypeError, ValidationError, ValueError) as exc:
        raise ValueError("stored Engram canonical dependency receipt is invalid") from exc
    return CanonicalEngramDependencies(
        provenance=provenance,
        links=link_ids,
        cell_evidence_ids=frozenset(
            str(reference.id)
            for reference in evidence
            if isinstance(reference, EngramEvidenceUuidRef) and reference.kind == "brain_cell"
        ),
        edge_references=tuple(
            reference for reference in evidence if isinstance(reference, CellEdgeRevisionRef)
        ),
    )


def canonical_index_rows(
    canonical: CanonicalEngramDependencies,
    *,
    edge_endpoints: Mapping[EdgeReceiptKey, EdgeEndpoints],
) -> frozenset[EngramDependencyRow]:
    """Materialize the exact normalized rows committed by stored canonical receipts."""
    rows = {
        EngramDependencyRow(
            kind=EngramDependencyKind.BRAIN_CELL,
            dependency_id=str(receipt.cell_id),
            source_id=str(receipt.source_id),
            source_revision_id=str(receipt.source_revision_id),
            source_content_hash=receipt.content_hash,
            source_manifest_hash=receipt.manifest_hash,
        )
        for receipt in canonical.provenance.dependencies
    }
    for reference in canonical.edge_references:
        key = (str(reference.edge_id), str(reference.revision_id), reference.content_hash)
        endpoints = edge_endpoints.get(key)
        if endpoints is None:
            raise ValueError("stored CellEdge owner receipt is unavailable")
        rows.add(
            EngramDependencyRow(
                kind=EngramDependencyKind.CELL_EDGE_REVISION,
                dependency_id=key[0],
                edge_revision_id=key[1],
                content_hash=key[2],
                source_cell_id=endpoints[0],
                target_cell_id=endpoints[1],
            )
        )
    return frozenset(rows)


def validate_canonical_dependency_closure(
    canonical: CanonicalEngramDependencies,
    *,
    edge_endpoints: Mapping[EdgeReceiptKey, EdgeEndpoints],
) -> None:
    """Require provenance to contain exactly the persisted link/evidence dependency closure."""
    permitted = set(canonical.links)
    permitted.update(canonical.cell_evidence_ids)
    for reference in canonical.edge_references:
        endpoints = edge_endpoints.get(edge_receipt_key(reference))
        if endpoints is None:
            raise ValueError("stored CellEdge owner receipt is unavailable")
        permitted.update(endpoints)
    provenance_ids = {str(receipt.cell_id) for receipt in canonical.provenance.dependencies}
    if provenance_ids != permitted:
        raise ValueError("provenance has unexplained dependencies")


def index_rows_match(
    *,
    project_id: object,
    expected: frozenset[EngramDependencyRow],
    rows: Sequence[Mapping[str, object]],
) -> bool:
    """Require a one-to-one, project-bound typed projection without malformed duplicates."""
    if not isinstance(project_id, str) or not project_id or len(rows) != len(expected):
        return False
    actual: list[EngramDependencyRow] = []
    try:
        for row in rows:
            if row.get("project_id") != project_id:
                return False
            kind = EngramDependencyKind(_text(row, "dependency_kind"))
            actual.append(
                EngramDependencyRow(
                    kind=kind,
                    dependency_id=_text(row, "dependency_id"),
                    source_id=_optional_text(row, "source_id"),
                    source_revision_id=_optional_text(row, "source_revision_id"),
                    source_content_hash=_optional_text(row, "source_content_hash"),
                    source_manifest_hash=_optional_text(row, "source_manifest_hash"),
                    edge_revision_id=_optional_text(row, "edge_revision_id"),
                    content_hash=_optional_text(row, "content_hash"),
                    source_cell_id=_optional_text(row, "source_cell_id"),
                    target_cell_id=_optional_text(row, "target_cell_id"),
                )
            )
    except ValueError:
        return False
    return len(set(actual)) == len(actual) and frozenset(actual) == expected


def edge_receipt_key(reference: CellEdgeRevisionRef) -> EdgeReceiptKey:
    """Return the immutable identity used to load one persisted edge revision."""
    return str(reference.edge_id), str(reference.revision_id), reference.content_hash


def _provenance(value: object) -> EngramProvenanceReceipt:
    if not (is_object_list(value) and len(value) == 1 and is_json_dict(value[0])):
        raise ValueError("provenance shape")
    return EngramProvenanceReceipt.model_validate(value[0])


def _evidence(value: object) -> EngramEvidenceRef:
    if not is_json_dict(value):
        raise ValueError("evidence shape")
    kind = value.get("kind")
    if kind == "brain_cell":
        return EngramEvidenceUuidRef.model_validate(value)
    if kind == "cell_edge_revision":
        return CellEdgeRevisionRef.model_validate(value)
    raise ValueError("unsupported evidence")


def _evidence_key(reference: EngramEvidenceRef) -> tuple[str, ...]:
    if isinstance(reference, CellEdgeRevisionRef):
        return "cell_edge_revision", *edge_receipt_key(reference)
    if isinstance(reference, EngramEvidenceUuidRef):
        return reference.kind, str(reference.id)
    raise ValueError("unsupported evidence")


def _text(row: Mapping[str, object], field: str) -> str:
    value = row.get(field)
    if isinstance(value, str) and value:
        return value
    raise ValueError(field)


def _optional_text(row: Mapping[str, object], field: str) -> str | None:
    value = row.get(field)
    if value is None:
        return None
    if isinstance(value, str) and value:
        return value
    raise ValueError(field)


__all__ = (
    "CanonicalEngramDependencies",
    "EdgeEndpoints",
    "EdgeReceiptKey",
    "canonical_index_rows",
    "edge_receipt_key",
    "index_rows_match",
    "parse_canonical_dependencies",
    "validate_canonical_dependency_closure",
)
