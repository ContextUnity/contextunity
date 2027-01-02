"""Receipt construction for current Cell dependencies behind Engram evidence."""

from __future__ import annotations

import sqlite3
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from typing import TYPE_CHECKING, Literal
from uuid import UUID

from contextunity.core.authz.context import VerifiedAuthContext
from contextunity.core.cell_edges import CellEdgeRevisionRef, CellRelation
from contextunity.core.engram_view import EngramViewEvidenceCellEdge
from contextunity.core.engrams import (
    ENGRAM_MAX_EVIDENCE_REFS,
    EngramDependencyReceipt,
    EngramEvidenceOwnerReceipt,
    EngramEvidenceRef,
    EngramProvenanceReceipt,
    EngramRecord,
    requires_engram_owner_receipt,
)
from contextunity.core.exceptions import SecurityError
from contextunity.core.parsing import json_loads
from contextunity.core.search_cells import CellVisibility, SearchScope
from contextunity.core.tokens import ProjectBound
from contextunity.core.types import is_object_dict, is_object_sequence

from contextunity.brain.core.exceptions import BrainValidationError
from contextunity.brain.engrams.dependency_index import (
    CellEdgeSourcePin,
    EngramCellEdgeSubjectReceipt,
    EngramEdgeDependencyReceipt,
    EngramResolvedDependencies,
)
from contextunity.brain.engrams.edge_evidence_support import row_text
from contextunity.brain.engrams.provenance import provenance_from_dependencies

if TYPE_CHECKING:
    from contextunity.brain.storage.postgres.store.helpers import PgConnection

ENGRAM_MAX_EDGE_RECEIPTS = ENGRAM_MAX_EVIDENCE_REFS
ENGRAM_EDGE_RECEIPT_READ_LIMIT = ENGRAM_MAX_EDGE_RECEIPTS + 1
"""One row past the maximum, so an overflowing revision is rejected and never truncated."""


@dataclass(frozen=True)
class EngramVerifiedSubject:
    """Brain-private verified authority carried through Engram mutation owners."""

    tenant_id: str
    owner_user_id: str | None
    project: ProjectBound

    @classmethod
    def from_auth_context(
        cls, auth_context: VerifiedAuthContext | None, *, tenant_id: str
    ) -> EngramVerifiedSubject:
        """Bind one interceptor-verified caller to a resolved tenant."""
        if auth_context is None or not isinstance(auth_context.project_binding, ProjectBound):
            raise SecurityError("Engram curation requires verified project-bound authorization")
        return cls(
            tenant_id=tenant_id,
            owner_user_id=auth_context.token.user_id,
            project=auth_context.project_binding,
        )

    def row_keys(self) -> tuple[str, str, str]:
        """Return exact durable row keys only for a user-bound verified subject."""
        if not isinstance(self.owner_user_id, str) or not self.owner_user_id:
            raise SecurityError("Engram curation requires a user-bound verified subject")
        return self.tenant_id, self.owner_user_id, self.project.project_id

    def assert_row_keys(self, *, tenant_id: str, user_id: str, project_id: str) -> None:
        """Reject scalar row keys that differ from the verified authority."""
        if self.row_keys() != (tenant_id, user_id, project_id):
            raise BrainValidationError("Engram verified subject does not match row keys")

    def assert_tenant_owner(self, *, tenant_id: str, user_id: str | None) -> None:
        """Reject dependency lookup keys that differ from verified authority."""
        if self.owner_user_id is None:
            if tenant_id != self.tenant_id or user_id:
                raise BrainValidationError("Engram verified subject does not match row keys")
            return
        subject_tenant_id, owner_user_id, _ = self.row_keys()
        if (subject_tenant_id, owner_user_id) != (tenant_id, user_id):
            raise BrainValidationError("Engram verified subject does not match row keys")

    def assert_owner(self, *, tenant_id: str, user_id: str | None, project_id: str) -> None:
        """Bind an exact owner key to verified tenant and project authority."""
        if (tenant_id, project_id) != (self.tenant_id, self.project.project_id):
            raise BrainValidationError("Engram verified subject does not match owner")
        if self.owner_user_id is not None:
            if user_id != self.owner_user_id:
                raise BrainValidationError("Engram verified subject does not match owner")
        elif user_id is not None:
            raise BrainValidationError("service Engram subject cannot carry a user row key")


