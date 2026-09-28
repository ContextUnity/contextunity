"""PostgreSQL storage for durable Project and Tenant Engram receipts."""

from __future__ import annotations

import hashlib
import json
from datetime import UTC, datetime, timedelta
from typing import TypeAlias, cast
from uuid import UUID

from contextunity.core.engram_operations import (
    EngramOperationReceipt,
    EngramServiceAudience,
    EngramServiceSelection,
    FinishEngramConsolidation,
    RecordEngramOperationAttemptRequest,
)
from contextunity.core.engram_sources import EngramSourcePinReceipt, SelectEngramSourcesReceipt
from contextunity.core.engrams import EngramRecord

from contextunity.brain.core.exceptions import BrainValidationError
from contextunity.brain.engrams.owner import EngramOperationCommit, EngramOwner
from contextunity.brain.storage.engram_operation_receipts import (
    MAX_SERVICE_OPERATION_SECONDS,
    SERVICE_OPERATION_KIND,
    OperationReceiptRow,
    actor_audit_for_attempt,
    operation_output_digest,
    owner_values,
    receipt_from_row,
    selection_digest,
)

from .base import PostgresStoreBase
from .helpers import PgConnection, fetch_all_normalized

_ReceiptRow: TypeAlias = dict[str, object]
_SqlParams: TypeAlias = dict[str, object]


