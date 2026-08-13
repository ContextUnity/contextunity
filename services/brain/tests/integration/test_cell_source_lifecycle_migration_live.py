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
from postgres_test_store import (  # pyright: ignore[reportMissingImports, reportUnknownVariableType]
    pre_graph_bootstrap,
)
from psycopg import AsyncConnection, sql
from psycopg.errors import InsufficientPrivilege, RaiseException

from contextunity.brain.storage.postgres import PostgresBrainStore
from contextunity.brain.storage.postgres.schema import build_document_clean_start_preflight_sql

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
        with pre_graph_bootstrap():
            await store.ensure_schema(vector_dim=8, allow_canonical_lifecycle_bootstrap=True)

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


async def test_runtime_bootstrap_rejects_legacy_documentation_before_lifecycle_ddl() -> None:
    if not _DSN:
        pytest.skip("BRAIN_TEST_DSN not set")

    schema = f"cell_source_runtime_legacy_document_{uuid4().hex}"
    conn = await AsyncConnection.connect(_DSN, autocommit=True)
    store: PostgresBrainStore | None = None
    try:
        _ = await conn.execute(
            sql.SQL("CREATE SCHEMA {}; SET search_path TO {}, public").format(
                sql.Identifier(schema),
                sql.Identifier(schema),
            )
        )
        _ = await conn.execute(
            """
            CREATE TABLE cells (
                id TEXT PRIMARY KEY,
                tenant_id TEXT NOT NULL,
                cell_kind TEXT NOT NULL,
                source_type TEXT NULL
            )
            """
        )
        _ = await conn.execute(
            """
            INSERT INTO cells (id, tenant_id, cell_kind, source_type)
            VALUES ('legacy-document', '_doc', 'documentation', 'documentation')
            """
        )
        store = PostgresBrainStore(
            dsn=_DSN,
            pool_min_size=1,
            pool_max_size=1,
            schema=schema,
        )

        with pytest.raises(
            RaiseException,
            match="legacy documentation cells block canonical clean start",
        ):
            with pre_graph_bootstrap():
                await store.ensure_schema(vector_dim=8, allow_canonical_lifecycle_bootstrap=True)

        source_columns = await (
            await conn.execute(
                """
                SELECT column_name FROM information_schema.columns
                WHERE table_schema = current_schema()
                  AND table_name = 'cells'
                  AND column_name IN ('source_id', 'source_revision_id', 'source_record_key')
                """
            )
        ).fetchall()
        assert source_columns == []
        assert await (await conn.execute("SELECT to_regclass('cell_sources')")).fetchone() == (
            None,
        )
    finally:
        if store is not None:
            await store.close()
        _ = await conn.execute("RESET ROLE")
        _ = await conn.execute(
            sql.SQL("DROP SCHEMA IF EXISTS {} CASCADE").format(sql.Identifier(schema))
        )
        await conn.close()


async def test_preflight_rejects_legacy_knowledge_nodes_but_allows_manual_document() -> None:
    if not _DSN:
        pytest.skip("BRAIN_TEST_DSN not set")

    schema = f"cell_source_legacy_physical_{uuid4().hex}"
    conn = await AsyncConnection.connect(_DSN, autocommit=True)
    try:
        _ = await conn.execute(
            sql.SQL("CREATE SCHEMA {}; SET search_path TO {}, public").format(
                sql.Identifier(schema), sql.Identifier(schema)
            )
        )
        _ = await conn.execute(
            "CREATE TABLE knowledge_nodes (tenant_id TEXT, node_kind TEXT, source_type TEXT)"
        )
        _ = await conn.execute(
            "INSERT INTO knowledge_nodes VALUES ('tenant-a', 'document', 'manual')"
        )
        preflight = build_document_clean_start_preflight_sql(
            allow_existing_canonical_lifecycle=True
        )
        _ = await conn.execute(preflight)

        _ = await conn.execute(
            "INSERT INTO knowledge_nodes VALUES ('_doc', 'documentation', 'documentation')"
        )
        with pytest.raises(
            RaiseException,
            match="legacy documentation cells block canonical clean start",
        ):
            _ = await conn.execute(preflight)
    finally:
        _ = await conn.execute(
            sql.SQL("DROP SCHEMA IF EXISTS {} CASCADE").format(sql.Identifier(schema))
        )
        await conn.close()


