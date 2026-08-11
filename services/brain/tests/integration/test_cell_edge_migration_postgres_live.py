"""Live PostgreSQL proof for the destructive offline CellEdge cutover."""

from __future__ import annotations

import importlib.util
from pathlib import Path
from types import SimpleNamespace
from uuid import uuid4

import pytest
from contextunity.core.cell_edges import (
    CellEdgeReviewInput,
    CellRelation,
    CreateCellEdgeMutation,
    CreateCellEdgesInput,
    ReviseCellEdgeMutation,
    ReviseCellEdgesInput,
)

from contextunity.brain.storage.cell_edge_migration import migrate_postgres_legacy_cell_edges
from contextunity.brain.storage.postgres import PostgresBrainStore


@pytest.mark.usefixtures("brain_test_dsn")
def test_cell_source_ref_cutover_backfills_and_drops_legacy_column(
    brain_test_dsn: str,
) -> None:
    from psycopg import connect, sql

    migration_path = (
        Path(__file__).resolve().parents[2]
        / "migrations"
        / "versions"
        / "0029_cell_source_ref_cutover.py"
    )
    spec = importlib.util.spec_from_file_location("_cell_source_ref_cutover_live", migration_path)
    assert spec is not None and spec.loader is not None
    migration = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(migration)
    assert migration.down_revision == "0027_udb_cell_edge_mutation"

    schema = f"cell_source_ref_cutover_{uuid4().hex}"
    with connect(brain_test_dsn, autocommit=True) as db:
        with db.cursor() as cur:
            cur.execute(sql.SQL("CREATE SCHEMA {}").format(sql.Identifier(schema)))
            cur.execute(sql.SQL("SET search_path TO {}, public").format(sql.Identifier(schema)))
            migration.op = SimpleNamespace(execute=cur.execute)
            try:
                cur.execute(
                    "CREATE TABLE cells "
                    "(id TEXT PRIMARY KEY, source_id TEXT NULL, source_ref TEXT NULL)"
                )
                cur.execute("CREATE INDEX cells_source_id_idx ON cells (source_id)")
                cur.execute(
                    "CREATE INDEX cells_source_id_partial_idx ON cells (source_id) "
                    "WHERE source_id IS NOT NULL"
                )
                cur.execute(
                    "CREATE INDEX cells_source_id_expression_idx ON cells ((lower(source_id)))"
                )
                cur.execute("INSERT INTO cells VALUES ('cell-1', 'legacy-provenance', NULL)")

                migration.upgrade()
                migration.upgrade()

                cur.execute(
                    "SELECT column_name FROM information_schema.columns "
                    "WHERE table_schema = %s AND table_name = 'cells' "
                    "ORDER BY column_name",
                    (schema,),
                )
                assert [row[0] for row in cur.fetchall()] == ["id", "source_ref"]
                cur.execute(
                    "SELECT indexname FROM pg_indexes "
                    "WHERE schemaname = %s AND indexname = ANY(%s) ORDER BY indexname",
                    (
                        schema,
                        [
                            "cells_source_id_idx",
                            "cells_source_id_partial_idx",
                            "cells_source_id_expression_idx",
                        ],
                    ),
                )
                assert cur.fetchall() == []
                cur.execute("SELECT source_ref FROM cells")
                assert cur.fetchone() == ("legacy-provenance",)
                with pytest.raises(RuntimeError, match="irreversible"):
                    migration.downgrade()
            finally:
                cur.execute(
                    sql.SQL("DROP SCHEMA IF EXISTS {} CASCADE").format(sql.Identifier(schema))
                )


