"""BrainCell durable-hash preflight regressions."""

from __future__ import annotations

import sqlite3
from pathlib import Path
from uuid import uuid4

import pytest
from contextunity.core.braincell_identity import (
    braincell_identity_input,
    canonical_braincell_content_hash,
)
from psycopg import AsyncConnection, errors, sql
from tests.integration.brain.postgres.support import migrated_postgres_store

from contextunity.brain.core.exceptions import BrainCellDataContractError
from contextunity.brain.storage.sqlite import SqliteBrainStore


@pytest.mark.parametrize(
    ("source_type", "metadata", "content_hash"),
    [
        (None, "{}", "sha256:" + "2" * 64),
        ("manual", "{}", "sha256:" + "0" * 64),
        ("synthesis", "{}", "sha256:" + "1" * 64),
    ],
)
def test_sqlite_startup_rejects_noncanonical_durable_hash_without_rewriting(
    tmp_path: Path,
    source_type: str | None,
    metadata: str,
    content_hash: str | None,
) -> None:
    db_path = tmp_path / "canonical.sqlite"
    initial = SqliteBrainStore(db_path=str(db_path), vector_dim=8)
    del initial
    with sqlite3.connect(db_path) as db:
        db.execute(
            """
            INSERT INTO cells
              (id, tenant_id, cell_kind, source_type, content, struct_data, content_hash)
            VALUES ('legacy-cell', 'tenant-a', 'concept', ?, 'legacy content', ?, ?)
            """,
            (source_type, metadata, content_hash),
        )
        db.commit()

    with pytest.raises(BrainCellDataContractError):
        SqliteBrainStore(db_path=str(db_path), vector_dim=8)

    with sqlite3.connect(db_path) as db:
        assert db.execute(
            "SELECT source_type, struct_data, content_hash FROM cells"
        ).fetchone() == (source_type, metadata, content_hash)


def test_sqlite_cells_content_hash_is_structurally_not_null(tmp_path: Path) -> None:
    db_path = tmp_path / "canonical.sqlite"
    store = SqliteBrainStore(str(db_path))

    with sqlite3.connect(db_path) as db:
        columns = {str(row[1]): int(row[3]) for row in db.execute("PRAGMA table_info(cells)")}
        assert columns["content_hash"] == 1
        with pytest.raises(sqlite3.IntegrityError):
            db.execute(
                "INSERT INTO cells (id, tenant_id, content, content_hash) VALUES (?, ?, ?, NULL)",
                ("missing-hash", "tenant-a", "payload"),
            )

    del store
    reopened = SqliteBrainStore(str(db_path))
    del reopened


def test_sqlite_cells_struct_data_is_an_object_with_a_nonnull_default(tmp_path: Path) -> None:
    db_path = tmp_path / "canonical.sqlite"
    store = SqliteBrainStore(str(db_path))
    content = "persisted"
    content_hash = canonical_braincell_content_hash(
        identity=braincell_identity_input(source_type="manual", metadata={}),
        tenant_id="tenant-a",
        user_id=None,
        cell_kind="concept",
        content=content,
    )

    with sqlite3.connect(db_path) as db:
        db.execute(
            "INSERT INTO cells (id, tenant_id, cell_kind, source_type, content, content_hash) "
            "VALUES (?, ?, ?, ?, ?, ?)",
            ("default-struct-data", "tenant-a", "concept", "manual", content, content_hash),
        )
        assert db.execute(
            "SELECT struct_data FROM cells WHERE id = ?", ("default-struct-data",)
        ).fetchone() == ("{}",)
        with pytest.raises(sqlite3.IntegrityError):
            db.execute(
                "INSERT INTO cells (id, tenant_id, cell_kind, content, struct_data, content_hash) "
                "VALUES (?, ?, ?, ?, NULL, ?)",
                ("null-struct-data", "tenant-a", "concept", content, content_hash),
            )
        with pytest.raises(sqlite3.IntegrityError):
            db.execute(
                "INSERT INTO cells (id, tenant_id, cell_kind, content, struct_data, content_hash) "
                "VALUES (?, ?, ?, ?, ?, ?)",
                ("array-struct-data", "tenant-a", "concept", content, "[]", content_hash),
            )

    del store
    reopened = SqliteBrainStore(str(db_path))
    del reopened


