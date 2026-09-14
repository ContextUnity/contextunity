"""Canonical automatic evidence references for one BrainDreamer plan."""

from __future__ import annotations

from collections.abc import Iterable, Mapping
from uuid import UUID

from contextunity.core.cell_edges import (
    CellEdgeRevisionRef,
    ExecutionTraceArtifactCellEdgeEvidenceRef,
)
from contextunity.core.engrams import (
    EngramDebugCaseEvidenceRef,
    EngramEvidenceRef,
    EngramEvidenceUuidRef,
    engram_evidence_identity,
)
from contextunity.core.sdk.execution_trace_artifacts import (
    ExecutionTraceArtifactIdentity,
    ExecutionTraceArtifactRef,
)

from contextunity.brain.core.exceptions import BrainValidationError


def automatic_evidence_union(
    references: Iterable[EngramEvidenceRef], *, max_candidates: int
) -> tuple[EngramEvidenceRef, ...]:
    """Return the bounded deterministic union under Core's closed identity contract."""
    by_identity = {engram_evidence_identity(reference): reference for reference in references}
    return tuple(reference for _, reference in sorted(by_identity.items())[:max_candidates])


def brain_cell_reference(row: Mapping[str, object]) -> EngramEvidenceUuidRef:
    """Build one selected current BrainCell reference."""
    return _uuid_reference("brain_cell", row, "id")


def brain_synapse_reference(row: Mapping[str, object]) -> EngramEvidenceUuidRef:
    """Build one selected current Synapse reference."""
    return _uuid_reference("brain_synapse", row, "id")


def final_verdict_reference(row: Mapping[str, object]) -> EngramEvidenceUuidRef:
    """Build one selected terminal FinalVerdict reference."""
    return _uuid_reference("final_verdict", row, "id")


def execution_trace_reference(row: Mapping[str, object]) -> EngramEvidenceUuidRef:
    """Build one selected terminal ExecutionTrace reference."""
    return _uuid_reference("execution_trace", row, "id")


def cell_edge_revision_reference(row: Mapping[str, object]) -> CellEdgeRevisionRef:
    """Build one selected exact current CellEdge revision reference."""
    try:
        return CellEdgeRevisionRef(
            edge_id=_uuid(row, "edge_id"),
            revision_id=_uuid(row, "revision_id"),
            content_hash=_text(row, "content_hash"),
        )
    except ValueError as exc:
        raise BrainValidationError("consolidation CellEdge candidate is malformed") from exc


def debug_case_reference(row: Mapping[str, object]) -> EngramDebugCaseEvidenceRef:
    """Build one selected immutable UDB occurrence reference."""
    try:
        return EngramDebugCaseEvidenceRef(
            kind="debug_case",
            id=_uuid(row, "case_id"),
            occurrence_id=_uuid(row, "occurrence_id"),
        )
    except ValueError as exc:
        raise BrainValidationError("consolidation DebugCase candidate is malformed") from exc


def execution_trace_artifact_reference(
    row: Mapping[str, object], *, tenant_id: str, user_id: str, project_id: str
) -> ExecutionTraceArtifactCellEdgeEvidenceRef:
    """Build one raw-content-free v1 artifact reference under the verified owner."""
    try:
        identity = ExecutionTraceArtifactIdentity(
            tenant_id=tenant_id,
            user_id=user_id,
            project_id=project_id,
            trace_id=_uuid(row, "trace_id"),
            graph_run_id=_uuid(row, "graph_run_id"),
            invocation_id=_uuid(row, "invocation_id"),
            provider_attempt_id=_uuid(row, "provider_attempt_id"),
            artifact_kind="model_io",
        )
        return ExecutionTraceArtifactCellEdgeEvidenceRef(
            kind="execution_trace_artifact",
            artifact_ref=ExecutionTraceArtifactRef.model_validate(
                {
                    "artifact_id": str(_uuid(row, "artifact_id")),
                    "identity": identity,
                    "capture_state": "captured",
                    "storage_state": _text(row, "storage_state"),
                    "content_digest": _text(row, "content_digest"),
                    "request_bytes": _integer(row, "request_bytes"),
                    "response_bytes": _integer(row, "response_bytes"),
                }
            ),
        )
    except ValueError as exc:
        raise BrainValidationError("consolidation trace artifact candidate is malformed") from exc


def _uuid_reference(kind: str, row: Mapping[str, object], field: str) -> EngramEvidenceUuidRef:
    try:
        return EngramEvidenceUuidRef.model_validate({"kind": kind, "id": str(_uuid(row, field))})
    except ValueError as exc:
        raise BrainValidationError("consolidation evidence candidate is malformed") from exc


def _uuid(row: Mapping[str, object], field: str) -> UUID:
    try:
        return UUID(_text(row, field))
    except ValueError as exc:
        raise BrainValidationError(
            "consolidation evidence candidate has an invalid identity"
        ) from exc


def _text(row: Mapping[str, object], field: str) -> str:
    value = row.get(field)
    if isinstance(value, str) and value:
        return value
    raise BrainValidationError("consolidation evidence candidate has an invalid field")


def _integer(row: Mapping[str, object], field: str) -> int:
    value = row.get(field)
    if isinstance(value, int) and not isinstance(value, bool):
        return value
    raise BrainValidationError("consolidation evidence candidate has an invalid byte count")


__all__ = (
    "automatic_evidence_union",
    "brain_cell_reference",
    "brain_synapse_reference",
    "cell_edge_revision_reference",
    "debug_case_reference",
    "execution_trace_artifact_reference",
    "execution_trace_reference",
    "final_verdict_reference",
)
