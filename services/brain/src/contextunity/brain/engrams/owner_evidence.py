"""Resolve non-Cell Engram evidence into owner-bound, raw-content-free receipts."""

from __future__ import annotations

import hashlib
import sqlite3
from collections.abc import Generator, Mapping
from typing import TYPE_CHECKING
from uuid import UUID

from contextunity.core.engrams import (
    EngramEvidenceOwnerReceipt,
    EngramEvidenceRef,
    EngramEvidenceUuidRef,
    requires_engram_owner_receipt,
)
from contextunity.core.parsing import json_dumps, json_loads
from contextunity.core.search_cells import SearchScope
from contextunity.core.types import is_object_dict

from contextunity.brain.core.exceptions import BrainValidationError
from contextunity.brain.engrams.edge_evidence_receipts import EngramVerifiedSubject
from contextunity.brain.engrams.owner_evidence_artifacts import validate_artifact_owner_row
from contextunity.brain.engrams.owner_evidence_models import (
    OwnerEvidenceRead,
    OwnerEvidenceSourcePin,
    ResolvedEngramOwnerEvidence,
)
from contextunity.brain.engrams.provenance import scope_allows_scope_path

if TYPE_CHECKING:
    from contextunity.brain.storage.postgres.store.helpers import PgConnection


_TRACE_COLUMNS = (
    "id, user_id, metadata, graph_run_id, payload_digest, terminal_status, final_verdict"
)
_OWNER_VISIBILITY = "private"
_OWNER_SOURCE_VISIBILITY = "user"


def resolve_sqlite_owner_evidence(
    db: sqlite3.Connection,
    *,
    subject: EngramVerifiedSubject,
    tenant_id: str,
    user_id: str,
    project_id: str,
    requested_scope: SearchScope,
    reference: EngramEvidenceRef,
) -> ResolvedEngramOwnerEvidence:
    """Resolve one non-Cell reference under the caller-owned SQLite transaction."""
    _assert_subject_and_reference(
        subject=subject,
        tenant_id=tenant_id,
        user_id=user_id,
        project_id=project_id,
        reference=reference,
    )
    source = _resolve_plan(
        reference=reference,
        tenant_id=tenant_id,
        user_id=user_id,
        project_id=project_id,
        requested_scope=requested_scope,
    )
    try:
        read = next(source)
        while True:
            query, params = _query(read, postgres=False)
            cursor = db.execute(query, params)
            columns = tuple(column[0] for column in cursor.description or ())
            rows = [dict(zip(columns, row, strict=True)) for row in cursor.fetchall()]
            read = source.send(rows)
    except StopIteration as result:
        return _owner_result(reference, result.value, user_id)


async def resolve_postgres_owner_evidence(
    conn: PgConnection,
    *,
    subject: EngramVerifiedSubject,
    tenant_id: str,
    user_id: str,
    project_id: str,
    requested_scope: SearchScope,
    reference: EngramEvidenceRef,
    lock: bool = True,
) -> ResolvedEngramOwnerEvidence:
    """Resolve one non-Cell reference on the established RLS-bound transaction."""
    from contextunity.brain.storage.postgres.store.helpers import fetch_all_normalized

    _assert_subject_and_reference(
        subject=subject,
        tenant_id=tenant_id,
        user_id=user_id,
        project_id=project_id,
        reference=reference,
    )
    source = _resolve_plan(
        reference=reference,
        tenant_id=tenant_id,
        user_id=user_id,
        project_id=project_id,
        requested_scope=requested_scope,
    )
    try:
        read = next(source)
        while True:
            query, params = _query(read, postgres=True, lock=lock)
            read = source.send(await fetch_all_normalized(conn, query, params))
    except StopIteration as result:
        return _owner_result(reference, result.value, user_id)


def _assert_subject_and_reference(
    *,
    subject: EngramVerifiedSubject,
    tenant_id: str,
    user_id: str,
    project_id: str,
    reference: EngramEvidenceRef,
) -> None:
    subject.assert_row_keys(tenant_id=tenant_id, user_id=user_id, project_id=project_id)
    if not requires_engram_owner_receipt(reference):
        raise BrainValidationError("Engram evidence belongs to the Cell currentness resolver")


