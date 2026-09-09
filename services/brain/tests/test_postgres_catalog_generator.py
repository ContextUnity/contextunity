"""Public-composition proof for the PostgreSQL v1 catalog generator."""

from __future__ import annotations

import json
from dataclasses import dataclass, field
from pathlib import Path

import pytest
from psycopg.sql import SQL, Composable, Identifier

from contextunity.brain.storage.postgres._schema_catalog_snapshot import (
    catalog_snapshot_select_sql,
)
from contextunity.brain.storage.postgres._schema_v1_catalog_artifact import (
    CATALOG_ARTIFACT,
    parse_catalog_artifact,
)
from contextunity.brain.storage.postgres.schema import (
    build_extension_sql,
    build_rls_sql,
    build_schema_sql,
)


@dataclass(frozen=True)
class RecordingCursor:
    row: tuple[str] | None = None

    def fetchone(self) -> tuple[str] | None:
        return self.row


@dataclass
class RecordingConnection:
    snapshot: str
    statements: list[bytes | str | Composable] = field(default_factory=list)

    def __enter__(self) -> RecordingConnection:
        return self

    def __exit__(
        self,
        exception_type: type[BaseException] | None,
        exception: BaseException | None,
        traceback: object | None,
    ) -> None:
        return None

    def execute(self, statement: bytes | str | Composable) -> RecordingCursor:
        self.statements.append(statement)
        if statement == "SHOW server_version_num":
            return RecordingCursor(("160001",))
        if statement == catalog_snapshot_select_sql().encode():
            return RecordingCursor((self.snapshot,))
        return RecordingCursor()


@dataclass
class RecordingConnectionFactory:
    snapshot: str
    connections: list[tuple[str, RecordingConnection]] = field(default_factory=list)

    def __call__(self, dsn: str, *, autocommit: bool) -> RecordingConnection:
        assert autocommit
        connection = RecordingConnection(self.snapshot)
        self.connections.append((dsn, connection))
        return connection


def test_generate_installs_canonical_ddl_and_writes_valid_artifact(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    """The public generator bootstraps v1 directly before writing its catalog."""
    import services.brain.scripts.generate_postgres_v1_catalog as generator

    dynamic_catalog = json.loads(
        json.dumps(CATALOG_ARTIFACT.catalog).replace("isolated_test", "contextunity")
    )
    dynamic_catalog["schema"] = [
        ["contextunity", "{contextunity=UC/contextunity,brain_app=U/contextunity}"]
    ]
    factory = RecordingConnectionFactory(json.dumps(dynamic_catalog, separators=(",", ":")))
    monkeypatch.setattr(generator, "connect", factory)
    output = tmp_path / "catalog.json"

    generator.generate("postgresql://brain:secret@localhost:5432/brain", output)

    assert len(factory.connections) == 3
    admin_dsn, create_database = factory.connections[0]
    database_dsn, installation = factory.connections[1]
    cleanup_dsn, drop_database = factory.connections[2]
    assert admin_dsn == cleanup_dsn == "postgresql://brain:secret@localhost:5432/postgres"
    assert database_dsn.startswith("postgresql://brain:secret@localhost:5432/brain_catalog_")
    assert create_database.statements[0] == "SHOW server_version_num"
    assert installation.statements[:2] == [
        SQL("CREATE SCHEMA IF NOT EXISTS {}").format(Identifier("brain")),
        SQL("SET search_path TO {}, public").format(Identifier("brain")),
    ]
    ddl_statements: list[bytes] = []
    for statement in installation.statements[2:-3]:
        assert isinstance(statement, bytes)
        ddl_statements.append(statement)
    assert tuple(statement.decode() for statement in ddl_statements) == (
        *build_extension_sql(),
        *build_schema_sql(vector_dim=768),
        *build_rls_sql(),
    )
    assert installation.statements[-3:-1] == [
        "SET standard_conforming_strings TO on",
        "SET bytea_output TO hex",
    ]
    assert installation.statements[-1] == catalog_snapshot_select_sql().encode()
    assert len(drop_database.statements) == 1
    assert (
        parse_catalog_artifact(output.read_text(encoding="utf-8")).catalog
        == CATALOG_ARTIFACT.catalog
    )
