"""Per-field live mutation proofs for the PostgreSQL v1 catalog.

Each mutation alters one specific projected field and proves that the strict
raw catalog comparison rejects it without writing catalog or data.
"""

from __future__ import annotations

from pathlib import Path
from uuid import uuid4

import pytest
from psycopg import connect, sql

pytestmark = pytest.mark.integration_live

# Per-field mutations isolate one snapshot field each. Each must fail the strict
# catalog comparison and leave the database unchanged after the validator raises.
_FIELD_MUTATIONS = (
    (
        "role rolsuper flip",
        "ALTER ROLE brain_app SUPERUSER",
    ),
    (
        "role rolcreaterole flip",
        "ALTER ROLE brain_app CREATEROLE",
    ),
    (
        "role rolcreatedb flip",
        "ALTER ROLE brain_app CREATEDB",
    ),
    (
        "role rolconfig",
        "ALTER ROLE brain_app SET application_name TO 'catalog-proof'",
    ),
    (
        "role rolcanlogin flip",
        "ALTER ROLE brain_app LOGIN",
    ),
    (
        "role rolbypassrls",
        "ALTER ROLE brain_admin NOBYPASSRLS",
    ),
    (
        "relation relforcerowsecurity",
        "ALTER TABLE cells NO FORCE ROW LEVEL SECURITY",
    ),
    (
        "membership admin_option",
        "GRANT brain_admin TO brain_app WITH ADMIN OPTION",
    ),
    (
        "index indisvalid",
        "UPDATE pg_index SET indisvalid = FALSE "
        "WHERE indexrelid = 'cells_source_revision_idx'::regclass",
    ),
    (
        "index indisready",
        "UPDATE pg_index SET indisready = FALSE "
        "WHERE indexrelid = 'cells_source_revision_idx'::regclass",
    ),
    (
        "index uniqueness predicate",
        "DROP INDEX cells_tenant_id_uq CASCADE; "
        "CREATE UNIQUE INDEX cells_tenant_id_catalog_unique "
        "ON cells (tenant_id, id) WHERE tenant_id <> ''",
    ),
    (
        "function kind",
        "CREATE PROCEDURE catalog_kind_mutation(IN value integer) LANGUAGE sql AS $$ SELECT value $$",
    ),
    (
        "function body",
        "CREATE FUNCTION catalog_body_mutation() RETURNS integer LANGUAGE sql AS $$ SELECT 2 $$",
    ),
    (
        "function owner change",
        "ALTER FUNCTION reject_graph_enrichment_immutable_update() OWNER TO brain_app",
    ),
    (
        "function signature rename",
        "ALTER FUNCTION reject_graph_enrichment_immutable_update() "
        "RENAME TO reject_graph_enrichment_immutable_update_catalog_rename",
    ),
    (
        "trigger initial timing",
        "CREATE CONSTRAINT TRIGGER cells_catalog_initially_deferred_trigger AFTER UPDATE ON cells "
        "DEFERRABLE INITIALLY DEFERRED FOR EACH ROW "
        "EXECUTE FUNCTION reject_graph_enrichment_immutable_update()",
    ),
    (
        "trigger enabled flip",
        "ALTER TABLE cells DISABLE TRIGGER cells_source_managed_immutable_guard",
    ),
    (
        "trigger deferrability flip",
        "DROP TRIGGER cells_source_managed_immutable_guard ON cells; "
        "CREATE CONSTRAINT TRIGGER cells_source_managed_immutable_guard "
        "AFTER UPDATE ON cells DEFERRABLE INITIALLY IMMEDIATE "
        "FOR EACH ROW EXECUTE FUNCTION reject_source_managed_cell_payload_update()",
    ),
    (
        "constraint initial timing flip",
        "ALTER TABLE cells ALTER CONSTRAINT cells_source_revision_fk "
        "DEFERRABLE INITIALLY IMMEDIATE",
    ),
    (
        "constraint deferrability flip",
        "ALTER TABLE cells ALTER CONSTRAINT cells_source_revision_fk NOT DEFERRABLE",
    ),
)


def test_per_field_catalog_mutations_fail_without_validator_write(
    live_dsn: str, brain_root: Path, catalog_live_support
) -> None:
    """Each projected catalog field, when mutated alone, fails validation."""
    del brain_root
    database = f"brain_v1_fields_{uuid4().hex}"
    admin_dsn = catalog_live_support.database_dsn(live_dsn, "postgres")
    db_dsn = catalog_live_support.database_dsn(live_dsn, database)
    with connect(admin_dsn, autocommit=True) as admin:
        admin.execute(sql.SQL("CREATE DATABASE {}").format(sql.Identifier(database)))
    try:
        catalog_live_support.upgrade_clean_database(db_dsn)
        with connect(db_dsn, autocommit=True) as connection:
            connection.execute("SET search_path TO brain, public")
            catalog_live_support.validate_catalog(connection)
            for dimension, mutation in _FIELD_MUTATIONS:
                catalog_live_support.assert_rejected_without_validator_write(
                    connection, dimension, mutation
                )
    finally:
        with connect(admin_dsn, autocommit=True) as admin:
            catalog_live_support.assert_no_disposable_database_sessions(admin, database)
            admin.execute(sql.SQL("DROP DATABASE IF EXISTS {}").format(sql.Identifier(database)))
