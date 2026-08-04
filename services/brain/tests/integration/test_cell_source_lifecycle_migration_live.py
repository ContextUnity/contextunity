"""Live PostgreSQL proof for the Cell-source lifecycle migration."""

from __future__ import annotations

import importlib.util
import os
import sys
import types
from pathlib import Path
from uuid import uuid4

import pytest
from contextunity.core.braincell_identity import (
    braincell_identity_input,
    canonical_braincell_content_hash,
)
from contextunity.core.cell_source import (
    CellSourceCommand,
    CellSourceRecord,
    CellSourceSubject,
    KnowledgePresentation,
    KnowledgeSourceRef,
    NormalizationProfile,
)
from psycopg import AsyncConnection, sql
from psycopg.errors import InsufficientPrivilege

from contextunity.brain.storage.postgres import PostgresBrainStore

pytestmark = [pytest.mark.integration_live, pytest.mark.asyncio]

_DSN = (os.environ.get("BRAIN_TEST_DSN") or "").strip()


async def test_runtime_bootstrap_backfills_pre_wave_cells_before_lifecycle_ddl() -> None:
    """Runtime bootstrap upgrades pre-Wave Cells before lifecycle indexes/FKs use them."""
    if not _DSN:
        pytest.skip("BRAIN_TEST_DSN not set")

    schema = f"cell_source_bootstrap_{uuid4().hex}"
    legacy_content = "pre-wave durable Cell"
    legacy_content_hash = canonical_braincell_content_hash(
        identity=braincell_identity_input(source_type=None, metadata={}),
        tenant_id="tenant-a",
        user_id=None,
        cell_kind="concept",
        content=legacy_content,
    )
    conn = await AsyncConnection.connect(_DSN, autocommit=True)
    store: PostgresBrainStore | None = None
    try:
        _ = await conn.execute(
            sql.SQL("CREATE SCHEMA {}; SET search_path TO {}, public").format(
                sql.Identifier(schema),
                sql.Identifier(schema),
            )
        )
        _ = await conn.execute("CREATE EXTENSION IF NOT EXISTS vector")
        _ = await conn.execute("CREATE EXTENSION IF NOT EXISTS ltree")
        _ = await conn.execute(
            """
            CREATE TABLE cells (
                id TEXT PRIMARY KEY,
                tenant_id TEXT NOT NULL,
                user_id TEXT NULL,
                cell_kind TEXT NOT NULL DEFAULT 'concept',
                source_type TEXT NULL,
                source_ref TEXT NULL,
                title TEXT NULL,
                content TEXT NOT NULL,
                struct_data JSONB NOT NULL DEFAULT '{}'::jsonb,
                keywords_text TEXT NULL,
                content_hash TEXT NULL,
                scope_path LTREE NULL,
                search_vector TSVECTOR GENERATED ALWAYS AS (to_tsvector('simple', content)) STORED,
                keywords_vector TSVECTOR GENERATED ALWAYS AS (
                    to_tsvector('simple', COALESCE(keywords_text, ''))
                ) STORED,
                embedding VECTOR(8) NULL,
                created_at TIMESTAMPTZ NOT NULL DEFAULT now()
            );
            """
        )
        _ = await conn.execute(
            """
            INSERT INTO cells (id, tenant_id, content, struct_data, content_hash)
            VALUES ('pre-wave-cell', 'tenant-a', %s, '{}'::jsonb, %s)
            """,
            (legacy_content, legacy_content_hash),
        )

        store = PostgresBrainStore(
            dsn=_DSN,
            pool_min_size=1,
            pool_max_size=1,
            schema=schema,
        )
        await store.ensure_schema(vector_dim=8)

        result = await store.apply_cell_source_command(
            command=CellSourceCommand(
                operation_id=uuid4(),
                subject=CellSourceSubject(tenant_id="tenant-a"),
                expected_revision_id=None,
                source=KnowledgeSourceRef(source_key="post-bootstrap-source"),
                scope_path="post.bootstrap",
                visibility="tenant",
                normalization_profile=NormalizationProfile(
                    profile_id="knowledge",
                    profile_version="1.0.0",
                ),
                records=(
                    CellSourceRecord(
                        record_key="root",
                        search_text="canonical source after runtime bootstrap",
                        presentation=KnowledgePresentation(filename="bootstrap.txt"),
                    ),
                ),
            ),
            producer_source_type="manual",
        )

        assert result.outcome == "created"
        columns = await (
            await conn.execute(
                """
                SELECT column_name
                FROM information_schema.columns
                WHERE table_schema = current_schema()
                  AND table_name = 'cells'
                  AND column_name IN ('source_id', 'source_revision_id', 'source_record_key')
                ORDER BY column_name
                """
            )
        ).fetchall()
        assert columns == [
            ("source_id",),
            ("source_record_key",),
            ("source_revision_id",),
        ]
        assert await (
            await conn.execute("SELECT id FROM cells WHERE id = 'pre-wave-cell'")
        ).fetchone() == ("pre-wave-cell",)
    finally:
        if store is not None:
            await store.close()
        _ = await conn.execute("RESET ROLE")
        _ = await conn.execute(
            sql.SQL("DROP SCHEMA IF EXISTS {} CASCADE").format(sql.Identifier(schema))
        )
        await conn.close()