class PostgresEngramOperationReceiptsMixin(PostgresStoreBase):
    """Reserve, read, and finish one exact receipt under the tenant RLS fence."""

    async def record_engram_operation_attempt(
        self, *, owner: EngramOwner, request: RecordEngramOperationAttemptRequest
    ) -> EngramOperationReceipt:
        """Insert or replay one immutable source-selection attempt."""
        _require_owner_matches_audience(owner, request.audience)
        digest = selection_digest(request.selection)
        actor = actor_audit_for_attempt(request.audience, request.initiator_user_id)
        async with await self.tenant_connection(owner.tenant_id) as conn:
            await conn.execute(
                """INSERT INTO engram_operations (
                    tenant_id, owner_kind, owner_id, owner_user_id, producer_project_id,
                    operation_id, operation_kind, request_digest, input_digest_version,
                    selection_digest, actor_audit_kind, actor_audit_id, attempt_count,
                    first_attempt_at, last_attempt_at, status
                ) VALUES (
                    %(tenant_id)s, %(owner_kind)s, %(owner_id)s, %(owner_user_id)s,
                    %(producer_project_id)s, %(operation_id)s, %(operation_kind)s,
                    %(request_digest)s, %(input_digest_version)s, %(selection_digest)s,
                    %(actor_audit_kind)s, %(actor_audit_id)s, 1, %(now)s, %(now)s, 'running'
                )
                ON CONFLICT (tenant_id, owner_kind, owner_id, operation_id) DO NOTHING""",
                {
                    **_owner_params(owner, request.operation_id),
                    "operation_kind": SERVICE_OPERATION_KIND,
                    "request_digest": request.input_digest,
                    "input_digest_version": request.input_digest_version,
                    "selection_digest": digest,
                    "actor_audit_kind": actor.kind,
                    "actor_audit_id": actor.id,
                    "now": datetime.now(UTC),
                },
            )
            row = await _select_receipt_for_update(
                conn, owner=owner, operation_id=request.operation_id
            )
            if row is None:
                raise BrainValidationError("Engram operation receipt was not persisted")
            _validate_receipt_binding(
                row,
                owner=owner,
                input_digest=request.input_digest,
                expected_selection_digest=digest,
            )
            row = await _age_stale_receipt(
                conn,
                owner=owner,
                operation_id=request.operation_id,
                row=row,
            )
            return receipt_from_row(cast(OperationReceiptRow, row), audience=request.audience)

    async def get_engram_operation_receipt(
        self,
        *,
        owner: EngramOwner,
        operation_id: UUID,
        audience: EngramServiceAudience,
        expected_input_digest: str | None = None,
        expected_selection: EngramServiceSelection | None = None,
    ) -> EngramOperationReceipt | None:
        """Read one receipt only for its exact typed owner and producer project."""
        _require_owner_matches_audience(owner, audience)
        async with await self.tenant_connection(owner.tenant_id) as conn:
            row = await _select_receipt_for_update(conn, owner=owner, operation_id=operation_id)
            if row is None:
                return None
            _validate_receipt_binding(
                row,
                owner=owner,
                input_digest=expected_input_digest,
                expected_selection_digest=(
                    selection_digest(expected_selection) if expected_selection is not None else None
                ),
            )
            row = await _age_stale_receipt(
                conn,
                owner=owner,
                operation_id=operation_id,
                row=row,
            )
            return receipt_from_row(cast(OperationReceiptRow, row), audience=audience)

    async def finish_engram_operation(
        self, *, owner: EngramOwner, request: FinishEngramConsolidation
    ) -> EngramOperationReceipt:
        """Finalize a non-committing receipt after an exact digest comparison."""
        _require_owner_matches_audience(owner, request.audience)
        digest = selection_digest(request.selection)
        async with await self.tenant_connection(owner.tenant_id) as conn:
            row = await _select_receipt_for_update(
                conn, owner=owner, operation_id=request.operation_id
            )
            if row is None:
                raise BrainValidationError(
                    "Engram operation attempt must be recorded before finalization"
                )
            _validate_receipt_binding(
                row,
                owner=owner,
                input_digest=request.input_digest,
                expected_selection_digest=digest,
            )
            row = await _age_stale_receipt(
                conn,
                owner=owner,
                operation_id=request.operation_id,
                row=row,
            )
            if row.get("status") != "running":
                return receipt_from_row(cast(OperationReceiptRow, row), audience=request.audience)
            rows = await fetch_all_normalized(
                conn,
                """UPDATE engram_operations SET status = %(status)s, failure_code = %(failure_code)s,
                       last_attempt_at = %(now)s
                   WHERE tenant_id = %(tenant_id)s AND owner_kind = %(owner_kind)s
                     AND owner_id = %(owner_id)s AND operation_id = %(operation_id)s
                     AND operation_kind = %(operation_kind)s
                     AND producer_project_id = %(producer_project_id)s
                     AND status = 'running' AND request_digest = %(request_digest)s
                     AND selection_digest = %(selection_digest)s
                   RETURNING tenant_id, owner_kind, owner_id, owner_user_id, producer_project_id,
                       operation_id::text AS operation_id, operation_kind, request_digest,
                       input_digest_version, selection_digest, actor_audit_kind, actor_audit_id,
                       attempt_count, first_attempt_at, last_attempt_at, status, failure_code,
                         engram_id::text AS engram_id, outcome_revision, output_digest""",
                {
                    **_owner_params(owner, request.operation_id),
                    "operation_kind": SERVICE_OPERATION_KIND,
                    "request_digest": request.input_digest,
                    "selection_digest": digest,
                    "status": request.status,
                    "failure_code": request.failure_code,
                    "now": datetime.now(UTC),
                },
            )
            if len(rows) != 1:
                raise BrainValidationError(
                    "Engram operation terminal receipt compare-and-swap failed"
                )
            return receipt_from_row(cast(OperationReceiptRow, rows[0]), audience=request.audience)


