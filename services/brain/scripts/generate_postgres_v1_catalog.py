"""Generate the checked-in v1 PostgreSQL catalog from canonical DDL owners."""

from __future__ import annotations

import argparse
import json
from hashlib import sha256
from pathlib import Path
from uuid import uuid4

from psycopg import Connection, connect, sql

from contextunity.brain.storage.postgres._schema_catalog_snapshot import (
    POSTGRESQL_MAJOR,
    VECTOR_DIMENSION,
    Catalog,
    catalog_ddl_digest,
    catalog_from_json_text,
    catalog_snapshot_select_sql,
    normalize_catalog_bootstrap_owner,
)
from contextunity.brain.storage.postgres.schema import (
    build_extension_sql,
    build_rls_sql,
    build_schema_sql,
)

_BRAIN_ROOT = Path(__file__).resolve().parents[1]
_ARTIFACT = _BRAIN_ROOT / "src/contextunity/brain/storage/postgres/_schema_v1_catalog_artifact.json"


def _database_dsn(dsn: str, database: str) -> str:
    """Return the supplied PostgreSQL DSN pointed at ``database``."""
    return f"{dsn.rsplit('/', 1)[0]}/{database}"


def _snapshot(connection: Connection[tuple[str]]) -> Catalog:
    """Read raw PostgreSQL catalog rows using the runtime validator projection."""
    row = connection.execute(catalog_snapshot_select_sql().encode()).fetchone()
    if row is None:
        raise RuntimeError("PostgreSQL catalog snapshot query returned no JSON text")
    return normalize_catalog_bootstrap_owner(catalog_from_json_text(row[0]))


def _require_postgresql_16(connection: Connection[tuple[str]]) -> None:
    """Reject generation on any server outside the artifact's deparse contract."""
    row = connection.execute("SHOW server_version_num").fetchone()
    if row is None or not row[0].isdecimal() or int(row[0]) // 10000 != POSTGRESQL_MAJOR:
        raise RuntimeError(f"PostgreSQL v1 catalog generation requires major {POSTGRESQL_MAJOR}")


def _artifact_source(catalog: Catalog) -> str:
    """Render canonical data with independent artifact-integrity provenance."""
    payload = {
        "schema": "contextunity.brain.postgres-v1-catalog/v1",
        "catalog": catalog,
        "ddl_digest": catalog_ddl_digest(),
    }
    encoded = json.dumps(payload, separators=(",", ":"), sort_keys=True)
    return (
        json.dumps(
            {**payload, "integrity_digest": sha256(encoded.encode()).hexdigest()},
            separators=(",", ":"),
            sort_keys=True,
        )
        + "\n"
    )


def _canonical_v1_statements() -> tuple[str, ...]:
    """Return the exact extension, schema, and RLS statements owned by v1."""
    return (
        *build_extension_sql(),
        *build_schema_sql(vector_dim=VECTOR_DIMENSION),
        *build_rls_sql(),
    )


def _install_canonical_v1(connection: Connection[tuple[str]], schema: str) -> None:
    """Install the one canonical v1 schema without an artifact validation cycle."""
    connection.execute(sql.SQL("CREATE SCHEMA IF NOT EXISTS {}").format(sql.Identifier(schema)))
    connection.execute(sql.SQL("SET search_path TO {}, public").format(sql.Identifier(schema)))
    for statement in _canonical_v1_statements():
        connection.execute(statement.encode())


def generate(dsn: str, output: Path = _ARTIFACT) -> None:
    """Create a disposable database, directly install v1, and write its catalog."""
    database = f"brain_catalog_{uuid4().hex}"
    schema = "brain"
    admin_dsn = _database_dsn(dsn, "postgres")
    database_dsn = _database_dsn(dsn, database)
    with connect(admin_dsn, autocommit=True) as admin:
        _require_postgresql_16(admin)
        admin.execute(sql.SQL("CREATE DATABASE {}").format(sql.Identifier(database)))
    try:
        with connect(database_dsn, autocommit=True) as connection:
            _install_canonical_v1(connection, schema)
            connection.execute("SET standard_conforming_strings TO on")
            connection.execute("SET bytea_output TO hex")
            output.write_text(_artifact_source(_snapshot(connection)), encoding="utf-8")
    finally:
        with connect(admin_dsn, autocommit=True) as admin:
            admin.execute(sql.SQL("DROP DATABASE IF EXISTS {}").format(sql.Identifier(database)))


def main() -> None:
    """Parse explicit test DSN and generate the canonical artifact."""
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--dsn", required=True, help="Disposable PostgreSQL admin DSN")
    parser.add_argument("--output", type=Path, default=_ARTIFACT)
    arguments = parser.parse_args()
    generate(arguments.dsn, arguments.output)


if __name__ == "__main__":
    main()