def _resolve_plan(
    *,
    reference: EngramEvidenceRef,
    tenant_id: str,
    user_id: str,
    project_id: str,
    requested_scope: SearchScope,
) -> Generator[OwnerEvidenceRead, list[dict[str, object]], OwnerEvidenceSourcePin]:
    tenant = {"tenant_id": tenant_id}
    if reference.kind in {"execution_trace", "final_verdict"}:
        if not isinstance(reference, EngramEvidenceUuidRef):
            raise BrainValidationError("Engram trace evidence has an invalid reference type")
        rows = yield OwnerEvidenceRead(
            "execution_traces", _TRACE_COLUMNS, {**tenant, "id": str(reference.id)}
        )
        trace, source_scope = _terminal_trace(
            _one(rows), user_id=user_id, project_id=project_id, requested_scope=requested_scope
        )
        if reference.kind == "final_verdict" and not _object(trace.get("final_verdict")):
            raise BrainValidationError("Engram final verdict evidence is absent")
        return OwnerEvidenceSourcePin(
            source_pin={"trace": trace},
            source_scope=source_scope,
            snapshot_analysis=f"{reference.kind}: terminal status {trace['terminal_status']}.",
        )
    if reference.kind == "brain_synapse":
        rows = yield OwnerEvidenceRead(
            "synapses",
            "id, graph_run_id, content_hash, status, scope_path",
            {**tenant, "id": str(reference.id)},
        )
        synapse = _one(rows)
        if synapse.get("status") not in {"active", "confirmed"}:
            raise BrainValidationError("Engram synapse evidence is not current")
        source_scope = _memory_scope_from_path(synapse.get("scope_path"), requested_scope)
        graph_run_id = _uuid(
            synapse, "graph_run_id", message="Engram synapse evidence lacks its execution owner"
        )
        rows = yield OwnerEvidenceRead(
            "execution_traces", _TRACE_COLUMNS, {**tenant, "graph_run_id": graph_run_id}
        )
        trace, _ = _terminal_trace(
            _one(rows),
            user_id=user_id,
            project_id=project_id,
            requested_scope=requested_scope,
        )
        return OwnerEvidenceSourcePin(
            source_pin={"synapse": synapse, "trace": trace},
            source_scope=source_scope,
            snapshot_analysis="Current synapse backed by an owner-verified terminal execution.",
        )
    if reference.kind == "debug_case":
        rows = yield OwnerEvidenceRead(
            "debug_cases",
            "case_id, fingerprint, case_revision, state",
            {**tenant, "case_id": str(reference.id)},
        )
        case = _one(rows)
        rows = yield OwnerEvidenceRead(
            "debug_case_occurrences",
            "occurrence_id, trace_id, graph_run_id, canonical_digest",
            {
                **tenant,
                "case_id": str(reference.id),
                "occurrence_id": str(reference.occurrence_id),
            },
        )
        occurrence = _one(rows)
        _sha256(
            _text(occurrence, "canonical_digest"),
            message="Engram debug occurrence lacks an immutable digest",
        )
        trace_id = _uuid(
            occurrence, "trace_id", message="Engram debug occurrence lacks an execution owner"
        )
        graph_run_id = _uuid(
            occurrence, "graph_run_id", message="Engram debug occurrence lacks an execution owner"
        )
        rows = yield OwnerEvidenceRead(
            "execution_traces",
            _TRACE_COLUMNS,
            {**tenant, "id": trace_id, "graph_run_id": graph_run_id},
        )
        trace, source_scope = _terminal_trace(
            _one(rows), user_id=user_id, project_id=project_id, requested_scope=requested_scope
        )
        return OwnerEvidenceSourcePin(
            source_pin={"case": case, "occurrence": occurrence, "trace": trace},
            source_scope=source_scope,
            snapshot_analysis="Debug case backed by an immutable owner-verified execution occurrence.",
        )
    if reference.kind == "execution_trace_artifact":
        artifact = reference.artifact_ref
        identity = artifact.identity
        if (identity.tenant_id, identity.user_id, identity.project_id) != (
            tenant_id,
            user_id,
            project_id,
        ):
            raise BrainValidationError("Engram artifact evidence has foreign owner")
        keys = {
            key: str(value)
            for key, value in identity.model_dump(mode="python").items()
            if key != "user_id"
        }
        keys["artifact_id"] = str(artifact.artifact_id)
        rows = yield OwnerEvidenceRead(
            "execution_trace_artifacts",
            "artifact_id, content_schema, content_digest, capture_state, storage_state, request_bytes, response_bytes, revision, protected_envelope, archive_receipt",
            keys,
        )
        artifact_row = _one(rows)
        validate_artifact_owner_row(artifact_row, artifact)
        rows = yield OwnerEvidenceRead(
            "execution_traces",
            _TRACE_COLUMNS,
            {
                **tenant,
                "id": str(identity.trace_id),
                "graph_run_id": str(identity.graph_run_id),
            },
        )
        trace, source_scope = _terminal_trace(
            _one(rows), user_id=user_id, project_id=project_id, requested_scope=requested_scope
        )
        return OwnerEvidenceSourcePin(
            source_pin={"artifact": artifact_row, "trace": trace},
            source_scope=source_scope,
            snapshot_analysis=(
                "Protected model I/O artifact; content remains encrypted and is unavailable to analysis."
            ),
        )
    raise BrainValidationError("Engram evidence belongs to the Cell currentness resolver")


def _owner_result(
    reference: EngramEvidenceRef, result: object, owner_user_id: str
) -> ResolvedEngramOwnerEvidence:
    if not isinstance(result, OwnerEvidenceSourcePin):
        raise BrainValidationError("Engram owner resolver did not produce an immutable source pin")
    try:
        receipt = EngramEvidenceOwnerReceipt.from_owner_resolution(
            evidence_ref=reference,
            source_hash=_hash(result.source_pin),
            source_scope=result.source_scope,
            visibility=_OWNER_VISIBILITY,
            owner_user_id=owner_user_id,
            source_visibility=_OWNER_SOURCE_VISIBILITY,
        )
    except ValueError as exc:
        raise BrainValidationError("Engram owner evidence receipt is invalid") from exc
    return ResolvedEngramOwnerEvidence(receipt=receipt, snapshot_analysis=result.snapshot_analysis)