async def test_marker_cannot_hide_incomplete_cells_provenance_contract() -> None:
    if not _DSN:
        pytest.skip("BRAIN_TEST_DSN not set")

    schema = f"cell_source_incomplete_marker_{uuid4().hex}"
    conn = await AsyncConnection.connect(_DSN, autocommit=True)
    try:
        _ = await conn.execute(
            sql.SQL("CREATE SCHEMA {}; SET search_path TO {}, public").format(
                sql.Identifier(schema), sql.Identifier(schema)
            )
        )
        _ = await conn.execute(
            "CREATE TABLE cells (tenant_id TEXT, cell_kind TEXT, source_id TEXT, source_revision_id UUID)"
        )
        _ = await conn.execute(
            "CREATE TABLE cell_sources (identity_hash TEXT, source_family TEXT, "
            "current_revision_id UUID, revision_number INTEGER)"
        )
        _ = await conn.execute(
            "CREATE TABLE cell_source_revisions "
            "(operation_id UUID, manifest_hash TEXT, result_state TEXT)"
        )
        _ = await conn.execute(
            "CREATE TABLE cell_source_revision_cells "
            "(revision_id UUID, record_key TEXT, cell_id TEXT)"
        )
        _ = await conn.execute(
            "COMMENT ON TABLE cell_sources IS 'contextunity:canonical-document-clean-start/v1'"
        )
        _ = await conn.execute(
            "INSERT INTO cells (tenant_id, cell_kind) VALUES ('_doc', 'documentation')"
        )

        with pytest.raises(
            RaiseException,
            match="malformed canonical lifecycle blocks runtime bootstrap",
        ):
            _ = await conn.execute(
                build_document_clean_start_preflight_sql(allow_existing_canonical_lifecycle=True)
            )
    finally:
        _ = await conn.execute(
            sql.SQL("DROP SCHEMA IF EXISTS {} CASCADE").format(sql.Identifier(schema))
        )
        await conn.close()


async def test_runtime_bootstrap_rejects_legacy_source_inventory_before_lifecycle_ddl() -> None:
    if not _DSN:
        pytest.skip("BRAIN_TEST_DSN not set")

    schema = f"cell_source_runtime_legacy_inventory_{uuid4().hex}"
    conn = await AsyncConnection.connect(_DSN, autocommit=True)
    store: PostgresBrainStore | None = None
    try:
        _ = await conn.execute(
            sql.SQL("CREATE SCHEMA {}; SET search_path TO {}, public").format(
                sql.Identifier(schema),
                sql.Identifier(schema),
            )
        )
        _ = await conn.execute("CREATE TABLE cell_sources (source_family TEXT NOT NULL)")
        _ = await conn.execute("INSERT INTO cell_sources VALUES ('document')")
        store = PostgresBrainStore(
            dsn=_DSN,
            pool_min_size=1,
            pool_max_size=1,
            schema=schema,
        )

        with pytest.raises(
            RaiseException,
            match="legacy source inventory blocks canonical clean start",
        ):
            with pre_graph_bootstrap():
                await store.ensure_schema(vector_dim=8, allow_canonical_lifecycle_bootstrap=True)

        assert await (
            await conn.execute("SELECT to_regclass('cell_source_revisions')")
        ).fetchone() == (None,)
    finally:
        if store is not None:
            await store.close()
        _ = await conn.execute("RESET ROLE")
        _ = await conn.execute(
            sql.SQL("DROP SCHEMA IF EXISTS {} CASCADE").format(sql.Identifier(schema))
        )
        await conn.close()


