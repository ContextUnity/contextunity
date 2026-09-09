"""SQLite reconciliation of typed Engram reverse dependencies before source purge."""

from __future__ import annotations

import json
import sqlite3
from typing import NoReturn

from contextunity.core.parsing import json_loads

from contextunity.brain.core.exceptions import BrainValidationError, SourceLifecycleStateError
from contextunity.brain.engrams.dependency_reconciliation import (
    CanonicalEngramDependencies,
    EdgeEndpoints,
    canonical_index_rows,
    edge_receipt_key,
    index_rows_match,
    parse_canonical_dependencies,
    validate_canonical_dependency_closure,
)


def inventory_reconciled_engram_dependencies(
    cursor: sqlite3.Cursor, *, tenant_id: str, source_id: str, max_dependency_rows: int
) -> tuple[frozenset[str], int]:
    """Return a verified predecessor closure and its exact ledger-inclusive deletion count."""
    direct = _direct_doomed(
        cursor, tenant_id=tenant_id, source_id=source_id, limit=max_dependency_rows
    )
    doomed = _predecessor_closure(
        cursor, tenant_id=tenant_id, seed=direct, limit=max_dependency_rows
    )
    if not doomed:
        return doomed, 0
    records = cursor.execute(
        """SELECT engram.engram_id, engram.project_id, revision.revision, revision.provenance
            FROM engrams AS engram
            JOIN engram_revisions AS revision ON revision.tenant_id = engram.tenant_id
              AND revision.engram_id = engram.engram_id
            WHERE engram.tenant_id = ?
              AND engram.engram_id IN (SELECT value FROM json_each(?))
            ORDER BY engram.engram_id, revision.revision LIMIT ?""",
        (tenant_id, _engram_ids_param(doomed), _materialization_limit(max_dependency_rows)),
    ).fetchall()
    if len(records) > max_dependency_rows:
        _over_bound()
    if len(records) != len(doomed):
        _invalid()
    for record in records:
        _reconcile_record(cursor, tenant_id=tenant_id, record=record, limit=max_dependency_rows)
    count = cursor.execute(
        """WITH doomed(engram_id) AS (SELECT value FROM json_each(?))
           SELECT
            (SELECT COUNT(*) FROM engrams WHERE tenant_id = ? AND engram_id IN doomed) +
            (SELECT COUNT(*) FROM engram_revisions WHERE tenant_id = ? AND engram_id IN doomed) +
            (SELECT COUNT(*) FROM engram_links WHERE tenant_id = ? AND engram_id IN doomed) +
            (SELECT COUNT(*) FROM engram_evidence WHERE tenant_id = ? AND engram_id IN doomed) +
              (SELECT COUNT(*) FROM engram_dependencies WHERE tenant_id = ? AND engram_id IN doomed) +
              (SELECT COUNT(*) FROM engram_replays WHERE tenant_id = ? AND engram_id IN doomed) +
               (SELECT COUNT(*) FROM engram_transitions WHERE tenant_id = ?
                  AND (engram_id IN doomed OR successor_engram_id IN doomed))""",
        (_engram_ids_param(doomed), *(tenant_id for _ in range(7))),
    ).fetchone()
    if count is None or not isinstance(count[0], int):
        _invalid()
    return doomed, int(count[0])


