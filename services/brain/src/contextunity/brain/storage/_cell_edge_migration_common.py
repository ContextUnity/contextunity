"""Shared deterministic CellEdge migration reconciliation."""

from __future__ import annotations

import hashlib
import json
import math
import sqlite3
from collections import Counter
from collections.abc import Iterable, Mapping
from dataclasses import asdict, dataclass
from pathlib import Path
from uuid import UUID, uuid5

from contextunity.core.cell_edges import (
    CellEdgeReviewInput,
    CellEdgeRevisionContent,
    CellRelation,
    cell_edge_revision_content_hash,
)
from contextunity.core.search_cells import validate_ltree_scope_path, validate_source_type
from contextunity.core.types import JsonDict

_NAMESPACE = uuid5(
    UUID("6ba7b811-9dad-11d1-80b4-00c04fd430c8"), "contextunity.celledge.migration/v1"
)
EMPTY_REVIEW: JsonDict = {"review_state": "not_required"}
_MAX_REPORT_ROWS = 1_000


def postgres_cell_edge_rls_targets() -> tuple[tuple[str, str], ...]:
    """Return table and policy identifiers for the offline cutover's RLS DDL."""
    return tuple(
        (table, f"{table}_tenant_isolation")
        for table in ("cell_edges", "cell_edge_revisions", "cell_edge_commands")
    )


@dataclass(frozen=True)
class LegacyCellEdge:
    tenant_id: str
    source_id: str
    target_id: str
    relation: str
    weight: object
    metadata: object


@dataclass(frozen=True)
class CanonicalCellEdge:
    tenant_id: str
    edge_id: UUID
    revision_id: UUID
    source_cell_id: UUID
    target_cell_id: UUID
    relation: CellRelation
    weight: float
    content_hash: str


@dataclass(frozen=True)
class MigrationDecision:
    row_digest: str
    disposition: str
    reason: str | None
    canonical: CanonicalCellEdge | None


def _canonical_json(value: object) -> bytes:
    return json.dumps(value, sort_keys=True, separators=(",", ":"), ensure_ascii=True).encode(
        "utf-8"
    )


def legacy_row_digest(row: LegacyCellEdge) -> str:
    return hashlib.sha256(_canonical_json(asdict(row))).hexdigest()


def parse_uuid(value: str) -> UUID | None:
    try:
        return UUID(value)
    except (TypeError, ValueError):
        return None


def eligible_endpoint_cell(row: Mapping[str, object] | sqlite3.Row) -> UUID | None:
    raw_id = row["id"]
    scope_path = row["scope_path"]
    source_type = row["source_type"]
    cell_id = parse_uuid(raw_id) if isinstance(raw_id, str) else None
    if (
        cell_id is None
        or str(cell_id) != raw_id
        or not isinstance(scope_path, str)
        or not 1 <= len(scope_path) <= 512
        or not isinstance(source_type, str)
    ):
        return None
    try:
        validate_ltree_scope_path(scope_path)
        validate_source_type(source_type)
    except ValueError:
        return None
    return cell_id


def _resolve_endpoint(
    *,
    tenant_id: str,
    raw_id: str,
    canonical_cells: set[tuple[str, UUID]],
    aliases: Mapping[tuple[str, str], tuple[UUID, ...]],
) -> tuple[UUID | None, str | None]:
    direct = parse_uuid(raw_id)
    if direct is not None and (tenant_id, direct) in canonical_cells:
        return direct, None
    candidates = tuple(
        cell_id
        for cell_id in aliases.get((tenant_id, raw_id), ())
        if (tenant_id, cell_id) in canonical_cells
    )
    if len(candidates) == 1:
        return candidates[0], None
    if len(candidates) > 1:
        return None, "ambiguous"
    return None, "orphaned"