async def test_runtime_bootstrap_rejects_marker_on_partial_lifecycle_schema() -> None:
    if not _DSN:
        pytest.skip("BRAIN_TEST_DSN not set")

    schema = f"cell_source_runtime_partial_marker_{uuid4().hex}"
    conn = await AsyncConnection.connect(_DSN, autocommit=True)
    try:
        _ = await conn.execute(
            sql.SQL("CREATE SCHEMA {}; SET search_path TO {}, public").format(
                sql.Identifier(schema),
                sql.Identifier(schema),
            )
        )
        _ = await conn.execute("CREATE TABLE cell_sources (source_family TEXT NOT NULL)")
        _ = await conn.execute(
            "COMMENT ON TABLE cell_sources IS 'contextunity:canonical-document-clean-start/v1'"
        )

        with pytest.raises(
            RaiseException,
            match="malformed canonical lifecycle blocks runtime bootstrap",
        ):
            _ = await conn.execute(
                build_document_clean_start_preflight_sql(allow_existing_canonical_lifecycle=True)
            )

        assert await (
            await conn.execute("SELECT to_regclass('cell_source_revisions')")
        ).fetchone() == (None,)
    finally:
        _ = await conn.execute(
            sql.SQL("DROP SCHEMA IF EXISTS {} CASCADE").format(sql.Identifier(schema))
        )
        await conn.close()


