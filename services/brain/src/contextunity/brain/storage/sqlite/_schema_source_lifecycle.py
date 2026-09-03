"""SQLite v1 source-lifecycle schema facade owner."""

from __future__ import annotations

import sqlite3

from ._schema_catalog_validation import sqlite_v1_catalog_is_canonical

_REQUIRED_TABLES = frozenset(
    {"cell_sources", "cell_source_revisions", "cell_source_revision_cells"}
)
_REQUIRED_CELL_COLUMNS = frozenset({"source_id", "source_revision_id", "source_record_key"})
_REQUIRED_TRIGGERS = frozenset(
    {
        "cells_source_managed_immutable_guard",
        "cell_source_revision_cells_provenance_insert_guard",
        "cell_source_revisions_no_update",
        "cell_source_revisions_no_delete",
        "cell_source_revision_cells_no_update",
        "cell_source_revision_cells_no_delete",
    }
)
_REQUIRED_GRAPH_TABLES = frozenset(
    {
        "graph_enrichment_jobs",
        "graph_enrichment_batches",
        "graph_enrichment_batch_cells",
        "graph_enrichment_batch_edges",
        "graph_enrichment_heads",
    }
)
_REQUIRED_GRAPH_OBJECTS = frozenset(
    {
        "idx_graph_enrichment_jobs_claim",
        "idx_graph_enrichment_batches_source",
        "idx_graph_enrichment_batch_cells_cell",
        "graph_enrichment_batches_no_update",
        "graph_enrichment_batch_cells_no_update",
        "graph_enrichment_batch_edges_no_update",
    }
)
_RESERVED_LIFECYCLE_NAMES = frozenset(
    {
        *_REQUIRED_TABLES,
        *_REQUIRED_TRIGGERS,
        *_REQUIRED_GRAPH_TABLES,
        *_REQUIRED_GRAPH_OBJECTS,
        "idx_cell_sources_lookup",
        "idx_cell_source_revisions_source",
        "idx_cell_source_revision_cells_source",
    }
)


def ensure_cell_source_lifecycle_cells(db: sqlite3.Connection) -> None:
    """Verify the v1 source-lifecycle contract without modifying an existing DB."""
    _validate_v1_source_lifecycle_cells(db, vector_dim=None)


def validate_existing_v1_source_lifecycle_cells(
    db: sqlite3.Connection,
    *,
    vector_dim: int,
) -> None:
    """Verify an existing v1 catalog matches the configured vector dimension."""
    _validate_v1_source_lifecycle_cells(db, vector_dim=vector_dim)


def _validate_v1_source_lifecycle_cells(
    db: sqlite3.Connection,
    *,
    vector_dim: int | None,
) -> None:
    """Verify the v1 source-lifecycle contract without modifying the database."""
    tables = {
        str(row[0])
        for row in db.execute("SELECT name FROM sqlite_master WHERE type = 'table'").fetchall()
    }
    object_names = {
        str(row[0])
        for row in db.execute(
            "SELECT name FROM sqlite_master WHERE type IN ('table', 'index', 'trigger', 'view')"
        ).fetchall()
    }
    if "cells" not in tables:
        if _RESERVED_LIFECYCLE_NAMES & object_names:
            raise sqlite3.IntegrityError(
                "SQLite Brain schema requires the v1 source lifecycle baseline"
            )
        return
    columns = {str(row[1]) for row in db.execute("PRAGMA table_info(cells)").fetchall()}
    if not (_REQUIRED_TABLES <= tables and _REQUIRED_CELL_COLUMNS <= columns):
        raise sqlite3.IntegrityError(
            "SQLite Brain schema requires the v1 source lifecycle baseline"
        )
    triggers = {
        str(row[0])
        for row in db.execute("SELECT name FROM sqlite_master WHERE type = 'trigger'").fetchall()
    }
    try:
        foreign_key_violation = db.execute("PRAGMA foreign_key_check").fetchone() is not None
    except sqlite3.DatabaseError as exc:
        raise sqlite3.IntegrityError(
            "SQLite Brain schema violates the v1 source lifecycle guards"
        ) from exc
    if not _REQUIRED_TRIGGERS <= triggers or foreign_key_violation:
        raise sqlite3.IntegrityError("SQLite Brain schema violates the v1 source lifecycle guards")
    graph_columns = {
        str(row[1]) for row in db.execute("PRAGMA table_info(graph_enrichment_jobs)").fetchall()
    }
    graph_objects = {
        str(row[0])
        for row in db.execute(
            "SELECT name FROM sqlite_master WHERE type IN ('index', 'trigger')"
        ).fetchall()
    }
    required_job_columns = {"state", "lease_epoch", "claimant_id", "lease_expires_at", "error_code"}
    if not (
        _REQUIRED_GRAPH_TABLES <= tables
        and _REQUIRED_GRAPH_OBJECTS <= graph_objects
        and required_job_columns <= graph_columns
    ):
        raise sqlite3.IntegrityError("SQLite Brain schema violates the v1 graph-enrichment guards")
    if not sqlite_v1_catalog_is_canonical(db, vector_dim=vector_dim):
        raise sqlite3.IntegrityError("SQLite Brain schema violates the complete v1 catalog")


def reject_legacy_documentation_for_clean_start(db: sqlite3.Connection) -> None:
    """Reject documentation inventory that cannot be part of a clean v1 baseline."""
    tables = {
        str(row[0])
        for row in db.execute("SELECT name FROM sqlite_master WHERE type = 'table'").fetchall()
    }
    marker = (
        db.execute(
            "SELECT value FROM schema_meta WHERE key = 'canonical_document_clean_start'"
        ).fetchone()
        if "schema_meta" in tables
        else None
    )
    has_canonical_marker = marker is not None and marker[0] == "v1"
    if "cells" in tables and not has_canonical_marker:
        columns = {str(row[1]) for row in db.execute("PRAGMA table_info(cells)").fetchall()}
        predicates = [
            predicate
            for column, predicate in (
                ("tenant_id", "tenant_id = '_doc'"),
                ("cell_kind", "cell_kind = 'documentation'"),
                ("source_type", "source_type IN ('document', 'documentation')"),
            )
            if column in columns
        ]
        if (
            predicates
            and db.execute(
                f"SELECT 1 FROM cells WHERE {' OR '.join(predicates)} LIMIT 1"
            ).fetchone()
        ):
            raise sqlite3.IntegrityError("legacy documentation cells block canonical clean start")
    reserved_names = {
        str(row[0])
        for row in db.execute(
            "SELECT name FROM sqlite_master WHERE type IN ('table', 'view', 'index', 'trigger')"
        ).fetchall()
    }
    if _RESERVED_LIFECYCLE_NAMES & reserved_names:
        try:
            ensure_cell_source_lifecycle_cells(db)
        except sqlite3.IntegrityError as exc:
            raise sqlite3.IntegrityError(
                "legacy source inventory blocks canonical clean start"
            ) from exc


__all__ = (
    "ensure_cell_source_lifecycle_cells",
    "reject_legacy_documentation_for_clean_start",
)