def _query(
    read: OwnerEvidenceRead, *, postgres: bool, lock: bool = True
) -> tuple[str, dict[str, str]]:
    predicates = [f"{key} = %({key})s" if postgres else f"{key} = :{key}" for key in read.keys]
    query = f"SELECT {read.columns} FROM {read.table} WHERE {' AND '.join(predicates)}"
    return query + (" FOR SHARE" if postgres and lock else ""), read.keys


def _terminal_trace(
    row: Mapping[str, object],
    *,
    user_id: str,
    project_id: str,
    requested_scope: SearchScope | None,
) -> tuple[dict[str, object], SearchScope]:
    metadata = _object(row.get("metadata"))
    if row.get("user_id") != user_id or metadata.get("project_id") != project_id:
        raise BrainValidationError("Engram terminal evidence has foreign owner")
    if row.get("terminal_status") not in {"succeeded", "failed", "cancelled"}:
        raise BrainValidationError("Engram evidence requires a terminal execution")
    _uuid(row, "id", message="Engram terminal evidence has invalid trace identity")
    _uuid(row, "graph_run_id", message="Engram terminal evidence lacks an immutable graph run")
    _sha256(
        _text(row, "payload_digest"),
        message="Engram terminal evidence lacks an immutable payload digest",
    )
    return dict(row), _terminal_receipt_scope(metadata, requested_scope)


def _terminal_receipt_scope(
    metadata: Mapping[str, object], requested_scope: SearchScope | None
) -> SearchScope:
    """Authorize v8 source attestations without treating them as Brain memory paths."""
    attested_path = metadata.get("source_scope_path")
    if attested_path is None:
        if requested_scope is not None and requested_scope.mode != "tenant":
            raise BrainValidationError("Engram terminal evidence requires v8 scope attestation")
        return SearchScope(mode="tenant")
    _validated_scope_path(
        attested_path, message="Engram owner evidence has invalid scope provenance"
    )
    # Terminal v8's project-root attestation is authenticated by terminal persistence and
    # pins the source hash, but is not a Brain memory ltree.  The verified row owner
    # binding above is the authorization that permits it under a requested memory scope.
    return SearchScope(mode="tenant")


def _memory_scope_from_path(path: object, requested_scope: SearchScope | None) -> SearchScope:
    """Apply Brain's requested memory scope to a persisted Brain-memory path."""
    if not isinstance(path, str) and path is not None:
        raise BrainValidationError("Engram owner evidence has invalid scope provenance")
    if requested_scope is not None and not scope_allows_scope_path(requested_scope, path):
        raise BrainValidationError("Engram owner evidence is outside the requested scope")
    if path is None:
        return SearchScope(mode="tenant")
    _validated_scope_path(path, message="Engram owner evidence has invalid scope provenance")
    return SearchScope(mode="exact", path=path)


def _validated_scope_path(path: object, *, message: str) -> str:
    """Validate one persisted ltree-compatible path while retaining the opaque value."""
    if not isinstance(path, str):
        raise BrainValidationError(message)
    try:
        _ = SearchScope(mode="exact", path=path)
    except ValueError as exc:
        raise BrainValidationError(message) from exc
    return path


def _one(rows: list[dict[str, object]]) -> dict[str, object]:
    if len(rows) != 1:
        raise BrainValidationError("Engram owner evidence is missing or ambiguous")
    return rows[0]


def _text(row: Mapping[str, object], field: str) -> str:
    value = row.get(field)
    if isinstance(value, str) and value:
        return value
    raise BrainValidationError(f"Engram owner evidence lacks {field}")


def _uuid(row: Mapping[str, object], field: str, *, message: str) -> str:
    value = _text(row, field)
    try:
        UUID(value)
    except ValueError as exc:
        raise BrainValidationError(message) from exc
    return value


def _sha256(value: str, *, message: str) -> str:
    if len(value) != 64 or any(char not in "0123456789abcdef" for char in value):
        raise BrainValidationError(message)
    return value


def _object(value: object) -> dict[str, object]:
    if isinstance(value, str):
        try:
            value = json_loads(value)
        except ValueError as exc:
            raise BrainValidationError(
                "Engram owner evidence has invalid structured provenance"
            ) from exc
    if is_object_dict(value):
        return value
    raise BrainValidationError("Engram owner evidence has invalid structured provenance")


def _hash(value: object) -> str:
    return hashlib.sha256(json_dumps(value, sort_keys=True).encode()).hexdigest()


__all__ = (
    "ResolvedEngramOwnerEvidence",
    "resolve_postgres_owner_evidence",
    "resolve_sqlite_owner_evidence",
)