async def commit_engram_operation_postgres(
    conn: PgConnection,
    *,
    owner: EngramOwner,
    operation_commit: EngramOperationCommit,
    record: EngramRecord,
) -> None:
    """CAS a running receipt in the canonical Engram transaction after grant rechecks."""
    try:
        operation_commit.validate_owner(owner)
    except ValueError as exc:
        raise BrainValidationError("Engram operation selection does not match its owner") from exc
    selection = operation_commit.selection
    if not isinstance(selection, SelectEngramSourcesReceipt):
        raise BrainValidationError("Project and Tenant operations require a service selection")
    _require_owner_matches_audience(owner, selection.audience)
    digest = selection_digest(selection)
    await _recheck_service_selection_postgres(conn, owner=owner, selection=selection)
    result = await conn.execute(
        """UPDATE engram_operations SET status = 'committed', failure_code = NULL,
               engram_id = %(engram_id)s, outcome_revision = %(outcome_revision)s,
               output_digest = %(output_digest)s, last_attempt_at = %(now)s
           WHERE tenant_id = %(tenant_id)s AND owner_kind = %(owner_kind)s
             AND owner_id = %(owner_id)s AND operation_id = %(operation_id)s
             AND operation_kind = %(operation_kind)s
             AND producer_project_id = %(producer_project_id)s
             AND status = 'running' AND input_digest_version = %(input_digest_version)s
             AND request_digest = %(request_digest)s AND selection_digest = %(selection_digest)s""",
        {
            **_owner_params(owner, operation_commit.operation_id),
            "operation_kind": SERVICE_OPERATION_KIND,
            "input_digest_version": operation_commit.input_digest_version,
            "request_digest": operation_commit.input_digest,
            "selection_digest": digest,
            "engram_id": record.engram_id,
            "outcome_revision": record.revision,
            "output_digest": operation_output_digest(record),
            "now": datetime.now(UTC),
        },
    )
    if result.rowcount != 1:
        raise BrainValidationError("Engram operation commit receipt compare-and-swap failed")


async def load_committed_engram_operation_postgres(
    conn: PgConnection,
    *,
    owner: EngramOwner,
    operation_commit: EngramOperationCommit,
) -> tuple[str, int, str] | None:
    """Return an exact previously committed result for canonical replay."""
    try:
        operation_commit.validate_owner(owner)
    except ValueError as exc:
        raise BrainValidationError("Engram operation selection does not match its owner") from exc
    selection = operation_commit.selection
    if not isinstance(selection, SelectEngramSourcesReceipt):
        raise BrainValidationError("Project and Tenant operations require a service selection")
    _require_owner_matches_audience(owner, selection.audience)
    rows = await fetch_all_normalized(
        conn,
        """SELECT tenant_id, owner_kind, owner_id, producer_project_id, operation_kind,
                  input_digest_version, request_digest, selection_digest, status,
                  engram_id::text AS engram_id, outcome_revision, output_digest
           FROM engram_operations
           WHERE tenant_id = %(tenant_id)s AND owner_kind = %(owner_kind)s
             AND owner_id = %(owner_id)s AND operation_id = %(operation_id)s
           FOR UPDATE""",
        _owner_params(owner, operation_commit.operation_id),
    )
    if not rows:
        return None
    row = rows[0]
    _validate_receipt_binding(
        row,
        owner=owner,
        input_digest=operation_commit.input_digest,
        expected_selection_digest=selection_digest(selection),
    )
    if row.get("input_digest_version") != operation_commit.input_digest_version:
        raise BrainValidationError(
            "Engram operation id is already bound to a different input digest version"
        )
    if row.get("status") != "committed":
        return None
    engram_id = row.get("engram_id")
    outcome_revision = row.get("outcome_revision")
    output_digest = row.get("output_digest")
    if (
        not isinstance(engram_id, str)
        or not engram_id
        or not isinstance(outcome_revision, int)
        or outcome_revision < 1
        or not isinstance(output_digest, str)
        or not output_digest
    ):
        raise BrainValidationError("Committed Engram operation receipt has invalid result fields")
    return engram_id, outcome_revision, output_digest


