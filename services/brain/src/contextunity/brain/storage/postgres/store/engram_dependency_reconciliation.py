"""PostgreSQL reconciliation of typed Engram reverse dependencies before source purge."""

from __future__ import annotations

from collections.abc import Mapping
from typing import NoReturn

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

from .helpers import PgConnection, fetch_all


async def inventory_reconciled_engram_dependencies(
    conn: PgConnection, *, tenant_id: str, source_id: str, max_dependency_rows: int
) -> tuple[frozenset[str], int]:
    """Return a verified predecessor closure and its exact ledger-inclusive deletion count."""
    direct = await _direct_doomed(
        conn, tenant_id=tenant_id, source_id=source_id, limit=max_dependency_rows
    )
    doomed = await _predecessor_closure(
        conn, tenant_id=tenant_id, seed=direct, limit=max_dependency_rows
    )
    if not doomed:
        return doomed, 0
    records = await fetch_all(
        conn,
        """SELECT engram.engram_id::text AS engram_id, engram.project_id, revision.revision,
                  revision.provenance
           FROM engrams AS engram
           JOIN engram_revisions AS revision ON revision.tenant_id = engram.tenant_id
             AND revision.engram_id = engram.engram_id
           WHERE engram.tenant_id = %(tenant_id)s AND engram.engram_id = ANY(%(engram_ids)s::uuid[])
           ORDER BY engram.engram_id, revision.revision LIMIT %(limit)s""",
        {
            "tenant_id": tenant_id,
            "engram_ids": sorted(doomed),
            "limit": _materialization_limit(max_dependency_rows),
        },
    )
    if len(records) > max_dependency_rows:
        _over_bound()
    if len(records) != len(doomed):
        _invalid()
    for record in records:
        await _reconcile_record(conn, tenant_id=tenant_id, record=record, limit=max_dependency_rows)
    inventory = await fetch_all(
        conn,
        """SELECT
          (SELECT COUNT(*)::integer FROM engrams WHERE tenant_id = %(tenant_id)s AND engram_id = ANY(%(engram_ids)s::uuid[])) +
          (SELECT COUNT(*)::integer FROM engram_revisions WHERE tenant_id = %(tenant_id)s AND engram_id = ANY(%(engram_ids)s::uuid[])) +
          (SELECT COUNT(*)::integer FROM engram_links WHERE tenant_id = %(tenant_id)s AND engram_id = ANY(%(engram_ids)s::uuid[])) +
          (SELECT COUNT(*)::integer FROM engram_evidence WHERE tenant_id = %(tenant_id)s AND engram_id = ANY(%(engram_ids)s::uuid[])) +
           (SELECT COUNT(*)::integer FROM engram_dependencies WHERE tenant_id = %(tenant_id)s AND engram_id = ANY(%(engram_ids)s::uuid[])) +
           (SELECT COUNT(*)::integer FROM engram_replays WHERE tenant_id = %(tenant_id)s AND engram_id = ANY(%(engram_ids)s::uuid[])) +
           (SELECT COUNT(*)::integer FROM engram_transitions
             WHERE tenant_id = %(tenant_id)s
               AND (engram_id = ANY(%(engram_ids)s::uuid[])
                    OR successor_engram_id = ANY(%(engram_ids)s::uuid[]))) AS dependency_count""",
        {"tenant_id": tenant_id, "engram_ids": sorted(doomed)},
    )
    count = inventory[0].get("dependency_count") if len(inventory) == 1 else None
    if not isinstance(count, int):
        _invalid()
    return doomed, count