async def test_runtime_restart_rejects_noncanonical_force_rls_and_index_shape() -> None:
    if not _DSN:
        pytest.skip("BRAIN_TEST_DSN not set")

    schema = f"cell_source_runtime_spoof_{uuid4().hex}"
    store = PostgresBrainStore(
        dsn=_DSN,
        pool_min_size=1,
        pool_max_size=1,
        schema=schema,
    )
    conn: AsyncConnection | None = None
    try:
        with pre_graph_bootstrap():
            await store.ensure_schema(vector_dim=8, allow_canonical_lifecycle_bootstrap=True)
        await store.close()
        conn = await AsyncConnection.connect(_DSN, autocommit=True)
        _ = await conn.execute(
            sql.SQL("SET search_path TO {}, public").format(sql.Identifier(schema))
        )
        preflight = build_document_clean_start_preflight_sql(
            allow_existing_canonical_lifecycle=True
        )

        async def assert_malformed_rejected() -> None:
            with pytest.raises(
                RaiseException,
                match="malformed canonical lifecycle blocks runtime bootstrap",
            ):
                _ = await conn.execute(preflight)

        _ = await conn.execute("ALTER TABLE cell_sources NO FORCE ROW LEVEL SECURITY")
        await assert_malformed_rejected()
        force_state = await (
            await conn.execute(
                "SELECT relforcerowsecurity FROM pg_class WHERE oid = 'cell_sources'::regclass"
            )
        ).fetchone()
        assert force_state == (False,)

        _ = await conn.execute("ALTER TABLE cell_sources FORCE ROW LEVEL SECURITY")
        _ = await conn.execute("DROP INDEX cell_sources_lookup_idx")
        _ = await conn.execute(
            "CREATE INDEX cell_sources_lookup_idx ON cell_sources (tenant_id, source_key)"
        )
        await assert_malformed_rejected()

        _ = await conn.execute("DROP INDEX cell_sources_lookup_idx")
        _ = await conn.execute(
            """
            CREATE INDEX cell_sources_lookup_idx
            ON cell_sources (tenant_id, source_family, ingestion_kind, source_key)
            WHERE false
            """
        )
        await assert_malformed_rejected()

        _ = await conn.execute("DROP INDEX cell_sources_lookup_idx")
        _ = await conn.execute(
            """
            CREATE UNIQUE INDEX cell_sources_lookup_idx
            ON cell_sources (tenant_id, source_family, ingestion_kind, source_key)
            """
        )
        await assert_malformed_rejected()

        _ = await conn.execute("DROP INDEX cell_sources_lookup_idx")
        _ = await conn.execute(
            """
            CREATE INDEX cell_sources_lookup_idx
            ON cell_sources (tenant_id, source_family, ingestion_kind, source_key)
            """
        )
        _ = await conn.execute("ALTER TABLE cells DROP CONSTRAINT cells_source_revision_fk")
        _ = await conn.execute(
            """
            ALTER TABLE cells ADD CONSTRAINT cells_source_revision_fk
            FOREIGN KEY (tenant_id, source_ref, source_revision_id)
            REFERENCES cell_source_revisions(tenant_id, source_id, revision_id)
            DEFERRABLE INITIALLY DEFERRED
            """
        )
        await assert_malformed_rejected()

        _ = await conn.execute("ALTER TABLE cells DROP CONSTRAINT cells_source_revision_fk")
        _ = await conn.execute(
            """
            ALTER TABLE cells ADD CONSTRAINT cells_source_revision_fk
            FOREIGN KEY (tenant_id, source_id, source_revision_id)
            REFERENCES cell_source_revisions(tenant_id, source_id, revision_id)
            DEFERRABLE INITIALLY DEFERRED NOT VALID
            """
        )
        await assert_malformed_rejected()

        _ = await conn.execute("ALTER TABLE cells DROP CONSTRAINT cells_source_revision_fk")
        _ = await conn.execute(
            """
            ALTER TABLE cells ADD CONSTRAINT cells_source_revision_fk
            FOREIGN KEY (tenant_id, source_id, source_revision_id)
            REFERENCES cell_source_revisions(tenant_id, source_id, revision_id)
            DEFERRABLE INITIALLY DEFERRED
            """
        )
        _ = await conn.execute(
            """
            ALTER TABLE cell_source_revisions
            DROP CONSTRAINT cell_source_revisions_tenant_id_source_id_fkey
            """
        )
        await assert_malformed_rejected()

        _ = await conn.execute(
            """
            ALTER TABLE cell_source_revisions
            ADD CONSTRAINT cell_source_revisions_tenant_id_source_id_fkey
            FOREIGN KEY (tenant_id, source_id)
            REFERENCES cell_sources(tenant_id, source_id) ON DELETE RESTRICT
            """
        )
        _ = await conn.execute("DROP TRIGGER cells_source_managed_immutable_guard ON cells")
        await assert_malformed_rejected()
        _ = await conn.execute(
            """
            CREATE TRIGGER cells_source_managed_immutable_guard
            BEFORE UPDATE ON cells
            FOR EACH ROW EXECUTE FUNCTION reject_source_managed_cell_payload_update()
            """
        )
        _ = await conn.execute("DROP POLICY cell_sources_tenant_isolation_select ON cell_sources")
        _ = await conn.execute(
            """
            CREATE POLICY cell_sources_tenant_isolation_select ON cell_sources
            FOR SELECT USING (true)
            """
        )
        await assert_malformed_rejected()
    finally:
        await store.close()
        if conn is None:
            conn = await AsyncConnection.connect(_DSN, autocommit=True)
        _ = await conn.execute(
            sql.SQL("DROP SCHEMA IF EXISTS {} CASCADE").format(sql.Identifier(schema))
        )
        await conn.close()


async def test_runtime_restart_rejects_defaults_and_physical_index_state() -> None:
    if not _DSN:
        pytest.skip("BRAIN_TEST_DSN not set")

    mutations = (
        (
            "source-created-default",
            "ALTER TABLE cell_sources ALTER COLUMN created_at SET DEFAULT clock_timestamp()",
        ),
        (
            "cells-source-default",
            "ALTER TABLE cells ALTER COLUMN source_id SET DEFAULT 'rogue-source'",
        ),
        (
            "source-key-collation",
            'ALTER TABLE cell_sources ALTER COLUMN source_key TYPE TEXT COLLATE "C"',
        ),
        (
            "invalid-index",
            """
            UPDATE pg_index
            SET indisvalid = FALSE, indisready = FALSE, indislive = FALSE
            WHERE indexrelid = 'cell_sources_lookup_idx'::regclass
            """,
        ),
    )
    for suffix, mutation in mutations:
        schema = f"cell_source_runtime_{suffix.replace('-', '_')}_{uuid4().hex}"
        store = PostgresBrainStore(
            dsn=_DSN,
            pool_min_size=1,
            pool_max_size=1,
            schema=schema,
        )
        conn: AsyncConnection | None = None
        try:
            with pre_graph_bootstrap():
                await store.ensure_schema(vector_dim=8, allow_canonical_lifecycle_bootstrap=True)
            await store.close()
            conn = await AsyncConnection.connect(_DSN, autocommit=True)
            _ = await conn.execute(
                sql.SQL("SET search_path TO {}, public").format(sql.Identifier(schema))
            )
            _ = await conn.execute(mutation)

            with pytest.raises(
                RaiseException,
                match="malformed canonical lifecycle blocks runtime bootstrap",
            ):
                _ = await conn.execute(
                    build_document_clean_start_preflight_sql(
                        allow_existing_canonical_lifecycle=True
                    )
                )
        finally:
            await store.close()
            if conn is None:
                conn = await AsyncConnection.connect(_DSN, autocommit=True)
            _ = await conn.execute(
                sql.SQL("DROP SCHEMA IF EXISTS {} CASCADE").format(sql.Identifier(schema))
            )
            await conn.close()


