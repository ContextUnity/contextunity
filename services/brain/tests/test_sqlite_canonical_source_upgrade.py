"""Canonical Brain startup preserves source history while adding current DDL."""

from __future__ import annotations

import hashlib
import sqlite3
import struct
from pathlib import Path

import pytest

from contextunity.brain.core.exceptions import BrainCellDataContractError
from contextunity.brain.storage.sqlite._schema_catalog_validation import (
    sqlite_v1_catalog_is_canonical,
)
from contextunity.brain.storage.sqlite._schema_vector import build_vector_ddl
from contextunity.brain.storage.sqlite.store import SqliteBrainStore

_FIXTURE = Path(__file__).parent / "fixtures" / "sqlite_canonical_source_catalog.sql"
_CONTENT = "Canonical documentation stays in the Brain cells store."
_CELL_ID = "a2f7dc3d-a39f-44da-b6cc-bc6c7036d730"


def _create_source_catalog(path: Path) -> None:
    content_hash = "sha256:" + hashlib.sha256(_CONTENT.encode()).hexdigest()
    with sqlite3.connect(path) as db:
        db.execute("PRAGMA foreign_keys=ON")
        db.executescript(_FIXTURE.read_text())
        db.executemany(
            "INSERT INTO schema_meta(key,value) VALUES (?,?)",
            [
                ("schema_version", "19"),
                ("brain_schema_baseline", "v1"),
                ("canonical_document_clean_start", "v1"),
            ],
        )
        db.execute(
            "INSERT INTO cell_sources(source_id,tenant_id,identity_hash,source_family,"
            "source_key,visibility,owner_source_type,state,current_revision_id,revision_number) "
            "VALUES ('source-1','_doc','identity-1','documentation','docs/example.md',"
            "'tenant','documentation','active','revision-1',1)"
        )
        db.execute(
            "INSERT INTO cell_source_revisions(revision_id,source_id,tenant_id,revision_number,"
            "operation_id,command_hash,operation_kind,normalization_profile_id,"
            "normalization_profile_version,producer_source_type,manifest_hash,applied_outcome,"
            "result_state,record_count) VALUES ('revision-1','source-1','_doc',1,'operation-1',"
            "'command-1','ingest','documentation','1','documentation','manifest-1',"
            "'created','active',1)"
        )
        db.execute(
            "INSERT INTO cells(id,tenant_id,cell_kind,source_type,source_id,source_revision_id,"
            "source_record_key,content,content_hash) "
            "VALUES (?,'_doc','documentation','documentation','source-1','revision-1',"
            "'record-1',?,?)",
            (_CELL_ID, _CONTENT, content_hash),
        )
        db.execute(
            "INSERT INTO cell_source_revision_cells(tenant_id,source_id,revision_id,ordinal,"
            "record_key,cell_id,content_hash) "
            "VALUES ('_doc','source-1','revision-1',0,'record-1',?,?)",
            (_CELL_ID, content_hash),
        )


def _source_snapshot(path: Path) -> dict[str, list[tuple[object, ...]]]:
    with sqlite3.connect(path) as db:
        return {
            table: db.execute(f"SELECT * FROM {table}").fetchall()
            for table in ("cells", "cell_source_revision_cells", "schema_meta")
        }