def dependency_receipt(
    *,
    cell_id: str,
    content_hash: str,
    source_id: str,
    source_revision_id: str,
    manifest_hash: str,
    scope_path: object,
    visibility: str,
    source_visibility: str,
    redaction_status: str,
    source_type: str,
    cell_owner: object,
    source_owner: object,
    subject: EngramVerifiedSubject,
) -> EngramDependencyReceipt:
    """Validate one persisted Cell dependency receipt and enforce reader visibility."""
    if source_owner is not None and not isinstance(source_owner, str):
        raise BrainValidationError("Engram Cell dependency owner policy is invalid")
    expected_visibility = "private" if source_visibility == "user" else "tenant"
    if (
        source_visibility not in {"user", "tenant"}
        or cell_owner != source_owner
        or visibility != expected_visibility
    ):
        raise BrainValidationError("Engram Cell dependency owner policy is invalid")
    try:
        receipt = EngramDependencyReceipt.model_validate(
            {
                "cell_id": cell_id,
                "content_hash": content_hash,
                "source_id": source_id,
                "source_revision_id": source_revision_id,
                "manifest_hash": manifest_hash,
                "scope_path": scope_path,
                "visibility": visibility,
                "owner_user_id": source_owner,
                "source_visibility": source_visibility,
                "redaction_status": redaction_status,
                "source_type": source_type,
            }
        )
    except (TypeError, ValueError) as exc:
        raise BrainValidationError("Engram Cell dependency receipt is invalid") from exc
    if receipt.visibility == "private" and receipt.owner_user_id != subject.owner_user_id:
        raise BrainValidationError("Engram Cell dependency is not visible to this user")
    return receipt


def dependency_receipt_from_row(
    row: Mapping[str, object], *, subject: EngramVerifiedSubject
) -> EngramDependencyReceipt:
    """Decode one current Cell source row into its visibility-checked receipt."""
    return dependency_receipt(
        cell_id=row_text(row, "cell_id"),
        content_hash=row_text(row, "content_hash"),
        source_id=row_text(row, "source_id"),
        source_revision_id=row_text(row, "source_revision_id"),
        manifest_hash=row_text(row, "manifest_hash"),
        scope_path=row.get("scope_path"),
        visibility=row_text(row, "visibility"),
        source_visibility=row_text(row, "source_visibility"),
        redaction_status=row_text(row, "redaction_status"),
        source_type=row_text(row, "source_type"),
        cell_owner=row.get("cell_owner_user_id"),
        source_owner=row.get("source_owner_user_id"),
        subject=subject,
    )


def provenance_receipt(
    dependencies: tuple[EngramDependencyReceipt, ...],
    evidence_refs: tuple[EngramEvidenceRef, ...],
    owner_receipts: tuple[EngramEvidenceOwnerReceipt, ...] = (),
) -> EngramProvenanceReceipt:
    """Build one immutable Engram provenance receipt from validated dependencies."""
    try:
        return provenance_from_dependencies(dependencies, evidence_refs, owner_receipts)
    except ValueError as exc:
        raise BrainValidationError("Engram dependency receipt is invalid") from exc


def _required_owner_refs(
    *,
    subject: EngramVerifiedSubject,
    tenant_id: str,
    user_id: str | None,
    evidence_refs: tuple[EngramEvidenceRef, ...],
) -> tuple[str, tuple[EngramEvidenceRef, ...]]:
    """Return the verified owner and the references only that user can resolve."""
    subject.assert_tenant_owner(tenant_id=tenant_id, user_id=user_id)
    required = tuple(filter(requires_engram_owner_receipt, evidence_refs))
    if subject.owner_user_id is None:
        if user_id is not None or required:
            raise BrainValidationError("service-owned Engrams cannot cite user-owned evidence")
        return "", ()
    return subject.owner_user_id, required