async def _direct_doomed(
    conn: PgConnection, *, tenant_id: str, source_id: str, limit: int
) -> frozenset[str]:
    params = {"tenant_id": tenant_id, "source_id": source_id, "limit": limit + 1}
    typed = await fetch_all(
        conn,
        """WITH source_cells AS (SELECT id FROM cells WHERE tenant_id = %(tenant_id)s AND source_id = %(source_id)s),
           affected_edges AS (
             SELECT edge_id FROM cell_edges WHERE tenant_id = %(tenant_id)s AND (source_cell_id IN (SELECT id FROM source_cells) OR target_cell_id IN (SELECT id FROM source_cells))
             UNION SELECT edge_id FROM cell_edge_revisions WHERE tenant_id = %(tenant_id)s AND (source_cell_id IN (SELECT id FROM source_cells) OR target_cell_id IN (SELECT id FROM source_cells)
               OR EXISTS (SELECT 1 FROM jsonb_array_elements(evidence_refs) AS evidence WHERE evidence->>'kind' = 'brain_cell' AND evidence->>'id' IN (SELECT id FROM source_cells))
               OR (review->'review_ref'->>'kind' = 'brain_cell' AND review->'review_ref'->>'id' IN (SELECT id FROM source_cells)))
           ) SELECT DISTINCT engram_id::text AS engram_id FROM engram_dependencies
           WHERE tenant_id = %(tenant_id)s AND ((dependency_kind = 'brain_cell' AND source_id = %(source_id)s)
             OR (dependency_kind = 'cell_edge_revision' AND dependency_id IN (SELECT edge_id::text FROM affected_edges)))
           ORDER BY engram_id LIMIT %(limit)s""",
        params,
    )
    canonical = await fetch_all(
        conn,
        """WITH source_cells AS (SELECT id FROM cells WHERE tenant_id = %(tenant_id)s AND source_id = %(source_id)s),
           affected_edges AS (
             SELECT edge_id FROM cell_edges WHERE tenant_id = %(tenant_id)s AND (source_cell_id IN (SELECT id FROM source_cells) OR target_cell_id IN (SELECT id FROM source_cells))
             UNION SELECT edge_id FROM cell_edge_revisions WHERE tenant_id = %(tenant_id)s AND (source_cell_id IN (SELECT id FROM source_cells) OR target_cell_id IN (SELECT id FROM source_cells)
               OR EXISTS (SELECT 1 FROM jsonb_array_elements(evidence_refs) AS evidence WHERE evidence->>'kind' = 'brain_cell' AND evidence->>'id' IN (SELECT id FROM source_cells))
               OR (review->'review_ref'->>'kind' = 'brain_cell' AND review->'review_ref'->>'id' IN (SELECT id FROM source_cells)))
           ) SELECT DISTINCT revision.engram_id::text AS engram_id FROM engram_revisions AS revision
           WHERE revision.tenant_id = %(tenant_id)s AND (revision.provenance @> jsonb_build_array(
              jsonb_build_object('dependencies', jsonb_build_array(
               jsonb_build_object('source_id', %(source_id)s::text)
              ))
            ) OR EXISTS (SELECT 1 FROM engram_evidence AS evidence WHERE evidence.tenant_id = revision.tenant_id AND evidence.engram_id = revision.engram_id AND evidence.revision = revision.revision
              AND evidence.reference_json->>'kind' = 'cell_edge_revision' AND evidence.reference_json->>'edge_id' IN (SELECT edge_id::text FROM affected_edges)))
           ORDER BY engram_id LIMIT %(limit)s""",
        params,
    )
    if any(not isinstance(row.get("engram_id"), str) for row in (*typed, *canonical)):
        _invalid()
    identifiers = frozenset(str(row["engram_id"]) for row in (*typed, *canonical))
    if len(typed) > limit or len(canonical) > limit or len(identifiers) > limit:
        _over_bound()
    return identifiers


async def _predecessor_closure(
    conn: PgConnection, *, tenant_id: str, seed: frozenset[str], limit: int
) -> frozenset[str]:
    doomed = set(seed)
    frontier = set(seed)
    while frontier:
        remaining = limit - len(doomed)
        rows = await fetch_all(
            conn,
            """SELECT transition.engram_id::text AS engram_id,
                      transition.successor_engram_id::text AS successor_engram_id,
                      transition.revision, transition.expected_revision,
                      transition.previous_lifecycle, transition.previous_eligibility,
                      transition.lifecycle, transition.eligibility, transition.transition,
                      transition.request_digest, predecessor.aggregate_revision,
                      predecessor.lifecycle AS aggregate_lifecycle,
                      predecessor.eligibility AS aggregate_eligibility,
                      replay.engram_id::text AS replay_engram_id,
                      replay.revision AS replay_revision,
                      replay.request_digest AS replay_request_digest
               FROM engram_transitions AS transition
               JOIN engrams AS predecessor ON predecessor.tenant_id = transition.tenant_id
                 AND predecessor.engram_id = transition.engram_id
                LEFT JOIN engram_replays AS replay ON replay.tenant_id = transition.tenant_id
                  AND replay.operation_id = transition.operation_id
                  AND replay.owner_user_id = predecessor.owner_user_id
                  AND replay.project_id = predecessor.project_id
                  AND replay.engram_id = transition.successor_engram_id
               WHERE transition.tenant_id = %(tenant_id)s
                 AND transition.successor_engram_id = ANY(%(successor_ids)s::uuid[])
               ORDER BY transition.engram_id LIMIT %(limit)s""",
            {
                "tenant_id": tenant_id,
                "successor_ids": sorted(frontier),
                "limit": _materialization_limit(remaining),
            },
        )
        if len(rows) > remaining:
            _over_bound()
        next_frontier: set[str] = set()
        for row in rows:
            predecessor = row.get("engram_id")
            successor = row.get("successor_engram_id")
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