def test_sqlite_startup_rejects_nonobject_durable_struct_data(tmp_path: Path) -> None:
    db_path = tmp_path / "nonobject-struct-data.sqlite"
    initial = SqliteBrainStore(db_path=str(db_path), vector_dim=8)
    del initial
    content_hash = canonical_braincell_content_hash(
        identity=braincell_identity_input(source_type="manual", metadata={}),
        tenant_id="tenant-a",
        user_id=None,
        cell_kind="concept",
        content="persisted",
    )
    with sqlite3.connect(db_path) as db:
        db.execute("PRAGMA ignore_check_constraints = ON")
        db.execute(
            """
            INSERT INTO cells
              (id, tenant_id, cell_kind, source_type, content, struct_data, content_hash)
            VALUES (?, ?, ?, ?, ?, ?, ?)
            """,
            (
                "nonobject-struct-data",
                "tenant-a",
                "concept",
                "manual",
                "persisted",
                "[]",
                content_hash,
            ),
        )

    with pytest.raises(BrainCellDataContractError, match="struct_data must be a JSON object"):
        SqliteBrainStore(db_path=str(db_path), vector_dim=8)


@pytest.mark.asyncio
async def assert_postgres_cells_struct_data_has_exact_default_and_rejects_invalid_rows(
    brain_test_dsn: str,
) -> None:
    schema = f"braincell_struct_data_{uuid4().hex}"
    content = "persisted"
    content_hash = canonical_braincell_content_hash(
        identity=braincell_identity_input(source_type="manual", metadata={}),
        tenant_id="tenant-a",
        user_id=None,
        cell_kind="concept",
        content=content,
    )
    async with migrated_postgres_store(brain_test_dsn, schema):
        admin = await AsyncConnection.connect(brain_test_dsn, autocommit=True)
        try:
            _ = await admin.execute(
                sql.SQL("SET search_path TO {}, public").format(sql.Identifier(schema))
            )
            _ = await admin.execute(
                "INSERT INTO cells (id, tenant_id, cell_kind, source_type, content, content_hash) "
                "VALUES (%s, %s, %s, %s, %s, %s)",
                ("default-struct-data", "tenant-a", "concept", "manual", content, content_hash),
            )
            result = await admin.execute(
                "SELECT struct_data::text FROM cells WHERE id = %s", ("default-struct-data",)
            )
            assert await result.fetchone() == ("{}",)
            with pytest.raises(errors.NotNullViolation):
                await admin.execute(
                    "INSERT INTO cells (id, tenant_id, cell_kind, content, struct_data, content_hash) "
                    "VALUES (%s, %s, %s, %s, NULL, %s)",
                    ("null-struct-data", "tenant-a", "concept", content, content_hash),
                )
            with pytest.raises(errors.CheckViolation):
                await admin.execute(
                    "INSERT INTO cells (id, tenant_id, cell_kind, content, struct_data, content_hash) "
                    "VALUES (%s, %s, %s, %s, %s::jsonb, %s)",
                    ("array-struct-data", "tenant-a", "concept", content, "[]", content_hash),
                )
        finally:
            await admin.close()


@pytest.mark.asyncio
async def assert_postgres_startup_rejects_noncanonical_hash_with_rollback_state(
    brain_test_dsn: str,
) -> None:
    schema = f"braincell_hash_preflight_{uuid4().hex}"
    async with migrated_postgres_store(brain_test_dsn, schema) as store:
        admin = await AsyncConnection.connect(brain_test_dsn, autocommit=True)
        try:
            _ = await admin.execute(
                sql.SQL("SET search_path TO {}, public").format(sql.Identifier(schema))
            )
            _ = await admin.execute(
                "INSERT INTO cells (id, tenant_id, cell_kind, content, content_hash) "
                "VALUES (%s, %s, %s, %s, %s)",
                (
                    "noncanonical-cell",
                    "tenant-a",
                    "concept",
                    "persisted",
                    "sha256:" + "0" * 64,
                ),
            )
        finally:
            await admin.close()

        with pytest.raises(BrainCellDataContractError):
            await store.ensure_schema()

        verification = await AsyncConnection.connect(brain_test_dsn, autocommit=True)
        try:
            _ = await verification.execute(
                sql.SQL("SET search_path TO {}, public").format(sql.Identifier(schema))
            )
            row = await (
                await verification.execute(
                    "SELECT content, content_hash FROM cells WHERE id = %s",
                    ("noncanonical-cell",),
                )
            ).fetchone()
            assert row == ("persisted", "sha256:" + "0" * 64)
        finally:
            await verification.close()