def sqlite_owner_receipts(
    db: sqlite3.Connection,
    *,
    subject: EngramVerifiedSubject,
    tenant_id: str,
    user_id: str | None,
    target_scope: SearchScope,
    evidence_refs: tuple[EngramEvidenceRef, ...],
) -> tuple[EngramEvidenceOwnerReceipt, ...]:
    """Re-resolve every non-Cell evidence owner inside the current SQLite transaction."""
    from contextunity.brain.engrams.owner_evidence import resolve_sqlite_owner_evidence

    owner_user_id, required = _required_owner_refs(
        subject=subject, tenant_id=tenant_id, user_id=user_id, evidence_refs=evidence_refs
    )
    return tuple(
        resolve_sqlite_owner_evidence(
            db,
            subject=subject,
            tenant_id=tenant_id,
            user_id=owner_user_id,
            project_id=subject.project.project_id,
            requested_scope=target_scope,
            reference=reference,
        ).receipt
        for reference in required
    )


async def postgres_owner_receipts(
    conn: PgConnection,
    *,
    subject: EngramVerifiedSubject,
    tenant_id: str,
    user_id: str | None,
    target_scope: SearchScope,
    evidence_refs: tuple[EngramEvidenceRef, ...],
    lock: bool = True,
) -> tuple[EngramEvidenceOwnerReceipt, ...]:
    """Re-resolve non-Cell owners under PostgreSQL's existing RLS transaction."""
    from contextunity.brain.engrams.owner_evidence import resolve_postgres_owner_evidence

    owner_user_id, required = _required_owner_refs(
        subject=subject, tenant_id=tenant_id, user_id=user_id, evidence_refs=evidence_refs
    )
    resolved = [
        await resolve_postgres_owner_evidence(
            conn,
            subject=subject,
            tenant_id=tenant_id,
            user_id=owner_user_id,
            project_id=subject.project.project_id,
            requested_scope=target_scope,
            reference=reference,
            lock=lock,
        )
        for reference in required
    ]
    return tuple(evidence.receipt for evidence in resolved)


def subject_receipt(
    *,
    tenant_id: str,
    owner_user_id: str | None,
    project: ProjectBound,
    search_scope: SearchScope,
    visibility: CellVisibility,
    edge_id: UUID,
    edge_revision_id: UUID,
    edge_content_hash: str,
    pins: tuple[CellEdgeSourcePin, ...],
    relation: CellRelation = CellRelation.SUPPORTS,
) -> EngramCellEdgeSubjectReceipt:
    """Construct one fail-closed CellEdge subject receipt for Curator validation."""
    try:
        return EngramCellEdgeSubjectReceipt(
            tenant_id=tenant_id,
            owner_user_id=owner_user_id,
            project=project,
            search_scope=search_scope,
            visibility=visibility,
            edge_id=edge_id,
            edge_revision_id=edge_revision_id,
            edge_content_hash=edge_content_hash,
            relation=relation,
            pins=pins,
        )
    except ValueError as exc:
        raise BrainValidationError("Engram CellEdge subject receipt is invalid") from exc


def resolved_subject_receipts(
    *,
    subject: EngramVerifiedSubject,
    provenance: EngramProvenanceReceipt,
    edges: tuple[EngramEdgeDependencyReceipt, ...],
    dependencies: tuple[EngramDependencyReceipt, ...],
) -> tuple[EngramCellEdgeSubjectReceipt, ...]:
    """Bind current CellEdge source evidence to the verified curation subject."""
    dependency_by_cell = {dependency.cell_id: dependency for dependency in dependencies}
    try:
        return tuple(
            subject_receipt(
                tenant_id=subject.tenant_id,
                owner_user_id=subject.owner_user_id,
                project=subject.project,
                search_scope=provenance.scope,
                visibility=provenance.visibility,
                edge_id=edge.edge_id,
                edge_revision_id=edge.revision_id,
                edge_content_hash=edge.content_hash,
                relation=edge.relation,
                pins=_receipt_pins(subject, edge, dependency_by_cell),
            )
            for edge in edges
        )
    except KeyError as exc:
        raise BrainValidationError("Engram CellEdge subject receipt source is unavailable") from exc