async def _select_receipt_for_update(
    conn: PgConnection, *, owner: EngramOwner, operation_id: UUID
) -> _ReceiptRow | None:
    rows = await fetch_all_normalized(
        conn,
        """SELECT tenant_id, owner_kind, owner_id, owner_user_id, producer_project_id,
                  operation_id::text AS operation_id, operation_kind, request_digest,
                  input_digest_version, selection_digest, actor_audit_kind, actor_audit_id,
                  attempt_count, first_attempt_at, last_attempt_at, status, failure_code,
                  engram_id::text AS engram_id, outcome_revision, output_digest
           FROM engram_operations WHERE tenant_id = %(tenant_id)s AND owner_kind = %(owner_kind)s
             AND owner_id = %(owner_id)s AND operation_id = %(operation_id)s
           FOR UPDATE""",
        _owner_params(owner, operation_id),
    )
    return rows[0] if rows else None


async def _age_stale_receipt(
    conn: PgConnection,
    *,
    owner: EngramOwner,
    operation_id: UUID,
    row: _ReceiptRow,
) -> _ReceiptRow:
    """Atomically close a running receipt after its fixed five-minute lease."""
    if row.get("status") != "running":
        return row
    now = datetime.now(UTC)
    rows = await fetch_all_normalized(
        conn,
        """UPDATE engram_operations SET status = 'interrupted', last_attempt_at = %(now)s
           WHERE tenant_id = %(tenant_id)s AND owner_kind = %(owner_kind)s
             AND owner_id = %(owner_id)s AND operation_id = %(operation_id)s
             AND operation_kind = %(operation_kind)s
             AND producer_project_id = %(producer_project_id)s
             AND status = 'running' AND last_attempt_at <= %(stale_before)s
           RETURNING tenant_id, owner_kind, owner_id, owner_user_id, producer_project_id,
               operation_id::text AS operation_id, operation_kind, request_digest,
               input_digest_version, selection_digest, actor_audit_kind, actor_audit_id,
               attempt_count, first_attempt_at, last_attempt_at, status, failure_code,
                engram_id::text AS engram_id, outcome_revision, output_digest""",
        {
            **_owner_params(owner, operation_id),
            "now": now,
            "operation_kind": SERVICE_OPERATION_KIND,
            "stale_before": now - timedelta(seconds=MAX_SERVICE_OPERATION_SECONDS),
        },
    )
    if not rows:
        return row
    if len(rows) != 1:
        raise BrainValidationError("Engram operation stale receipt update returned an invalid row")
    return rows[0]


def _validate_receipt_binding(
    row: _ReceiptRow,
    *,
    owner: EngramOwner,
    input_digest: str | None = None,
    expected_selection_digest: str | None = None,
) -> None:
    """Reject owner, producer, kind, or exact-source digest rebinding."""
    if (
        row.get("tenant_id") != owner.tenant_id
        or row.get("owner_kind") != owner.kind
        or row.get("owner_id") != owner.id
        or row.get("producer_project_id") != owner.project_id
        or row.get("operation_kind") != SERVICE_OPERATION_KIND
    ):
        raise BrainValidationError(
            "Engram operation id is already bound to another owner or operation"
        )
    if input_digest is not None and row.get("request_digest") != input_digest:
        raise BrainValidationError(
            "Engram operation id is already bound to a different input or source selection"
        )
    if (
        expected_selection_digest is not None
        and row.get("selection_digest") != expected_selection_digest
    ):
        raise BrainValidationError(
            "Engram operation id is already bound to a different input or source selection"
        )


def _owner_params(owner: EngramOwner, operation_id: UUID) -> _SqlParams:
    tenant_id, owner_kind, owner_id, operation_key = owner_values(owner, operation_id)
    return {
        "tenant_id": tenant_id,
        "owner_kind": owner_kind,
        "owner_id": owner_id,
        "operation_id": operation_key,
        "owner_user_id": owner.owner_user_id,
        "producer_project_id": owner.project_id,
    }