@pytest.mark.asyncio
@pytest.mark.parametrize("with_vectors", [False, True])
async def test_canonical_startup_upgrades_source_catalog_without_losing_doc_cells(
    tmp_path: Path,
    with_vectors: bool,
) -> None:
    path = tmp_path / "brain.sqlite3"
    _create_source_catalog(path)
    vector = struct.pack("8f", *([0.25] * 8))
    if with_vectors:
        sqlite_vec = pytest.importorskip("sqlite_vec")
        with sqlite3.connect(path) as db:
            db.enable_load_extension(True)
            sqlite_vec.load(db)
            for statement in build_vector_ddl(8):
                db.execute(statement)
            db.execute("INSERT INTO vec_cells(node_id,embedding) VALUES (?,?)", (_CELL_ID, vector))
    original = _source_snapshot(path)
    with sqlite3.connect(path) as db:
        source_columns = [str(row[1]) for row in db.execute("PRAGMA table_info(cell_sources)")]
        revision_columns = [
            str(row[1]) for row in db.execute("PRAGMA table_info(cell_source_revisions)")
        ]
        sources = db.execute("SELECT * FROM cell_sources").fetchall()
        revisions = db.execute("SELECT * FROM cell_source_revisions").fetchall()

    store = SqliteBrainStore(db_path=str(path), vector_dim=8)

    assert _source_snapshot(path) == original
    cell = await store.get_cell(tenant_id="_doc", cell_id=_CELL_ID)
    assert cell is not None and cell["content"] == _CONTENT
    with store.get_sqlite_connection() as db:
        assert sqlite_v1_catalog_is_canonical(db, vector_dim=8)
        assert db.execute("PRAGMA foreign_key_check").fetchall() == []
        assert db.execute("PRAGMA foreign_keys").fetchone()[0] == 1
        if with_vectors:
            assert tuple(db.execute("SELECT node_id,embedding FROM vec_cells").fetchone()) == (
                _CELL_ID,
                vector,
            )
        assert [
            tuple(row) for row in db.execute(f"SELECT {','.join(source_columns)} FROM cell_sources")
        ] == sources
        assert [
            tuple(row)
            for row in db.execute(f"SELECT {','.join(revision_columns)} FROM cell_source_revisions")
        ] == revisions
        assert (
            db.execute("SELECT redaction_status FROM cell_sources").fetchone()[0] == "not_redacted"
        )
        assert (
            db.execute("SELECT redaction_status FROM cell_source_revisions").fetchone()[0]
            == "not_redacted"
        )
    new_cell = await store.upsert_cell(
        tenant_id="tenant-1", cell_kind="concept", content="New cell"
    )
    reopened = SqliteBrainStore(db_path=str(path), vector_dim=8)
    assert await reopened.get_cell(tenant_id="_doc", cell_id=_CELL_ID) == cell
    assert await reopened.get_cell(tenant_id="tenant-1", cell_id=str(new_cell["id"])) is not None


@pytest.mark.parametrize(
    "mutation",
    [
        "CREATE TABLE unexpected (id INTEGER)",
        "CREATE INDEX unexpected ON cells(content)",
        "CREATE VIEW unexpected AS SELECT 1",
        "DROP TRIGGER cell_source_revisions_no_update",
        "ALTER TABLE cell_sources ADD COLUMN unexpected TEXT",
        "UPDATE schema_meta SET value='unknown' WHERE key='brain_schema_baseline'",
    ],
)
def test_unknown_source_catalog_refuses_without_rewriting_database(
    tmp_path: Path, mutation: str
) -> None:
    path = tmp_path / "brain.sqlite3"
    _create_source_catalog(path)
    with sqlite3.connect(path) as db:
        db.execute(mutation)
    before = path.read_bytes()

    with pytest.raises(sqlite3.IntegrityError, match="catalog|baseline"):
        SqliteBrainStore(db_path=str(path), vector_dim=8)

    assert path.read_bytes() == before


def test_failed_cell_validation_rolls_back_entire_source_catalog_upgrade(tmp_path: Path) -> None:
    path = tmp_path / "brain.sqlite3"
    _create_source_catalog(path)
    with sqlite3.connect(path) as db:
        db.execute(
            "INSERT INTO cells(id,tenant_id,cell_kind,content,content_hash) "
            "VALUES ('invalid-cell','tenant-1','concept','Invalid hash','invalid')"
        )
    before = path.read_bytes()

    with pytest.raises(BrainCellDataContractError, match="content_hash"):
        SqliteBrainStore(db_path=str(path), vector_dim=8)

    assert path.read_bytes() == before
