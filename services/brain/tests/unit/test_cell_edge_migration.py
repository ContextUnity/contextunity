"""Offline CellEdge migration is reconciled before it mutates SQLite state."""

from __future__ import annotations

import json
import sqlite3
from pathlib import Path
from uuid import uuid4

import pytest
from contextunity.core.cell_edges import (
    CellEdgeReviewInput,
    CellEdgeRevisionContent,
    CellRelation,
    cell_edge_revision_content_hash,
)

from contextunity.brain.storage.cell_edge_migration import (
    LegacyCellEdge,
    migrate_sqlite_legacy_cell_edges,
    migration_report,
    reconcile_legacy_edges,
)


def _legacy_db(path: Path) -> tuple[str, str]:
    source, target = str(uuid4()), str(uuid4())
    db = sqlite3.connect(path)
    try:
        db.execute(
            "CREATE TABLE cells (id TEXT PRIMARY KEY, tenant_id TEXT NOT NULL, "
            "scope_path TEXT, source_type TEXT)"
        )
        db.execute("CREATE UNIQUE INDEX cells_tenant_id_uq ON cells (tenant_id, id)")
        db.execute(
            "CREATE TABLE cell_aliases (tenant_id TEXT, alias TEXT, node_id TEXT, PRIMARY KEY (tenant_id, alias))"
        )
        db.execute(
            "CREATE TABLE cell_edges (tenant_id TEXT, source_id TEXT, target_id TEXT, relation TEXT, weight REAL, metadata TEXT, PRIMARY KEY (tenant_id, source_id, target_id, relation))"
        )
        db.execute("CREATE INDEX cell_edges_source_id_idx ON cell_edges (source_id)")
        db.execute(
            "CREATE INDEX cell_edges_source_id_partial_idx ON cell_edges (source_id) "
            "WHERE source_id IS NOT NULL"
        )
        db.execute(
            "CREATE INDEX cell_edges_source_id_expression_idx ON cell_edges (lower(source_id))"
        )
        db.executemany(
            "INSERT INTO cells VALUES (?, 'tenant-a', 'project.migration', 'manual')",
            [(source,), (target,)],
        )
        db.execute(
            "INSERT INTO cell_edges VALUES ('tenant-a', ?, ?, 'SUPPORTS', 0.7, '{}')",
            (source, target),
        )
        db.execute(
            "INSERT INTO cell_edges VALUES ('tenant-a', 'type:missing', ?, 'SUPPORTS', 0.4, '{}')",
            (target,),
        )
        db.execute(
            "INSERT INTO cell_edges VALUES ('tenant-a', ?, ?, 'relates_to', 0.5, '{}')",
            (source, target),
        )
        db.commit()
    finally:
        db.close()
    return source, target


def test_offline_migration_reconciles_rows_and_removes_legacy_table(tmp_path: Path) -> None:
    db_path = tmp_path / "brain.sqlite3"
    backup = tmp_path / "backup.json"
    report_path = tmp_path / "report.json"
    source, target = _legacy_db(db_path)

    report = migrate_sqlite_legacy_cell_edges(
        db_path=db_path, backup_path=backup, report_path=report_path
    )

    assert report["schema"] == "contextunity.celledge-migration-report/v1"
    assert (
        report["total"],
        report["canonicalized"],
        report["rejected_ambiguous"],
        report["rejected_orphaned"],
        report["rejected_invalid"],
        report["truncated_rejections"],
    ) == (3, 1, 0, 1, 1, 0)
    assert {(row["disposition"], row["reason"]) for row in report["rows"]} == {
        ("rejected_orphaned", "endpoint"),
        ("rejected_invalid", "relation"),
    }
    assert json.loads(backup.read_text())["schema"] == "contextunity.celledge-legacy-backup/v1"
    assert json.loads(report_path.read_text()) == report

    db = sqlite3.connect(db_path)
    try:
        columns = {row[1] for row in db.execute("PRAGMA table_info(cell_edges)")}
        assert {"edge_id", "source_cell_id", "target_cell_id", "current_revision_id"} <= columns
        legacy_indexes = {
            row[0]
            for row in db.execute(
                "SELECT name FROM sqlite_master WHERE type = 'index' "
                "AND name LIKE 'cell_edges_source_id_%'"
            )
        }
        assert legacy_indexes == set()
        row = db.execute(
            "SELECT source_cell_id, target_cell_id, relation FROM cell_edges"
        ).fetchone()
        assert row == (source, target, "SUPPORTS")
        revision = db.execute("SELECT content_hash FROM cell_edge_revisions").fetchone()
        assert revision == (
            cell_edge_revision_content_hash(
                CellEdgeRevisionContent(
                    source_cell_id=source,
                    target_cell_id=target,
                    relation=CellRelation.SUPPORTS,
                    weight=0.7,
                    evidence_refs=(),
                    review=CellEdgeReviewInput(review_state="not_required"),
                    origin="migration",
                )
            ),
        )
    finally:
        db.close()


def test_offline_migration_rejects_ineligible_endpoint_cells(tmp_path: Path) -> None:
    db_path = tmp_path / "brain.sqlite3"
    source, _ = _legacy_db(db_path)
    with sqlite3.connect(db_path) as db:
        db.execute("UPDATE cells SET source_type = NULL WHERE id = ?", (source,))

    report = migrate_sqlite_legacy_cell_edges(
        db_path=db_path,
        backup_path=tmp_path / "backup.json",
        report_path=tmp_path / "report.json",
    )

    assert report["canonicalized"] == 0
    assert report["rejected_orphaned"] == 2