async def test_runtime_restart_rejects_missing_cells_currentness_policy() -> None:
    if not _DSN:
        pytest.skip("BRAIN_TEST_DSN not set")

    schema = f"cell_source_runtime_cells_policy_{uuid4().hex}"
    store = PostgresBrainStore(
        dsn=_DSN,
        pool_min_size=1,
        pool_max_size=1,
        schema=schema,
    )
    conn: AsyncConnection | None = None
    try:
        with pre_graph_bootstrap():
            await store.ensure_schema(vector_dim=8, allow_canonical_lifecycle_bootstrap=True)
        await store.close()
        conn = await AsyncConnection.connect(_DSN, autocommit=True)
        _ = await conn.execute(
            sql.SQL("SET search_path TO {}, public").format(sql.Identifier(schema))
        )
        _ = await conn.execute("DROP POLICY cells_tenant_isolation_select ON cells")

        with pytest.raises(
            RaiseException,
            match="malformed canonical lifecycle blocks runtime bootstrap",
        ):
            _ = await conn.execute(
                build_document_clean_start_preflight_sql(allow_existing_canonical_lifecycle=True)
            )
    finally:
        await store.close()
        if conn is None:
            conn = await AsyncConnection.connect(_DSN, autocommit=True)
        _ = await conn.execute(
            sql.SQL("DROP SCHEMA IF EXISTS {} CASCADE").format(sql.Identifier(schema))
        )
        await conn.close()


async def test_runtime_and_migration_reject_empty_partial_lifecycle_table() -> None:
    if not _DSN:
        pytest.skip("BRAIN_TEST_DSN not set")

    conn = await AsyncConnection.connect(_DSN, autocommit=True)
    try:
        for allow_existing in (True, False):
            schema = f"cell_source_empty_partial_{uuid4().hex}"
            _ = await conn.execute(
                sql.SQL("CREATE SCHEMA {}; SET search_path TO {}, public").format(
                    sql.Identifier(schema), sql.Identifier(schema)
                )
            )
            _ = await conn.execute("CREATE TABLE cell_sources (source_id TEXT PRIMARY KEY)")

            with pytest.raises(
                RaiseException,
                match="legacy source inventory blocks canonical clean start",
            ):
                _ = await conn.execute(
                    build_document_clean_start_preflight_sql(
                        allow_existing_canonical_lifecycle=allow_existing
                    )
                )
            assert await (
                await conn.execute("SELECT to_regclass('cell_source_revisions')")
            ).fetchone() == (None,)
            _ = await conn.execute(
                sql.SQL("DROP SCHEMA IF EXISTS {} CASCADE").format(sql.Identifier(schema))
            )
    finally:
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


