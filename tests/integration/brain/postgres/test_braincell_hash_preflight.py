"""Live PostgreSQL BrainCell durable-hash preflight scenarios."""

from __future__ import annotations

from uuid import uuid4

import pytest
from contextunity.brain.core.exceptions import BrainCellDataContractError
from contextunity.core.braincell_identity import braincell_identity_input, canonical_braincell_content_hash
from psycopg import AsyncConnection, errors, sql

from .support import migrated_postgres_store

pytestmark = [pytest.mark.integration, pytest.mark.integration_live]


@pytest.mark.asyncio
async def test_postgres_cells_struct_data_has_exact_default_and_rejects_invalid_rows(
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
            _ = await admin.execute(sql.SQL("SET search_path TO {}, public").format(sql.Identifier(schema)))
            _ = await admin.execute(
                "INSERT INTO cells (id, tenant_id, cell_kind, source_type, content, content_hash) "
                "VALUES (%s, %s, %s, %s, %s, %s)",
                ("default-struct-data", "tenant-a", "concept", "manual", content, content_hash),
            )
            result = await admin.execute("SELECT struct_data::text FROM cells WHERE id = %s", ("default-struct-data",))
            assert await result.fetchone() == ("{}",)
            with pytest.raises(errors.NotNullViolation):
                await admin.execute(
                    "INSERT INTO cells (id, tenant_id, cell_kind, content, struct_data, content_hash) VALUES (%s, %s, %s, %s, NULL, %s)",
                    ("null-struct-data", "tenant-a", "concept", content, content_hash),
                )
            with pytest.raises(errors.CheckViolation):
                await admin.execute(
                    "INSERT INTO cells (id, tenant_id, cell_kind, content, struct_data, content_hash) VALUES (%s, %s, %s, %s, %s::jsonb, %s)",
                    ("array-struct-data", "tenant-a", "concept", content, "[]", content_hash),
                )
        finally:
            await admin.close()


@pytest.mark.asyncio
async def test_postgres_startup_rejects_noncanonical_hash_with_rollback_state(brain_test_dsn: str) -> None:
    schema = f"braincell_hash_preflight_{uuid4().hex}"
    async with migrated_postgres_store(brain_test_dsn, schema) as store:
        admin = await AsyncConnection.connect(brain_test_dsn, autocommit=True)
        try:
            _ = await admin.execute(sql.SQL("SET search_path TO {}, public").format(sql.Identifier(schema)))
            _ = await admin.execute(
                "INSERT INTO cells (id, tenant_id, cell_kind, content, content_hash) VALUES (%s, %s, %s, %s, %s)",
                ("noncanonical-cell", "tenant-a", "concept", "persisted", "sha256:" + "0" * 64),
            )
        finally:
            await admin.close()
        with pytest.raises(BrainCellDataContractError):
            await store.ensure_schema()
        verification = await AsyncConnection.connect(brain_test_dsn, autocommit=True)
        try:
            _ = await verification.execute(sql.SQL("SET search_path TO {}, public").format(sql.Identifier(schema)))
            row = await (
                await verification.execute(
                    "SELECT content, content_hash FROM cells WHERE id = %s", ("noncanonical-cell",)
                )
            ).fetchone()
            assert row == ("persisted", "sha256:" + "0" * 64)
        finally:
            await verification.close()