def _migration_operations() -> tuple[str, ...]:
    """Execute 0031 through Alembic's public upgrade entry point."""
    migration_path = (
        Path(__file__).resolve().parents[2]
        / "migrations"
        / "versions"
        / "0031_cell_source_lifecycle.py"
    )
    statements: list[str] = []
    fake_alembic = types.ModuleType("alembic")
    fake_alembic.op = types.SimpleNamespace(execute=statements.append)
    real_alembic = sys.modules.get("alembic")
    sys.modules["alembic"] = fake_alembic
    try:
        spec = importlib.util.spec_from_file_location(
            "_cell_source_lifecycle_migration_under_test",
            migration_path,
        )
        assert spec is not None and spec.loader is not None
        migration = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(migration)
        migration.upgrade()
    finally:
        if real_alembic is None:
            del sys.modules["alembic"]
        else:
            sys.modules["alembic"] = real_alembic
    return tuple(statements)


async def test_upgrade_adds_source_columns_and_preserves_visibility_mutation_boundary() -> None:
    if not _DSN:
        pytest.skip("BRAIN_TEST_DSN not set")

    schema = f"cell_source_lifecycle_{uuid4().hex}"
    conn = await AsyncConnection.connect(_DSN, autocommit=True)
    try:
        _ = await conn.execute(
            sql.SQL("CREATE SCHEMA {}; SET search_path TO {}, public").format(
                sql.Identifier(schema),
                sql.Identifier(schema),
            )
        )
        _ = await conn.execute("CREATE EXTENSION IF NOT EXISTS ltree")
        _ = await conn.execute(
            """
            CREATE TABLE cells (
                id TEXT PRIMARY KEY,
                tenant_id TEXT NOT NULL,
                user_id TEXT NULL,
                cell_kind TEXT NOT NULL DEFAULT 'chunk',
                source_type TEXT NULL,
                visibility TEXT NOT NULL,
                source_ref TEXT NULL,
                title TEXT NULL,
                content TEXT NOT NULL DEFAULT '',
                struct_data JSONB NOT NULL DEFAULT '{}'::jsonb,
                keywords_text TEXT NULL,
                content_hash TEXT NULL,
                scope_path LTREE NULL,
                embedding TEXT NULL,
                updated_at TIMESTAMPTZ NOT NULL DEFAULT now(),
                confidence DOUBLE PRECISION NOT NULL DEFAULT 0.5,
                UNIQUE (tenant_id, id)
            );
            """
        )

        for statement in _migration_operations():
            _ = await conn.execute(statement)

        column_rows = await (
            await conn.execute(
                """
                SELECT column_name
                FROM information_schema.columns
                WHERE table_schema = current_schema()
                  AND table_name = 'cells'
                  AND column_name IN ('source_id', 'source_revision_id', 'source_record_key')
                ORDER BY column_name
                """
            )
        ).fetchall()
        assert column_rows == [
            ("source_id",),
            ("source_record_key",),
            ("source_revision_id",),
        ]

        policy_rows = await (
            await conn.execute(
                """
                SELECT policyname
                FROM pg_policies
                WHERE schemaname = current_schema() AND tablename = 'cells'
                ORDER BY policyname
                """
            )
        ).fetchall()
        assert policy_rows == [
            ("cells_tenant_isolation_delete",),
            ("cells_tenant_isolation_insert",),
            ("cells_tenant_isolation_select",),
            ("cells_tenant_isolation_update",),
        ]

        _ = await conn.execute("GRANT brain_app TO CURRENT_USER")
        _ = await conn.execute(
            sql.SQL("GRANT USAGE ON SCHEMA {} TO brain_app").format(sql.Identifier(schema))
        )
        _ = await conn.execute(
            """
            INSERT INTO cell_sources (
                source_id, tenant_id, user_id, identity_hash, source_family,
                ingestion_kind, source_key, scope_path, visibility,
                owner_source_type, state, current_revision_id, revision_number
            ) VALUES (
                'source-a', 'tenant-a', 'user-a', 'source-a-hash', 'ingestion',
                'knowledge', 'source-a', 'tenant_a.source_a', 'tenant',
                'migration-test', 'active', NULL, 0
            )
            """
        )
        _ = await conn.execute(
            """
            INSERT INTO cell_source_revisions (
                revision_id, source_id, tenant_id, revision_number, operation_id,
                command_hash, operation_kind, normalization_profile_id,
                normalization_profile_version, producer_source_type, manifest_hash,
                applied_outcome, result_state, record_count
            ) VALUES (
                '00000000-0000-4000-8000-000000000001', 'source-a', 'tenant-a', 1,
                '00000000-0000-4000-8000-000000000002', 'sha256:migration-test',
                'ingest', 'knowledge', '1.0.0', 'migration-test', 'sha256:manifest',
                'created', 'active', 1
            )
            """
        )
        _ = await conn.execute(
            """
            UPDATE cell_sources
            SET current_revision_id = '00000000-0000-4000-8000-000000000001'
            WHERE source_id = 'source-a'
            """
        )
        _ = await conn.execute(
            """
            INSERT INTO cells (
                id, tenant_id, user_id, cell_kind, source_type, source_id,
                source_revision_id, source_record_key, visibility, content, content_hash
            ) VALUES (
                'managed-cell', 'tenant-a', 'user-a', 'document', 'migration-test', 'source-a',
                '00000000-0000-4000-8000-000000000001', 'root', 'tenant',
                'immutable source payload', 'sha256:managed-cell'
            )
            """
        )
        _ = await conn.execute(
            """
            INSERT INTO cell_source_revision_cells (
                tenant_id, source_id, revision_id, ordinal, record_key, cell_id, content_hash
            ) VALUES (
                'tenant-a', 'source-a', '00000000-0000-4000-8000-000000000001',
                0, 'root', 'managed-cell', 'sha256:managed-cell'
            )
            """
        )
        _ = await conn.execute("SET ROLE brain_app")
        try:
            _ = await conn.execute("SELECT set_config('app.current_tenant', 'tenant-a', false)")
            _ = await conn.execute("SELECT set_config('app.current_user', 'user-a', false)")
            _ = await conn.execute(
                """
                INSERT INTO cells (id, tenant_id, user_id, visibility)
                VALUES ('cell-a', 'tenant-a', 'user-a', 'tenant')
                """
            )
            _ = await conn.execute("SELECT set_config('app.current_user', 'user-b', false)")
            assert await (
                await conn.execute("SELECT COUNT(*) FROM cells WHERE id = 'cell-a'")
            ).fetchone() == (1,)
            assert await (
                await conn.execute("SELECT COUNT(*) FROM cell_sources WHERE source_id = 'source-a'")
            ).fetchone() == (1,)
            _ = await conn.execute("SELECT set_config('app.current_user', 'user-a', false)")
            rewritten = await conn.execute(
                "UPDATE cells SET content = 'unauthorized rewrite' WHERE id = 'managed-cell'"
            )
            assert rewritten.rowcount == 0
            _ = await conn.execute("SELECT set_config('app.current_user', 'user-b', false)")
            deleted = await conn.execute("DELETE FROM cells WHERE id = 'cell-a'")
            assert deleted.rowcount == 0

            # Revisions and manifest membership are immutable aggregate authority:
            # the application role may create them through the lifecycle writer,
            # but it cannot rewrite or erase accepted history directly.
            with pytest.raises(InsufficientPrivilege):
                _ = await conn.execute("UPDATE cell_source_revisions SET record_count = 0")
            # Purge needs DELETE privileges, but the restrictive RLS policy
            # keeps accepted manifest history invisible to an unapproved path.
            erased_manifest = await conn.execute("DELETE FROM cell_source_revision_cells")
            assert erased_manifest.rowcount == 0
        finally:
            _ = await conn.execute("RESET ROLE")
    finally:
        _ = await conn.execute("RESET ROLE")
        _ = await conn.execute(
            sql.SQL("DROP SCHEMA IF EXISTS {} CASCADE").format(sql.Identifier(schema))
        )
        await conn.close()