def _direct_doomed(
    cursor: sqlite3.Cursor, *, tenant_id: str, source_id: str, limit: int
) -> frozenset[str]:
    rows = cursor.execute(
        """WITH source_cells AS (SELECT id FROM cells WHERE tenant_id = ? AND source_id = ?),
           affected_edges AS (
             SELECT edge_id FROM cell_edges WHERE tenant_id = ? AND (
               source_cell_id IN (SELECT id FROM source_cells) OR target_cell_id IN (SELECT id FROM source_cells)
             ) UNION SELECT edge_id FROM cell_edge_revisions WHERE tenant_id = ? AND (
               source_cell_id IN (SELECT id FROM source_cells) OR target_cell_id IN (SELECT id FROM source_cells)
               OR EXISTS (SELECT 1 FROM json_each(evidence_refs) AS evidence WHERE json_extract(evidence.value, '$.kind') = 'brain_cell' AND json_extract(evidence.value, '$.id') IN (SELECT id FROM source_cells))
               OR (json_extract(review, '$.review_ref.kind') = 'brain_cell' AND json_extract(review, '$.review_ref.id') IN (SELECT id FROM source_cells))
             )
           ) SELECT DISTINCT engram_id FROM engram_dependencies
           WHERE tenant_id = ? AND ((dependency_kind = 'brain_cell' AND source_id = ?)
             OR (dependency_kind = 'cell_edge_revision' AND dependency_id IN (SELECT edge_id FROM affected_edges)))
           ORDER BY engram_id LIMIT ?""",
        (tenant_id, source_id, tenant_id, tenant_id, tenant_id, source_id, limit + 1),
    ).fetchall()
    canonical = cursor.execute(
        """WITH source_cells AS (SELECT id FROM cells WHERE tenant_id = ? AND source_id = ?),
           affected_edges AS (
             SELECT edge_id FROM cell_edges WHERE tenant_id = ? AND (source_cell_id IN (SELECT id FROM source_cells) OR target_cell_id IN (SELECT id FROM source_cells))
             UNION SELECT edge_id FROM cell_edge_revisions WHERE tenant_id = ? AND (source_cell_id IN (SELECT id FROM source_cells) OR target_cell_id IN (SELECT id FROM source_cells)
               OR EXISTS (SELECT 1 FROM json_each(evidence_refs) AS evidence WHERE json_extract(evidence.value, '$.kind') = 'brain_cell' AND json_extract(evidence.value, '$.id') IN (SELECT id FROM source_cells))
               OR (json_extract(review, '$.review_ref.kind') = 'brain_cell' AND json_extract(review, '$.review_ref.id') IN (SELECT id FROM source_cells)))
           ) SELECT DISTINCT revision.engram_id FROM engram_revisions AS revision
           WHERE revision.tenant_id = ? AND (EXISTS (
             SELECT 1 FROM json_each(revision.provenance, '$[0].dependencies') AS dependency WHERE json_extract(dependency.value, '$.source_id') = ?
           ) OR EXISTS (SELECT 1 FROM engram_evidence AS evidence WHERE evidence.tenant_id = revision.tenant_id AND evidence.engram_id = revision.engram_id AND evidence.revision = revision.revision
             AND json_extract(evidence.reference_json, '$.kind') = 'cell_edge_revision' AND json_extract(evidence.reference_json, '$.edge_id') IN (SELECT edge_id FROM affected_edges)))
            ORDER BY revision.engram_id LIMIT ?""",
        (tenant_id, source_id, tenant_id, tenant_id, tenant_id, source_id, limit + 1),
    ).fetchall()
    if any(not isinstance(row[0], str) for row in (*rows, *canonical)):
        _invalid()
    identifiers = frozenset(str(row[0]) for row in (*rows, *canonical))
    if len(rows) > limit or len(canonical) > limit or len(identifiers) > limit:
        _over_bound()
    return identifiers


def _predecessor_closure(
    cursor: sqlite3.Cursor, *, tenant_id: str, seed: frozenset[str], limit: int
) -> frozenset[str]:
    doomed = set(seed)
    frontier = set(seed)
    while frontier:
        remaining = limit - len(doomed)
        rows = cursor.execute(
            """SELECT transition.engram_id, transition.successor_engram_id, transition.revision,
                      transition.expected_revision, transition.previous_lifecycle,
                      transition.previous_eligibility, transition.lifecycle, transition.eligibility,
                      transition.transition, transition.request_digest,
                      predecessor.aggregate_revision, predecessor.lifecycle AS aggregate_lifecycle,
                      predecessor.eligibility AS aggregate_eligibility,
                      replay.engram_id AS replay_engram_id, replay.revision AS replay_revision,
                      replay.request_digest AS replay_request_digest
               FROM engram_transitions AS transition
               JOIN engrams AS predecessor ON predecessor.tenant_id = transition.tenant_id
                 AND predecessor.engram_id = transition.engram_id
                LEFT JOIN engram_replays AS replay ON replay.tenant_id = transition.tenant_id
                  AND replay.operation_id = transition.operation_id
                  AND replay.owner_user_id = predecessor.owner_user_id
                  AND replay.project_id = predecessor.project_id
                  AND replay.engram_id = transition.successor_engram_id
               WHERE transition.tenant_id = ?
                AND transition.successor_engram_id IN (SELECT value FROM json_each(?))
                ORDER BY transition.engram_id LIMIT ?""",
            (tenant_id, _engram_ids_param(frontier), _materialization_limit(remaining)),
        ).fetchall()
        if len(rows) > remaining:
            _over_bound()
        next_frontier: set[str] = set()
        for row in rows:
            predecessor = row["engram_id"]
            successor = row["successor_engram_id"]
            if not isinstance(predecessor, str) or not isinstance(successor, str):
                _invalid()
            _validate_predecessor_transition(row, successor_ids=frontier)
            next_frontier.add(predecessor)
        next_frontier -= doomed
        doomed.update(next_frontier)
        if len(doomed) > limit:
            _over_bound()
        frontier = next_frontier
    return frozenset(doomed)