def reconcile_legacy_edges(
    rows: Iterable[LegacyCellEdge],
    *,
    canonical_cells: set[tuple[str, UUID]],
    aliases: Mapping[tuple[str, str], tuple[UUID, ...]],
) -> tuple[MigrationDecision, ...]:
    """Classify every legacy row without inventing cells, relations, or evidence."""
    decisions: list[MigrationDecision] = []
    for row in rows:
        digest = legacy_row_digest(row)
        try:
            relation = CellRelation(row.relation)
        except ValueError:
            decisions.append(MigrationDecision(digest, "rejected_invalid", "relation", None))
            continue
        if isinstance(row.weight, (int, float, str)) and not isinstance(row.weight, bool):
            try:
                weight = float(row.weight)
            except ValueError:
                weight = float("nan")
        else:
            weight = float("nan")
        if not math.isfinite(weight) or not 0.0 <= weight <= 1.0:
            decisions.append(MigrationDecision(digest, "rejected_invalid", "weight", None))
            continue
        if row.metadata not in (None, {}, "{}"):
            decisions.append(MigrationDecision(digest, "rejected_invalid", "state", None))
            continue
        if relation is CellRelation.OPPOSES:
            decisions.append(
                MigrationDecision(digest, "rejected_invalid", "opposes_requires_evidence", None)
            )
            continue
        source, source_error = _resolve_endpoint(
            tenant_id=row.tenant_id,
            raw_id=row.source_id,
            canonical_cells=canonical_cells,
            aliases=aliases,
        )
        target, target_error = _resolve_endpoint(
            tenant_id=row.tenant_id,
            raw_id=row.target_id,
            canonical_cells=canonical_cells,
            aliases=aliases,
        )
        if source_error == "ambiguous" or target_error == "ambiguous":
            decisions.append(MigrationDecision(digest, "rejected_ambiguous", "endpoint", None))
            continue
        if source is None or target is None:
            decisions.append(MigrationDecision(digest, "rejected_orphaned", "endpoint", None))
            continue
        content = CellEdgeRevisionContent(
            source_cell_id=source,
            target_cell_id=target,
            relation=relation,
            weight=weight,
            evidence_refs=(),
            review=CellEdgeReviewInput(review_state="not_required"),
            origin="migration",
        )
        content_hash = cell_edge_revision_content_hash(content)
        edge_id = uuid5(_NAMESPACE, f"{row.tenant_id}:{content_hash}")
        revision_id = uuid5(_NAMESPACE, f"{edge_id}:1")
        decisions.append(
            MigrationDecision(
                digest,
                "canonicalized",
                None,
                CanonicalCellEdge(
                    tenant_id=row.tenant_id,
                    edge_id=edge_id,
                    revision_id=revision_id,
                    source_cell_id=source,
                    target_cell_id=target,
                    relation=relation,
                    weight=weight,
                    content_hash=content_hash,
                ),
            )
        )
    identities: dict[tuple[str, UUID, UUID, CellRelation], CanonicalCellEdge] = {}
    reconciled: list[MigrationDecision] = []
    for decision in decisions:
        edge = decision.canonical
        if edge is None:
            reconciled.append(decision)
            continue
        identity = (edge.tenant_id, edge.source_cell_id, edge.target_cell_id, edge.relation)
        existing = identities.get(identity)
        if existing is None:
            identities[identity] = edge
            reconciled.append(decision)
        elif existing.content_hash == edge.content_hash:
            reconciled.append(
                MigrationDecision(
                    decision.row_digest,
                    "deduplicated",
                    "logical_identity_duplicate",
                    None,
                )
            )
        else:
            reconciled.append(
                MigrationDecision(
                    decision.row_digest,
                    "rejected_invalid",
                    "logical_identity_collision",
                    None,
                )
            )
    return tuple(reconciled)


def migration_report(decisions: Iterable[MigrationDecision]) -> dict[str, object]:
    items = tuple(decisions)
    counts = Counter(item.disposition for item in items)
    total = len(items)
    canonicalized = counts["canonicalized"]
    deduplicated = counts["deduplicated"]
    rejected_ambiguous = counts["rejected_ambiguous"]
    rejected_orphaned = counts["rejected_orphaned"]
    rejected_invalid = counts["rejected_invalid"]
    if (
        total
        != canonicalized + deduplicated + rejected_ambiguous + rejected_orphaned + rejected_invalid
    ):
        raise RuntimeError("legacy CellEdge reconciliation count mismatch")
    noncanonical = total - canonicalized
    return {
        "schema": "contextunity.celledge-migration-report/v1",
        "total": total,
        "canonicalized": canonicalized,
        "deduplicated": deduplicated,
        "rejected_ambiguous": rejected_ambiguous,
        "rejected_orphaned": rejected_orphaned,
        "rejected_invalid": rejected_invalid,
        "rows": [
            {"digest": item.row_digest, "disposition": item.disposition, "reason": item.reason}
            for item in sorted(items, key=lambda item: item.row_digest)
            if item.disposition != "canonicalized"
        ][:_MAX_REPORT_ROWS],
        "truncated_rejections": max(0, noncanonical - _MAX_REPORT_ROWS),
    }


def write_json_artifact(path: Path, value: object) -> None:
    if path.exists():
        raise FileExistsError(f"refusing to overwrite existing migration artifact: {path}")
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(_canonical_json(value) + b"\n")


def metadata_value(value: object) -> object:
    if isinstance(value, str):
        return json.loads(value) if value else None
    return value