def _require_owner_matches_audience(owner: EngramOwner, audience: EngramServiceAudience) -> None:
    if audience.kind not in {"project", "tenant"}:
        raise BrainValidationError("Engram service receipts require a Project or Tenant audience")
    try:
        audience_owner = EngramOwner.from_audience(audience, producer_project_id=owner.project_id)
    except ValueError as exc:
        raise BrainValidationError("Engram operation audience does not match its owner") from exc
    if audience_owner != owner:
        raise BrainValidationError("Engram operation audience does not match its owner")


async def _recheck_service_selection_postgres(
    conn: PgConnection, *, owner: EngramOwner, selection: SelectEngramSourcesReceipt
) -> None:
    """Lock and verify the exact current visible source, edge, grant, and publisher pins."""
    audience = selection.audience
    audience_id = audience.project_id if audience.kind == "project" else audience.tenant_id
    if audience.kind == "tenant":
        authority = await fetch_all_normalized(
            conn,
            """SELECT publisher_project_id, revision, state FROM tenant_engram_authority
               WHERE tenant_id = %(tenant_id)s FOR SHARE""",
            {"tenant_id": owner.tenant_id},
        )
        if (
            len(authority) != 1
            or authority[0].get("state") != "active"
            or authority[0].get("publisher_project_id") != owner.project_id
            or authority[0].get("revision") != selection.tenant_authority_revision
        ):
            raise BrainValidationError("Tenant Engram authority changed after source selection")
    grant_expectations = _expected_grants(selection)
    if selection.cells:
        values, params = _values_rows(
            [
                (
                    index,
                    cell.source_id,
                    cell.source_revision_id,
                    cell.cell_id,
                    cell.record_key,
                    cell.content,
                    cell.content_hash,
                    cell.manifest_hash,
                )
                for index, cell in enumerate(selection.cells)
            ],
            (
                "ordinal",
                "source_id",
                "revision_id",
                "cell_id",
                "record_key",
                "content",
                "content_hash",
                "manifest_hash",
            ),
        )
        rows = await fetch_all_normalized(
            conn,
            f"""WITH expected(
                    ordinal, source_id, revision_id, cell_id, record_key, content, content_hash, manifest_hash
                )
                  AS (VALUES {values})
                SELECT expected.ordinal
                FROM expected
                JOIN cell_sources AS source
                  ON source.tenant_id = %(tenant_id)s AND source.source_id::text = expected.source_id
                 AND source.current_revision_id::text = expected.revision_id
                JOIN cell_source_revisions AS revision
                  ON revision.tenant_id = source.tenant_id AND revision.source_id = source.source_id
                 AND revision.revision_id = source.current_revision_id
                 AND revision.manifest_hash = expected.manifest_hash
                JOIN cell_source_revision_cells AS manifest
                  ON manifest.tenant_id = source.tenant_id AND manifest.source_id = source.source_id
                 AND manifest.revision_id = revision.revision_id
                 AND manifest.cell_id::text = expected.cell_id
                 AND manifest.record_key = expected.record_key
                 AND manifest.content_hash = expected.content_hash
                JOIN cells AS cell
                  ON cell.tenant_id = manifest.tenant_id AND cell.id = manifest.cell_id
                 AND cell.source_id = source.source_id
                 AND cell.source_revision_id = revision.revision_id
                 AND cell.source_record_key = manifest.record_key
                 AND cell.content_hash = manifest.content_hash
                 AND cell.content = expected.content
                WHERE source.state = 'active' AND source.visibility = 'tenant' AND source.user_id IS NULL
                  AND cell.visibility = 'tenant' AND cell.user_id IS NULL
                ORDER BY expected.ordinal
                 FOR SHARE OF source, cell""",
            {"tenant_id": owner.tenant_id, **params},
        )
        if len(rows) != len(selection.cells):
            raise BrainValidationError("Selected Engram source is stale or not tenant-visible")
    if selection.edges:
        values, params = _values_rows(
            [
                (
                    index,
                    edge.edge_id,
                    edge.revision_id,
                    edge.content_hash,
                    edge.source_cell_id,
                    edge.target_cell_id,
                    edge.relation.value,
                    edge.weight,
                    edge.created_at,
                )
                for index, edge in enumerate(selection.edges)
            ],
            (
                "ordinal",
                "edge_id",
                "revision_id",
                "content_hash",
                "source_cell_id",
                "target_cell_id",
                "relation",
                "weight",
                "created_at",
            ),
        )
        rows = await fetch_all_normalized(
            conn,
            f"""WITH expected(
                    ordinal, edge_id, revision_id, content_hash, source_cell_id, target_cell_id,
                    relation, weight, created_at
                )
                  AS (VALUES {values})
                SELECT expected.ordinal
                FROM expected
                JOIN cell_edges AS edge
                  ON edge.tenant_id = %(tenant_id)s AND edge.edge_id::text = expected.edge_id
                 AND edge.current_revision_id::text = expected.revision_id
                 AND edge.source_cell_id::text = expected.source_cell_id
                 AND edge.target_cell_id::text = expected.target_cell_id
                 AND edge.relation = expected.relation
                JOIN cell_edge_revisions AS revision
                  ON revision.tenant_id = edge.tenant_id AND revision.edge_id = edge.edge_id
                 AND revision.revision_id = edge.current_revision_id
                 AND revision.content_hash = expected.content_hash
                 AND revision.relation = expected.relation AND revision.weight = expected.weight
                 AND revision.created_at = expected.created_at
                ORDER BY expected.ordinal
                 FOR SHARE OF edge""",
            {"tenant_id": owner.tenant_id, **params},
        )
        if len(rows) != len(selection.edges):
            raise BrainValidationError("Selected CellEdge revision is stale")
    if not grant_expectations:
        return
    values, params = _values_rows(
        [
            (
                index,
                source_kind,
                source_id,
                revision_id,
            )
            for index, (source_kind, source_id, revision_id) in enumerate(grant_expectations)
        ],
        ("ordinal", "source_kind", "source_id", "revision_id"),
    )
    rows = await fetch_all_normalized(
        conn,
        f"""WITH expected(ordinal, source_kind, source_id, revision_id) AS (VALUES {values})
            SELECT expected.ordinal, expected.source_kind, expected.source_id, expected.revision_id,
                   source_grant.grant_id::text AS grant_id, source_grant.current_revision, source_grant.state,
                   source_grant.tenant_authority_revision, source_grant.source_hash, source_grant.source_pins_json
            FROM expected
            JOIN engram_source_grants AS source_grant
              ON source_grant.tenant_id = %(tenant_id)s AND source_grant.audience_kind = %(audience_kind)s
             AND source_grant.audience_id = %(audience_id)s AND source_grant.source_kind = expected.source_kind
             AND source_grant.source_id::text = expected.source_id
             AND source_grant.source_revision_id::text = expected.revision_id
            ORDER BY expected.ordinal
            FOR SHARE OF source_grant""",
        {
            "tenant_id": owner.tenant_id,
            "audience_kind": audience.kind,
            "audience_id": audience_id,
            **params,
        },
    )
    if len(rows) != len(grant_expectations):
        raise BrainValidationError("Selected Engram source grant is missing or revoked")
    for key, row in zip(grant_expectations, rows, strict=True):
        expectation = grant_expectations[key]
        if (
            row.get("state") != "active"
            or row.get("grant_id") != expectation.grant_id
            or row.get("current_revision") != expectation.revision
            or row.get("tenant_authority_revision") != expectation.authority_revision
            or not _grant_pins_match(row.get("source_pins_json"), expectation.pins)
            or not _grant_source_hash_matches(row.get("source_pins_json"), row.get("source_hash"))
        ):
            raise BrainValidationError("Selected Engram source grant is stale or revoked")