def _reconcile_record(
    cursor: sqlite3.Cursor, *, tenant_id: str, record: sqlite3.Row, limit: int
) -> None:
    engram_id, project_id, revision, provenance = record
    if not isinstance(engram_id, str) or not isinstance(revision, int):
        _invalid()
    links = cursor.execute(
        """SELECT cell_id FROM engram_links WHERE tenant_id = ? AND engram_id = ? AND revision = ?
           ORDER BY cell_id LIMIT ?""",
        (tenant_id, engram_id, revision, _materialization_limit(limit)),
    ).fetchall()
    evidence = cursor.execute(
        """SELECT reference_json FROM engram_evidence WHERE tenant_id = ? AND engram_id = ? AND revision = ?
           ORDER BY ordinal LIMIT ?""",
        (tenant_id, engram_id, revision, _materialization_limit(limit)),
    ).fetchall()
    index_rows = cursor.execute(
        """SELECT project_id, dependency_kind, dependency_id, source_id, source_revision_id,
                  source_content_hash, source_manifest_hash, edge_revision_id, content_hash,
                  source_cell_id, target_cell_id
           FROM engram_dependencies WHERE tenant_id = ? AND engram_id = ? AND revision = ?
           ORDER BY dependency_kind, dependency_id LIMIT ?""",
        (tenant_id, engram_id, revision, limit + 1),
    ).fetchall()
    if (
        len(links) > limit
        or len(evidence) > limit
        or len(index_rows) > limit
        or any(not isinstance(row[0], str) for row in links)
    ):
        _invalid()
    try:
        canonical = parse_canonical_dependencies(
            provenance_value=_decode_evidence(provenance),
            links=tuple(str(row[0]) for row in links),
            evidence_values=tuple(_decode_evidence(row[0]) for row in evidence),
        )
        endpoints = _edge_endpoints(cursor, tenant_id=tenant_id, canonical=canonical)
        validate_canonical_dependency_closure(canonical, edge_endpoints=endpoints)
        expected = canonical_index_rows(canonical, edge_endpoints=endpoints)
    except ValueError:
        _invalid()
    if len(expected) > limit:
        _over_bound()
    actual = tuple(dict(row) for row in index_rows)
    if not index_rows_match(project_id=project_id, expected=expected, rows=actual):
        _invalid()


def _edge_endpoints(
    cursor: sqlite3.Cursor, *, tenant_id: str, canonical: CanonicalEngramDependencies
) -> dict[tuple[str, str, str], EdgeEndpoints]:
    endpoints: dict[tuple[str, str, str], EdgeEndpoints] = {}
    for reference in canonical.edge_references:
        key = edge_receipt_key(reference)
        rows = cursor.execute(
            """SELECT source_cell_id, target_cell_id FROM cell_edge_revisions
               WHERE tenant_id = ? AND edge_id = ? AND revision_id = ? AND content_hash = ?
               LIMIT 2""",
            (tenant_id, *key),
        ).fetchall()
        row = rows[0] if len(rows) == 1 else None
        if (
            row is None
            or not isinstance(row[0], str)
            or not isinstance(row[1], str)
            or key in endpoints
        ):
            _invalid()
        endpoints[key] = row[0], row[1]
    return endpoints


def _decode_evidence(value: object) -> object:
    if not isinstance(value, str):
        _invalid()
    try:
        return json_loads(value)
    except ValueError:
        _invalid()


def _validate_predecessor_transition(row: sqlite3.Row, *, successor_ids: set[str]) -> None:
    revision = row["revision"]
    expected_revision = row["expected_revision"]
    aggregate_revision = row["aggregate_revision"]
    successor = row["successor_engram_id"]
    if (
        not isinstance(revision, int)
        or not isinstance(expected_revision, int)
        or not isinstance(aggregate_revision, int)
        or not isinstance(successor, str)
        or successor not in successor_ids
        or revision != expected_revision + 1
        or aggregate_revision != revision
        or row["transition"] != "supersede"
        or row["previous_lifecycle"] != "active"
        or row["previous_eligibility"] != "provisional"
        or row["lifecycle"] != "superseded"
        or row["eligibility"] != "provisional"
        or row["aggregate_lifecycle"] != "superseded"
        or row["aggregate_eligibility"] != "provisional"
        or row["replay_engram_id"] != successor
        or row["replay_revision"] != 1
        or row["replay_request_digest"] != row["request_digest"]
    ):
        _invalid()


def _invalid() -> NoReturn:
    raise SourceLifecycleStateError(message="Engram purge dependency reconciliation is invalid")


def _engram_ids_param(engram_ids: set[str] | frozenset[str]) -> str:
    return json.dumps(sorted(engram_ids), separators=(",", ":"))


def _materialization_limit(remaining_capacity: int) -> int:
    return max(remaining_capacity, 0) + 1


def _over_bound() -> NoReturn:
    raise BrainValidationError(message="Source purge exceeds the configured dependency bound")


__all__ = ("inventory_reconciled_engram_dependencies",)