@pytest.mark.usefixtures("brain_test_dsn")
def test_cell_visibility_rls_migration_installs_split_policies(
    brain_test_dsn: str,
) -> None:
    from psycopg import connect, sql
    from psycopg.errors import InsufficientPrivilege

    migration_path = (
        Path(__file__).resolve().parents[2]
        / "migrations"
        / "versions"
        / "0030_cell_visibility_rls.py"
    )
    spec = importlib.util.spec_from_file_location("_cell_visibility_rls_live", migration_path)
    assert spec is not None and spec.loader is not None
    migration = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(migration)
    assert migration.down_revision == "0029_cell_source_ref_cutover"

    schema = f"cell_visibility_rls_{uuid4().hex}"
    with connect(brain_test_dsn, autocommit=True) as db:
        with db.cursor() as cur:
            cur.execute(sql.SQL("CREATE SCHEMA {}").format(sql.Identifier(schema)))
            cur.execute(sql.SQL("SET search_path TO {}, public").format(sql.Identifier(schema)))
            migration.op = SimpleNamespace(execute=cur.execute)
            try:
                cur.execute(
                    """
                    CREATE TABLE cells (
                        id TEXT PRIMARY KEY,
                        tenant_id TEXT NOT NULL,
                        user_id TEXT NULL,
                        cell_kind TEXT,
                        source_type TEXT,
                        source_ref TEXT,
                        title TEXT,
                        content TEXT,
                        struct_data JSONB,
                        keywords_text TEXT,
                        content_hash TEXT,
                        scope_path LTREE,
                        embedding VECTOR(1536),
                        updated_at TIMESTAMPTZ,
                        confidence DOUBLE PRECISION,
                        visibility TEXT NOT NULL
                    )
                    """
                )
                private_id = str(uuid4())
                tenant_visible_id = str(uuid4())
                cur.execute(
                    "INSERT INTO cells (id, tenant_id, user_id, visibility) "
                    "VALUES (%s, 'tenant-a', NULL, 'private'), "
                    "(%s, 'tenant-a', NULL, 'tenant')",
                    (private_id, tenant_visible_id),
                )
                cur.execute(
                    sql.SQL("GRANT USAGE ON SCHEMA {} TO brain_app").format(sql.Identifier(schema))
                )
                migration.upgrade()

                cur.execute(
                    "SELECT policyname, cmd FROM pg_policies "
                    "WHERE schemaname = %s AND tablename = 'cells' ORDER BY policyname",
                    (schema,),
                )
                assert cur.fetchall() == [
                    ("cells_tenant_isolation_delete", "DELETE"),
                    ("cells_tenant_isolation_insert", "INSERT"),
                    ("cells_tenant_isolation_select", "SELECT"),
                    ("cells_tenant_isolation_update", "UPDATE"),
                ]
                cur.execute(
                    "SELECT relrowsecurity, relforcerowsecurity FROM pg_class "
                    "WHERE oid = 'cells'::regclass"
                )
                assert cur.fetchone() == (True, True)
                cur.execute("SET ROLE brain_app")
                cur.execute("SELECT set_config('app.current_tenant', 'tenant-a', false)")
                cur.execute("SELECT set_config('app.current_user', 'named-user', false)")
                cur.execute("SELECT id FROM cells WHERE id = %s", (private_id,))
                assert cur.fetchall() == []
                cur.execute(
                    "UPDATE cells SET content = 'hijacked' WHERE id = %s RETURNING id",
                    (private_id,),
                )
                assert cur.fetchall() == []
                cur.execute("DELETE FROM cells WHERE id = %s RETURNING id", (private_id,))
                assert cur.fetchall() == []
                cur.execute("SELECT id FROM cells WHERE id = %s", (tenant_visible_id,))
                assert cur.fetchall() == [(tenant_visible_id,)]
                with pytest.raises(InsufficientPrivilege):
                    cur.execute(
                        "UPDATE cells SET content = 'hijacked' WHERE id = %s RETURNING id",
                        (tenant_visible_id,),
                    )
                cur.execute(
                    "DELETE FROM cells WHERE id = %s RETURNING id",
                    (tenant_visible_id,),
                )
                assert cur.fetchall() == []
                for forbidden_user_id in (None, "other-user"):
                    with pytest.raises(InsufficientPrivilege):
                        cur.execute(
                            "INSERT INTO cells (id, tenant_id, user_id, visibility) "
                            "VALUES (%s, 'tenant-a', %s, 'tenant')",
                            (str(uuid4()), forbidden_user_id),
                        )
                cur.execute("RESET ROLE")
                with pytest.raises(RuntimeError, match="irreversible"):
                    migration.downgrade()
            finally:
                cur.execute("RESET ROLE")
                cur.execute(
                    sql.SQL("DROP SCHEMA IF EXISTS {} CASCADE").format(sql.Identifier(schema))
                )