class _GrantExpectation:
    """Expected exact grant revision and selected pins for one immutable source key."""

    __slots__ = ("grant_id", "revision", "authority_revision", "pins")

    def __init__(
        self,
        grant_id: str,
        revision: int,
        authority_revision: int | None,
        pins: tuple[EngramSourcePinReceipt, ...],
    ) -> None:
        self.grant_id = grant_id
        self.revision = revision
        self.authority_revision = authority_revision
        self.pins = pins


def _expected_grants(
    selection: SelectEngramSourcesReceipt,
) -> dict[tuple[str, str, str], _GrantExpectation]:
    grants: dict[tuple[str, str, str], _GrantExpectation] = {}
    for cell in selection.cells:
        key = ("cell_source", cell.source_id, cell.source_revision_id)
        pin = EngramSourcePinReceipt(
            source_id=cell.source_id,
            source_revision_id=cell.source_revision_id,
            record_key=cell.record_key,
            cell_id=cell.cell_id,
            content_hash=cell.content_hash,
            manifest_hash=cell.manifest_hash,
        )
        _merge_grant_expectation(
            grants,
            key,
            grant_id=cell.grant_id,
            revision=cell.grant_revision,
            authority_revision=cell.tenant_authority_revision,
            pins=(pin,),
        )
    for edge in selection.edges:
        key = ("cell_edge_revision", edge.edge_id, edge.revision_id)
        _merge_grant_expectation(
            grants,
            key,
            grant_id=edge.grant_id,
            revision=edge.grant_revision,
            authority_revision=edge.tenant_authority_revision,
            pins=edge.endpoint_pins,
        )
    return grants