async def test_upgrade_rejects_preexisting_source_inventory() -> None:
    if not _DSN:
        pytest.skip("BRAIN_TEST_DSN not set")

    schema = f"cell_source_absence_{uuid4().hex}"
    conn = await AsyncConnection.connect(_DSN, autocommit=True)
    try:
        _ = await conn.execute(
            sql.SQL("CREATE SCHEMA {}; SET search_path TO {}, public").format(
                sql.Identifier(schema),
                sql.Identifier(schema),
            )
        )
        _ = await conn.execute("CREATE TABLE cell_sources (source_family TEXT NOT NULL)")
        _ = await conn.execute("INSERT INTO cell_sources VALUES ('document')")

        with pytest.raises(
            RaiseException,
            match="legacy source inventory blocks canonical clean start",
        ):
            _ = await conn.execute(_migration_operations()[0])
    finally:
        _ = await conn.execute(
            sql.SQL("DROP SCHEMA IF EXISTS {} CASCADE").format(sql.Identifier(schema))
        )
        await conn.close()


async def test_upgrade_rejects_legacy_documentation_cell_before_schema_ddl() -> None:
    if not _DSN:
        pytest.skip("BRAIN_TEST_DSN not set")

    schema = f"cell_source_legacy_document_{uuid4().hex}"
    conn = await AsyncConnection.connect(_DSN, autocommit=True)
    try:
        _ = await conn.execute(
            sql.SQL("CREATE SCHEMA {}; SET search_path TO {}, public").format(
                sql.Identifier(schema),
                sql.Identifier(schema),
            )
        )
        _ = await conn.execute(
            """
            CREATE TABLE cells (
                id TEXT PRIMARY KEY,
                tenant_id TEXT NOT NULL,
                cell_kind TEXT NOT NULL,
                source_type TEXT NULL
            )
            """
        )
        _ = await conn.execute(
            """
            INSERT INTO cells (id, tenant_id, cell_kind, source_type)
            VALUES ('legacy-document', '_doc', 'documentation', 'documentation')
            """
        )
        _ = await conn.execute("ALTER TABLE cells ENABLE ROW LEVEL SECURITY")
        _ = await conn.execute("ALTER TABLE cells FORCE ROW LEVEL SECURITY")
        _ = await conn.execute(
            """
            CREATE POLICY legacy_document_tenant_isolation ON cells
            USING (
                tenant_id = current_setting('app.current_tenant', true)
                OR current_setting('app.current_tenant', true) = '*'
            )
            """
        )

        with pytest.raises(
            RaiseException,
            match="legacy documentation cells block canonical clean start",
        ):
            for statement in _migration_operations():
                _ = await conn.execute(statement)

        source_columns = await (
            await conn.execute(
                """
                SELECT column_name FROM information_schema.columns
                WHERE table_schema = current_schema()
                  AND table_name = 'cells'
                  AND column_name IN ('source_id', 'source_revision_id', 'source_record_key')
                """
            )
        ).fetchall()
        assert source_columns == []
        assert await (await conn.execute("SELECT to_regclass('cell_sources')")).fetchone() == (
            None,
        )
    finally:
        _ = await conn.execute(
            sql.SQL("DROP SCHEMA IF EXISTS {} CASCADE").format(sql.Identifier(schema))
        )
        await conn.close()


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

        assert await (
            await conn.execute("SELECT obj_description('cell_sources'::regclass, 'pg_class')")
        ).fetchone() == ("contextunity:canonical-document-clean-start/v1",)

        column_rows = await (
            await conn.execute(
                """
                SELECT column_name, udt_name
                FROM information_schema.columns
                WHERE table_schema = current_schema()
                  AND table_name = 'cells'
                  AND column_name IN ('source_id', 'source_revision_id', 'source_record_key')
                ORDER BY column_name
                """
            )
        ).fetchall()
        assert column_rows == [
            ("source_id", "text"),
            ("source_record_key", "text"),
            ("source_revision_id", "uuid"),
        ]
        manifest_column_rows = await (
            await conn.execute(
                """
                SELECT column_name, udt_name
                FROM information_schema.columns
                WHERE table_schema = current_schema()
                  AND table_name = 'cell_source_revision_cells'
                  AND column_name IN (
                      'reference_label', 'reference_locator', 'reference_anchor', 'adapter_detail'
                  )
                ORDER BY column_name
                """
            )
        ).fetchall()
        assert manifest_column_rows == [
            ("adapter_detail", "bytea"),
            ("reference_anchor", "text"),
            ("reference_label", "text"),
            ("reference_locator", "text"),
        ]

        policy_rows = await (
            await conn.execute(
                """
                SELECT policyname, COALESCE(qual, ''), COALESCE(with_check, '')
                FROM pg_policies
                WHERE schemaname = current_schema() AND tablename = 'cells'
                ORDER BY policyname
                """
            )
        ).fetchall()
        policies = {
            str(name): (str(qual), str(with_check)) for name, qual, with_check in policy_rows
        }
        assert set(policies) == {
            "cells_source_purge_select",
            "cells_tenant_isolation_delete",
            "cells_tenant_isolation_insert",
            "cells_tenant_isolation_select",
            "cells_tenant_isolation_update",
        }
        select_using, _ = policies["cells_tenant_isolation_select"]
        assert "cell_source_revision_cells" in select_using
        assert "current_revision_id" in select_using
        assert "current_source.state = 'active'" in select_using
        purge_select_using, _ = policies["cells_source_purge_select"]
        assert "source_purge_authorized" in purge_select_using
        assert "app.current_tenant" in purge_select_using
        update_using, update_with_check = policies["cells_tenant_isolation_update"]
        assert "cell_source_revision_cells current_manifest" in update_using
        assert "current_source.state = 'active'" in update_using
        assert "cell_source_revision_cells current_manifest" in update_with_check
        assert "current_source.state = 'active'" in update_with_check

        cells_contract = await (
            await conn.execute(
                """
                SELECT column_name, is_nullable, column_default
                FROM information_schema.columns
                WHERE table_schema = current_schema()
                  AND table_name = 'cells'
                  AND column_name IN ('content_hash', 'visibility')
                ORDER BY column_name
                """
            )
        ).fetchall()
        assert cells_contract == [
            ("content_hash", "NO", None),
            ("visibility", "NO", "'tenant'::text"),
        ]

        for lifecycle_table in (
            "cell_sources",
            "cell_source_revisions",
            "cell_source_revision_cells",
        ):
            privileges = await (
                await conn.execute(
                    """
                    SELECT
                        has_table_privilege('brain_admin', %s, 'SELECT'),
                        has_table_privilege('brain_admin', %s, 'INSERT'),
                        has_table_privilege('brain_admin', %s, 'UPDATE'),
                        has_table_privilege('brain_admin', %s, 'DELETE')
                    """,
                    tuple(f"{schema}.{lifecycle_table}" for _ in range(4)),
                )
            ).fetchone()
            assert privileges == (True, False, False, False)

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
            assert await (
                await conn.execute("SELECT COUNT(*) FROM cells WHERE id = 'managed-cell'")
            ).fetchone() == (1,)
            with pytest.raises(
                RaiseException,
                match="source-managed Cell mutation requires lifecycle replacement",
            ):
                _ = await conn.execute(
                    "UPDATE cells SET content = 'unauthorized active rewrite' "
                    "WHERE id = 'managed-cell'"
                )
            with pytest.raises(
                RaiseException,
                match="source-managed Cell mutation requires lifecycle replacement",
            ):
                _ = await conn.execute(
                    "UPDATE cells SET struct_data = '{\"forged\": true}'::jsonb "
                    "WHERE id = 'managed-cell'"
                )
            updated = await conn.execute(
                "UPDATE cells SET embedding = 'current embedding' WHERE id = 'managed-cell'"
            )
            assert updated.rowcount == 1
            _ = await conn.execute(
                """
                INSERT INTO cells (
                    id, tenant_id, user_id, visibility, content, content_hash
                ) VALUES (
                    'cell-a', 'tenant-a', 'user-a', 'tenant',
                    'standalone cell', 'sha256:standalone-cell'
                )
                """
            )
            inserted_source = await conn.execute(
                """
                INSERT INTO cell_sources (
                    source_id, tenant_id, user_id, identity_hash, source_family,
                    ingestion_kind, source_key, scope_path, visibility,
                    owner_source_type, state, revision_number
                ) VALUES (
                    'source-b', 'tenant-a', 'user-a', 'source-b-hash', 'ingestion',
                    'knowledge', 'source-b', 'tenant_a.source_b', 'tenant',
                    'migration-test', 'active', 0
                )
                """
            )
            assert inserted_source.rowcount == 1
            transitioned_source = await conn.execute(
                """
                UPDATE cell_sources
                SET state = 'deleted', deleted_at = now(), updated_at = now()
                WHERE source_id = 'source-b'
                """
            )
            assert transitioned_source.rowcount == 1
            assert await (
                await conn.execute(
                    "SELECT state, deleted_at IS NOT NULL FROM cell_sources "
                    "WHERE source_id = 'source-b'"
                )
            ).fetchone() == ("deleted", True)
            for forbidden_update in (
                "UPDATE cell_sources SET identity_hash = 'rewritten-hash' "
                "WHERE source_id = 'source-a'",
                "UPDATE cell_sources SET source_key = 'rewritten-key' WHERE source_id = 'source-a'",
            ):
                with pytest.raises(InsufficientPrivilege):
                    _ = await conn.execute(forbidden_update)
            assert await (
                await conn.execute("SELECT COUNT(*) FROM cells WHERE id = 'managed-cell'")
            ).fetchone() == (1,)
            _ = await conn.execute("SELECT set_config('app.current_user', 'user-b', false)")
            assert await (
                await conn.execute("SELECT COUNT(*) FROM cells WHERE id = 'cell-a'")
            ).fetchone() == (1,)
            assert await (
                await conn.execute("SELECT COUNT(*) FROM cell_sources WHERE source_id = 'source-a'")
            ).fetchone() == (1,)
            assert await (
                await conn.execute(
                    "SELECT COUNT(*) FROM cell_source_revisions WHERE source_id = 'source-a'"
                )
            ).fetchone() == (1,)
            assert await (
                await conn.execute(
                    "SELECT COUNT(*) FROM cell_source_revision_cells WHERE source_id = 'source-a'"
                )
            ).fetchone() == (1,)
            _ = await conn.execute("SELECT set_config('app.current_user', 'user-a', false)")
            with pytest.raises(
                RaiseException,
                match="source-managed Cell mutation requires lifecycle replacement",
            ):
                _ = await conn.execute(
                    "UPDATE cells SET content = 'unauthorized rewrite' WHERE id = 'managed-cell'"
                )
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
        _ = await conn.execute(
            "UPDATE cell_sources SET visibility = 'user' WHERE source_id = 'source-a'"
        )
        _ = await conn.execute("SET ROLE brain_app")
        try:
            _ = await conn.execute("SELECT set_config('app.current_tenant', 'tenant-a', false)")
            _ = await conn.execute("SELECT set_config('app.current_user', 'user-b', false)")
            assert await (
                await conn.execute(
                    "SELECT COUNT(*) FROM cell_source_revisions WHERE source_id = 'source-a'"
                )
            ).fetchone() == (0,)
            assert await (
                await conn.execute(
                    "SELECT COUNT(*) FROM cell_source_revision_cells WHERE source_id = 'source-a'"
                )
            ).fetchone() == (0,)
            _ = await conn.execute("SELECT set_config('app.current_user', 'user-a', false)")
            assert await (
                await conn.execute(
                    "SELECT COUNT(*) FROM cell_source_revisions WHERE source_id = 'source-a'"
                )
            ).fetchone() == (1,)
            assert await (
                await conn.execute(
                    "SELECT COUNT(*) FROM cell_source_revision_cells WHERE source_id = 'source-a'"
                )
            ).fetchone() == (1,)
        finally:
            _ = await conn.execute("RESET ROLE")
    finally:
        _ = await conn.execute("RESET ROLE")
        _ = await conn.execute(
            sql.SQL("DROP SCHEMA IF EXISTS {} CASCADE").format(sql.Identifier(schema))
        )
        await conn.close()