@pytest.mark.usefixtures("brain_test_dsn")
@pytest.mark.asyncio
async def test_postgres_legacy_cell_edges_are_reconciled_offline(
    brain_test_dsn: str, tmp_path: Path
) -> None:
    from psycopg import connect, sql
    from psycopg.conninfo import make_conninfo

    schema = f"cell_edge_migration_{uuid4().hex}"
    operator_role = f"cell_edge_migrator_{uuid4().hex}"
    source, target = uuid4(), uuid4()
    with connect(brain_test_dsn, autocommit=True) as db:
        with db.cursor() as cur:
            cur.execute(
                sql.SQL("CREATE ROLE {} NOLOGIN NOBYPASSRLS").format(sql.Identifier(operator_role))
            )
            cur.execute(sql.SQL("GRANT {} TO CURRENT_USER").format(sql.Identifier(operator_role)))
            cur.execute(sql.SQL("CREATE SCHEMA {} ").format(sql.Identifier(schema)))
            cur.execute(sql.SQL("SET search_path TO {}, public").format(sql.Identifier(schema)))
            cur.execute(
                "CREATE TABLE cells ("
                "id TEXT PRIMARY KEY, tenant_id TEXT NOT NULL, user_id TEXT NULL, "
                "cell_kind TEXT NOT NULL, source_type TEXT NULL, source_id TEXT NULL, "
                "source_revision_id UUID NULL, source_record_key TEXT NULL, source_ref TEXT NULL, "
                "title TEXT NULL, content TEXT NOT NULL, "
                "struct_data JSONB NOT NULL DEFAULT '{}'::jsonb, "
                "scope_path LTREE NULL, content_hash TEXT NOT NULL, "
                "confidence DOUBLE PRECISION NOT NULL DEFAULT 0.5, "
                "visibility TEXT NOT NULL DEFAULT 'tenant', "
                "created_at TIMESTAMPTZ NOT NULL DEFAULT now(), "
                "updated_at TIMESTAMPTZ NOT NULL DEFAULT now())"
            )
            cur.execute("CREATE UNIQUE INDEX cells_tenant_id_uq ON cells (tenant_id, id)")
            cur.execute(
                "CREATE TABLE cell_sources ("
                "tenant_id TEXT NOT NULL, source_id TEXT NOT NULL, current_revision_id UUID NULL, "
                "state TEXT NOT NULL, PRIMARY KEY (tenant_id, source_id))"
            )
            cur.execute(
                "CREATE TABLE cell_source_revision_cells ("
                "tenant_id TEXT NOT NULL, source_id TEXT NOT NULL, revision_id UUID NOT NULL, "
                "cell_id TEXT NOT NULL, record_key TEXT NOT NULL, content_hash TEXT NOT NULL)"
            )
            cur.execute(
                "SELECT table_name, column_name, udt_name "
                "FROM information_schema.columns "
                "WHERE table_schema = current_schema() "
                "AND ((table_name = 'cells' AND column_name IN "
                "('source_id', 'source_revision_id', 'source_record_key')) "
                "OR (table_name IN ('cell_sources', 'cell_source_revision_cells') "
                "AND column_name = 'source_id'))"
            )
            assert set(cur.fetchall()) == {
                ("cells", "source_id", "text"),
                ("cells", "source_revision_id", "uuid"),
                ("cells", "source_record_key", "text"),
                ("cell_sources", "source_id", "text"),
                ("cell_source_revision_cells", "source_id", "text"),
            }
            cur.execute(
                "CREATE TABLE cell_aliases (tenant_id TEXT, alias TEXT, node_id TEXT, PRIMARY KEY (tenant_id, alias))"
            )
            cur.execute(
                "CREATE TABLE cell_edges (tenant_id TEXT, source_id TEXT, target_id TEXT, relation TEXT, weight DOUBLE PRECISION, metadata JSONB, PRIMARY KEY (tenant_id, source_id, target_id, relation))"
            )
            cur.execute(
                "INSERT INTO cells "
                "(id, tenant_id, cell_kind, source_type, content, scope_path, content_hash) "
                "VALUES (%s, 'tenant-a', 'concept', 'manual', 'source', "
                "'project.alpha', 'sha256:" + "1" * 64 + "'), "
                "(%s, 'tenant-a', 'concept', 'manual', 'target', "
                "'project.alpha', 'sha256:" + "2" * 64 + "')",
                (source, target),
            )
            cur.execute(
                "INSERT INTO cell_edges VALUES ('tenant-a', %s, %s, 'SUPPORTS', 0.4, '{}'::jsonb)",
                (str(source), str(target)),
            )
            cur.execute(
                sql.SQL("ALTER SCHEMA {} OWNER TO {}").format(
                    sql.Identifier(schema), sql.Identifier(operator_role)
                )
            )
            for table in ("cells", "cell_aliases", "cell_edges"):
                cur.execute(
                    sql.SQL("ALTER TABLE {} OWNER TO {}").format(
                        sql.Identifier(table), sql.Identifier(operator_role)
                    )
                )
                cur.execute(
                    sql.SQL("ALTER TABLE {} ENABLE ROW LEVEL SECURITY").format(
                        sql.Identifier(table)
                    )
                )
                cur.execute(
                    sql.SQL("ALTER TABLE {} FORCE ROW LEVEL SECURITY").format(sql.Identifier(table))
                )
                cur.execute(
                    sql.SQL(
                        "CREATE POLICY {} ON {} USING "
                        "(current_setting('app.current_tenant', true) = '*' "
                        "AND current_setting('app.current_user', true) = '*') WITH CHECK "
                        "(current_setting('app.current_tenant', true) = '*' "
                        "AND current_setting('app.current_user', true) = '*')"
                    ).format(sql.Identifier(f"{table}_migration_operator"), sql.Identifier(table))
                )
    try:
        report = migrate_postgres_legacy_cell_edges(
            dsn=make_conninfo(brain_test_dsn, options=f"-c role={operator_role}"),
            schema=schema,
            backup_path=tmp_path / "backup.json",
            report_path=tmp_path / "report.json",
        )
        assert report["total"] == report["canonicalized"] == 1
        with connect(brain_test_dsn, autocommit=True) as db:
            with db.cursor() as cur:
                cur.execute(sql.SQL("SET search_path TO {}, public").format(sql.Identifier(schema)))
                cur.execute("SET LOCAL app.current_tenant = '*'")
                cur.execute("SELECT relation, origin FROM cell_edge_revisions")
                assert cur.fetchone() == ("SUPPORTS", "migration")
                cur.execute("SELECT current_revision_id FROM cell_edges")
                assert cur.fetchone() is not None
                cur.execute(
                    sql.SQL("GRANT USAGE ON SCHEMA {} TO brain_app").format(sql.Identifier(schema))
                )
                cur.execute(
                    sql.SQL(
                        "GRANT SELECT, INSERT, UPDATE, DELETE ON ALL TABLES "
                        "IN SCHEMA {} TO brain_app"
                    ).format(sql.Identifier(schema))
                )
                for table in ("cells", "cell_aliases", "cell_edges"):
                    cur.execute(
                        sql.SQL("ALTER TABLE {} DISABLE ROW LEVEL SECURITY").format(
                            sql.Identifier(table)
                        )
                    )

        store = PostgresBrainStore(
            dsn=brain_test_dsn,
            schema=schema,
            pool_min_size=1,
            pool_max_size=1,
        )
        try:
            create_request = CreateCellEdgesInput(
                tenant_id="tenant-a",
                mutations=(
                    CreateCellEdgeMutation(
                        command_id=uuid4(),
                        source_cell_id=target,
                        target_cell_id=source,
                        relation=CellRelation.SUPPORTS,
                        weight=0.5,
                        evidence_refs=(),
                        review=CellEdgeReviewInput(review_state="not_required"),
                    ),
                ),
            )
            created = await store.create_cell_edges(
                tenant_id="tenant-a",
                user_id=None,
                request=create_request,
            )
            projection = created.items[0].edge
            assert created.decision == "applied", created
            assert projection is not None

            revised = await store.revise_cell_edges(
                tenant_id="tenant-a",
                user_id=None,
                request=ReviseCellEdgesInput(
                    tenant_id="tenant-a",
                    mutations=(
                        ReviseCellEdgeMutation(
                            command_id=uuid4(),
                            edge_id=projection.edge_id,
                            expected_revision_id=projection.revision_id,
                            weight=0.75,
                            evidence_refs=(),
                            review=CellEdgeReviewInput(review_state="not_required"),
                        ),
                    ),
                ),
                allowed_relations=tuple(CellRelation),
            )
            assert revised.decision == "applied"
            assert revised.items[0].status == "revised"
        finally:
            await store.close()
    finally:
        with connect(brain_test_dsn, autocommit=True) as db:
            with db.cursor() as cur:
                cur.execute(
                    sql.SQL("DROP SCHEMA IF EXISTS {} CASCADE").format(sql.Identifier(schema))
                )
                cur.execute(
                    sql.SQL("REVOKE {} FROM CURRENT_USER").format(sql.Identifier(operator_role))
                )
                cur.execute(sql.SQL("DROP ROLE IF EXISTS {}").format(sql.Identifier(operator_role)))