def _merge_grant_expectation(
    grants: dict[tuple[str, str, str], _GrantExpectation],
    key: tuple[str, str, str],
    *,
    grant_id: str,
    revision: int,
    authority_revision: int | None,
    pins: tuple[EngramSourcePinReceipt, ...],
) -> None:
    existing = grants.get(key)
    if existing is None:
        grants[key] = _GrantExpectation(grant_id, revision, authority_revision, pins)
        return
    if (
        existing.grant_id != grant_id
        or existing.revision != revision
        or existing.authority_revision != authority_revision
    ):
        raise BrainValidationError("Selected Engram source grant pins conflict")
    known_pins = [pin.model_dump(mode="json") for pin in existing.pins]
    merged = (
        *existing.pins,
        *(pin for pin in pins if pin.model_dump(mode="json") not in known_pins),
    )
    existing.pins = merged


def _grant_pins_match(value: object, expected: tuple[EngramSourcePinReceipt, ...]) -> bool:
    if not isinstance(value, list):
        return False
    actual = [pin.model_dump(mode="json") for pin in expected]
    return all(pin in value for pin in actual)


def _grant_source_hash_matches(pins_value: object, source_hash_value: object) -> bool:
    if not isinstance(pins_value, list) or not isinstance(source_hash_value, str):
        return False
    try:
        encoded = json.dumps(pins_value, sort_keys=True, separators=(",", ":"))
    except (TypeError, ValueError):
        return False
    return hashlib.sha256(encoded.encode("utf-8")).hexdigest() == source_hash_value


def _values_rows(
    rows: list[tuple[object, ...]], columns: tuple[str, ...]
) -> tuple[str, _SqlParams]:
    """Build a parameterized VALUES body for one bounded selection batch."""
    values: list[str] = []
    params: _SqlParams = {}
    for row_index, row in enumerate(rows):
        placeholders: list[str] = []
        for column, value in zip(columns, row, strict=True):
            name = f"v_{row_index}_{column}"
            placeholders.append(f"%({name})s")
            params[name] = value
        values.append(f"({', '.join(placeholders)})")
    return ", ".join(values), params


__all__ = (
    "PostgresEngramOperationReceiptsMixin",
    "commit_engram_operation_postgres",
)