@pytest.mark.parametrize("scope_path", ["a" * 513, "project.invalid-scope"])
def test_offline_migration_uses_canonical_endpoint_scope_validation(
    tmp_path: Path,
    scope_path: str,
) -> None:
    db_path = tmp_path / "brain.sqlite3"
    source, _ = _legacy_db(db_path)
    with sqlite3.connect(db_path) as db:
        db.execute("UPDATE cells SET scope_path = ? WHERE id = ?", (scope_path, source))

    report = migrate_sqlite_legacy_cell_edges(
        db_path=db_path,
        backup_path=tmp_path / "backup.json",
        report_path=tmp_path / "report.json",
    )

    assert report["canonicalized"] == 0
    assert report["rejected_orphaned"] == 2


def test_aliases_that_collapse_different_states_reject_the_later_row() -> None:
    source, target = uuid4(), uuid4()
    decisions = reconcile_legacy_edges(
        (
            LegacyCellEdge("tenant-a", "source-a", str(target), "SUPPORTS", 0.3, {}),
            LegacyCellEdge("tenant-a", "source-b", str(target), "SUPPORTS", 0.8, {}),
        ),
        canonical_cells={("tenant-a", source), ("tenant-a", target)},
        aliases={
            ("tenant-a", "source-a"): (source,),
            ("tenant-a", "source-b"): (source,),
        },
    )

    assert [decision.disposition for decision in decisions] == ["canonicalized", "rejected_invalid"]
    assert decisions[1].reason == "logical_identity_collision"


def test_sqlite_migration_orders_alias_collisions_deterministically(tmp_path: Path) -> None:
    db_path = tmp_path / "brain.sqlite3"
    source, target = str(uuid4()), str(uuid4())
    with sqlite3.connect(db_path) as db:
        db.execute(
            "CREATE TABLE cells (id TEXT PRIMARY KEY, tenant_id TEXT NOT NULL, "
            "scope_path TEXT, source_type TEXT)"
        )
        db.execute("CREATE UNIQUE INDEX cells_tenant_id_uq ON cells (tenant_id, id)")
        db.execute(
            "CREATE TABLE cell_aliases "
            "(tenant_id TEXT, alias TEXT, node_id TEXT, PRIMARY KEY (tenant_id, alias))"
        )
        db.execute(
            "CREATE TABLE cell_edges "
            "(tenant_id TEXT, source_id TEXT, target_id TEXT, relation TEXT, "
            "weight REAL, metadata TEXT)"
        )
        db.executemany(
            "INSERT INTO cells VALUES (?, 'tenant-a', 'project.migration', 'manual')",
            [(source,), (target,)],
        )
        db.executemany(
            "INSERT INTO cell_aliases VALUES ('tenant-a', ?, ?)",
            [("source-a", source), ("source-b", source)],
        )
        db.executemany(
            "INSERT INTO cell_edges VALUES ('tenant-a', ?, ?, 'SUPPORTS', ?, '{}')",
            [("source-b", target, 0.8), ("source-a", target, 0.3)],
        )

    report = migrate_sqlite_legacy_cell_edges(
        db_path=db_path,
        backup_path=tmp_path / "backup.json",
        report_path=tmp_path / "report.json",
    )

    assert report["canonicalized"] == 1
    with sqlite3.connect(db_path) as db:
        assert db.execute("SELECT weight FROM cell_edge_revisions").fetchone() == (0.3,)


def test_reconciliation_rejects_unrepresentable_rows_and_accounts_for_duplicates() -> None:
    source, target = uuid4(), uuid4()
    decisions = reconcile_legacy_edges(
        (
            LegacyCellEdge("tenant-a", str(source), str(target), "SUPPORTS", 0.3, {}),
            LegacyCellEdge("tenant-a", str(source), str(target), "SUPPORTS", 0.3, {}),
            LegacyCellEdge("tenant-a", str(source), str(target), "OPPOSES", 0.3, {}),
            LegacyCellEdge("tenant-a", str(source), str(target), "SUPPORTS", None, {}),
        ),
        canonical_cells={("tenant-a", source), ("tenant-a", target)},
        aliases={},
    )

    assert [(item.disposition, item.reason) for item in decisions] == [
        ("canonicalized", None),
        ("deduplicated", "logical_identity_duplicate"),
        ("rejected_invalid", "opposes_requires_evidence"),
        ("rejected_invalid", "weight"),
    ]
    report = migration_report(decisions)
    assert report["canonicalized"] == 1
    assert report["deduplicated"] == 1


def test_sqlite_migration_reports_null_weight_without_aborting(tmp_path: Path) -> None:
    db_path = tmp_path / "brain.sqlite3"
    backup = tmp_path / "backup.json"
    report_path = tmp_path / "report.json"
    source, target = _legacy_db(db_path)
    db = sqlite3.connect(db_path)
    try:
        db.execute(
            "INSERT INTO cell_edges VALUES ('tenant-a', ?, ?, 'CAUSES', NULL, '{}')",
            (source, target),
        )
        db.commit()
    finally:
        db.close()

    report = migrate_sqlite_legacy_cell_edges(
        db_path=db_path, backup_path=backup, report_path=report_path
    )

    assert report["rejected_invalid"] == 2
    assert ("rejected_invalid", "weight") in {
        (row["disposition"], row["reason"]) for row in report["rows"]
    }