def owned_receipt_payloads(
    rows: Sequence[Mapping[str, object]], *, subject: EngramVerifiedSubject, tenant_id: str
) -> tuple[object, ...]:
    """Return one revision's keyed raw receipts only to the subject owning its persisted Engram.

    Each row carries the Engram's ``owner_user_id`` and ``project_id`` beside one receipt;
    an Engram without CellEdge receipts yields a single row whose ``edge_id`` is null.
    """
    if not rows:
        raise BrainValidationError("Engram CellEdge subject receipt parent is unavailable")
    owner_user_id, project_id = rows[0].get("owner_user_id"), rows[0].get("project_id")
    if not isinstance(owner_user_id, str | None) or not isinstance(project_id, str):
        raise BrainValidationError("persisted Engram owner is invalid")
    subject.assert_owner(tenant_id=tenant_id, user_id=owner_user_id, project_id=project_id)
    receipts = tuple({key: row.get(key) for key in ("edge_id", "receipt_json")} for row in rows)
    return () if receipts == ({"edge_id": None, "receipt_json": None},) else receipts


def json_object_items(
    payloads: object, *, bound: int | None = None
) -> tuple[dict[str, object], ...]:
    """Decode a JSON array of objects, rejecting an overflowing one before its items."""
    items = json_loads(payloads) if isinstance(payloads, str) else payloads
    if not is_object_sequence(items):
        raise ValueError("items")
    if bound is not None and len(items) > bound:
        raise BrainValidationError("persisted Engram CellEdge subject receipt bound is exceeded")
    decoded: list[dict[str, object]] = []
    for item in items:
        value = json_loads(item) if isinstance(item, str) else item
        if not is_object_dict(value):
            raise ValueError("item")
        decoded.append(value)
    return tuple(decoded)


def decode_subject_receipts(payloads: object) -> tuple[EngramCellEdgeSubjectReceipt, ...]:
    """Decode bounded receipts, requiring each explicit relation and its own stored edge key."""
    receipts: list[EngramCellEdgeSubjectReceipt] = []
    try:
        for stored in json_object_items(payloads, bound=ENGRAM_MAX_EDGE_RECEIPTS):
            if stored.keys() != {"edge_id", "receipt_json"}:
                raise ValueError("stored receipt")
            (raw,) = json_object_items((stored["receipt_json"],))
            if not isinstance(raw.get("relation"), str):
                raise ValueError("relation")
            receipt = EngramCellEdgeSubjectReceipt.model_validate(raw)
            if stored["edge_id"] != str(receipt.edge_id):
                raise ValueError("edge_id")
            receipts.append(receipt)
    except (TypeError, ValueError) as exc:
        raise BrainValidationError("persisted Engram CellEdge subject receipt is invalid") from exc
    return tuple(receipts)


def batch_resolved_dependencies(
    record: EngramRecord,
    *,
    edges: tuple[EngramEdgeDependencyReceipt, ...],
    live_cells: Mapping[UUID, EngramDependencyReceipt],
) -> EngramResolvedDependencies:
    """Bind one dependency-current batch parent to its live edge endpoints and supporting Cells."""
    persisted = {dependency.cell_id: dependency for dependency in record.provenance.dependencies}
    for edge in edges:
        for cell_id in (edge.source_cell_id, edge.target_cell_id):
            if persisted.get(cell_id) != live_cells.get(cell_id):
                raise BrainValidationError("Engram dependency provenance is no longer current")
    cell_ids = {cell_id for edge in edges for cell_id in edge.cell_ids}
    return EngramResolvedDependencies(
        provenance=record.provenance,
        edge_dependencies=edges,
        current_dependencies=tuple(live_cells[key] for key in cell_ids if key in live_cells),
    )