async def _reconcile_record(
    conn: PgConnection, *, tenant_id: str, record: Mapping[str, object], limit: int
) -> None:
    engram_id = record.get("engram_id")
    revision = record.get("revision")
    if not isinstance(engram_id, str) or not isinstance(revision, int):
        _invalid()
    params = {"tenant_id": tenant_id, "engram_id": engram_id, "revision": revision}
    links = await fetch_all(
        conn,
        """SELECT cell_id FROM engram_links WHERE tenant_id = %(tenant_id)s
           AND engram_id::text = %(engram_id)s AND revision = %(revision)s
           ORDER BY cell_id LIMIT %(limit)s""",
        {**params, "limit": _materialization_limit(limit)},
    )
    evidence = await fetch_all(
        conn,
        """SELECT reference_json FROM engram_evidence WHERE tenant_id = %(tenant_id)s
           AND engram_id::text = %(engram_id)s AND revision = %(revision)s
           ORDER BY ordinal LIMIT %(limit)s""",
        {**params, "limit": _materialization_limit(limit)},
    )
    index_rows = await fetch_all(
        conn,
        """SELECT project_id, dependency_kind, dependency_id, source_id, source_revision_id,
                  source_content_hash, source_manifest_hash, edge_revision_id, content_hash,
                  source_cell_id, target_cell_id FROM engram_dependencies
           WHERE tenant_id = %(tenant_id)s AND engram_id::text = %(engram_id)s AND revision = %(revision)s
           ORDER BY dependency_kind, dependency_id LIMIT %(limit)s""",
        {**params, "limit": limit + 1},
    )
    if len(links) > limit or len(evidence) > limit or len(index_rows) > limit:
        _invalid()
    link_ids = tuple(row.get("cell_id") for row in links)
    if any(not isinstance(cell_id, str) for cell_id in link_ids):
        _invalid()
    try:
        canonical = parse_canonical_dependencies(
            provenance_value=record.get("provenance"),
            links=tuple(str(cell_id) for cell_id in link_ids),
            evidence_values=tuple(row.get("reference_json") for row in evidence),
        )
        endpoints = await _edge_endpoints(conn, tenant_id=tenant_id, canonical=canonical)
        validate_canonical_dependency_closure(canonical, edge_endpoints=endpoints)
        expected = canonical_index_rows(canonical, edge_endpoints=endpoints)
    except ValueError:
        _invalid()
    if len(expected) > limit:
        _over_bound()
    if not index_rows_match(
        project_id=record.get("project_id"), expected=expected, rows=index_rows
    ):
        _invalid()


async def _edge_endpoints(
    conn: PgConnection, *, tenant_id: str, canonical: CanonicalEngramDependencies
) -> dict[tuple[str, str, str], EdgeEndpoints]:
    endpoints: dict[tuple[str, str, str], EdgeEndpoints] = {}
    for reference in canonical.edge_references:
        key = edge_receipt_key(reference)
        rows = await fetch_all(
            conn,
            """SELECT source_cell_id::text AS source_cell_id, target_cell_id::text AS target_cell_id
               FROM cell_edge_revisions WHERE tenant_id = %(tenant_id)s AND edge_id::text = %(edge_id)s
                 AND revision_id::text = %(revision_id)s AND content_hash = %(content_hash)s
               LIMIT 2""",
            {
                "tenant_id": tenant_id,
                "edge_id": key[0],
                "revision_id": key[1],
                "content_hash": key[2],
            },
        )
        source = rows[0].get("source_cell_id") if len(rows) == 1 else None
        target = rows[0].get("target_cell_id") if len(rows) == 1 else None
        if not isinstance(source, str) or not isinstance(target, str) or key in endpoints:
            _invalid()
        endpoints[key] = source, target
    return endpoints


def _validate_predecessor_transition(row: Mapping[str, object], *, successor_ids: set[str]) -> None:
    revision = row.get("revision")
    expected_revision = row.get("expected_revision")
    aggregate_revision = row.get("aggregate_revision")
    successor = row.get("successor_engram_id")
    if (
        not isinstance(revision, int)
        or not isinstance(expected_revision, int)
        or not isinstance(aggregate_revision, int)
        or not isinstance(successor, str)
        or successor not in successor_ids
        or revision != expected_revision + 1
        or aggregate_revision != revision
        or row.get("transition") != "supersede"
        or row.get("previous_lifecycle") != "active"
        or row.get("previous_eligibility") != "provisional"
        or row.get("lifecycle") != "superseded"
        or row.get("eligibility") != "provisional"
        or row.get("aggregate_lifecycle") != "superseded"
        or row.get("aggregate_eligibility") != "provisional"
        or row.get("replay_engram_id") != successor
        or row.get("replay_revision") != 1
        or row.get("replay_request_digest") != row.get("request_digest")
    ):
        _invalid()


def _invalid() -> NoReturn:
    raise SourceLifecycleStateError(message="Engram purge dependency reconciliation is invalid")


def _materialization_limit(remaining_capacity: int) -> int:
    return max(remaining_capacity, 0) + 1


def _over_bound() -> NoReturn:
    raise BrainValidationError(message="Source purge exceeds the configured dependency bound")


__all__ = ("inventory_reconciled_engram_dependencies",)