def materialize_view_edge_rows(
    *,
    subject: EngramVerifiedSubject,
    record: EngramRecord,
    resolved: EngramResolvedDependencies,
    receipts: tuple[EngramCellEdgeSubjectReceipt, ...],
) -> tuple[EngramViewEvidenceCellEdge, ...]:
    """Build rows only from persisted receipts equal to those current evidence produces.

    Equality covers subject, scope, visibility, edge identity, relation, every source pin,
    order, and cardinality; any difference raises ``BrainValidationError``.
    """
    if resolved.provenance != record.provenance:
        raise BrainValidationError("Engram dependency provenance is no longer current")
    if receipts != resolved_subject_receipts(
        subject=subject,
        provenance=resolved.provenance,
        edges=resolved.edge_dependencies,
        dependencies=resolved.current_dependencies,
    ):
        raise BrainValidationError("persisted Engram CellEdge subject receipt is not current")
    references = tuple(
        reference
        for reference in record.evidence_refs
        if isinstance(reference, CellEdgeRevisionRef)
    )
    by_identity = {
        (receipt.edge_id, receipt.edge_revision_id, receipt.edge_content_hash): receipt
        for receipt in receipts
    }
    identities = tuple((ref.edge_id, ref.revision_id, ref.content_hash) for ref in references)
    if len(identities) != len(receipts) or set(identities) != set(by_identity):
        raise BrainValidationError(
            "persisted Engram CellEdge subject receipt does not match evidence"
        )
    return tuple(
        EngramViewEvidenceCellEdge(
            edge_id=receipt.edge_id,
            revision_id=receipt.edge_revision_id,
            content_hash=receipt.edge_content_hash,
            relation=receipt.relation,
        )
        for receipt in map(by_identity.__getitem__, identities)
    )


def _receipt_pins(
    subject: EngramVerifiedSubject,
    edge: EngramEdgeDependencyReceipt,
    dependencies: dict[UUID, EngramDependencyReceipt],
) -> tuple[CellEdgeSourcePin, ...]:
    """Return canonical endpoint and supporting source pins for one resolved edge."""
    return (
        _source_pin(subject, dependencies[edge.source_cell_id], "source_cell_id"),
        _source_pin(subject, dependencies[edge.target_cell_id], "target_cell_id"),
        *(
            _source_pin(subject, dependencies[cell_id], "supporting")
            for cell_id in sorted(edge.supporting_cell_ids)
        ),
    )


def _source_pin(
    subject: EngramVerifiedSubject,
    dependency: EngramDependencyReceipt,
    association: Literal["source_cell_id", "target_cell_id", "supporting"],
) -> CellEdgeSourcePin:
    """Project one exact current source dependency into a Brain-private pin."""
    scope = (
        SearchScope(mode="exact", path=dependency.scope_path)
        if dependency.scope_path is not None
        else SearchScope(mode="tenant")
    )
    return CellEdgeSourcePin(
        tenant_id=subject.tenant_id,
        owner_user_id=subject.owner_user_id,
        project_id=subject.project.project_id,
        cell_id=dependency.cell_id,
        source_id=dependency.source_id,
        source_revision_id=dependency.source_revision_id,
        manifest_hash=dependency.manifest_hash,
        cell_content_hash=dependency.content_hash,
        search_scope=scope,
        visibility=dependency.visibility,
        association=association,
    )


__all__ = (
    "ENGRAM_EDGE_RECEIPT_READ_LIMIT",
    "ENGRAM_MAX_EDGE_RECEIPTS",
    "EngramVerifiedSubject",
    "batch_resolved_dependencies",
    "decode_subject_receipts",
    "dependency_receipt_from_row",
    "json_object_items",
    "materialize_view_edge_rows",
    "owned_receipt_payloads",
    "postgres_owner_receipts",
    "provenance_receipt",
    "resolved_subject_receipts",
    "sqlite_owner_receipts",
    "subject_receipt",
)
