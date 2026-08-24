"""Shared live PostgreSQL catalog fixtures and helpers."""

from __future__ import annotations

import os
import subprocess
import sys
from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path

import pytest
from psycopg import Connection

from contextunity.brain.storage.postgres._schema_catalog_validation import (
    catalog_validation_query,
    validate_catalog_snapshot,
)

_BRAIN_ROOT = Path(__file__).resolve().parents[2]


@dataclass(frozen=True)
class CatalogLiveSupport:
    """Explicit live-catalog helpers shared by mutation-proof modules."""

    database_dsn: Callable[[str, str], str]
    validate_catalog: Callable[[Connection[tuple[str]]], None]
    assert_rejected_without_validator_write: Callable[[Connection[tuple[str]], str, str], None]
    upgrade_clean_database: Callable[[str], None]
    assert_no_disposable_database_sessions: Callable[[Connection[tuple[int]], str], None]


def database_dsn(dsn: str, database: str) -> str:
    return f"{dsn.rsplit('/', 1)[0]}/{database}"


def snapshot_catalog(connection: Connection[tuple[str]]) -> str:
    row = connection.execute(catalog_validation_query().encode()).fetchone()
    assert row is not None
    return row[0]


def validate_catalog(connection: Connection[tuple[str]]) -> None:
    validate_catalog_snapshot(snapshot_catalog(connection))


def database_state(connection: Connection[tuple[str]]) -> tuple[str, str]:
    """Capture catalog and durable data so validator writes cannot be hidden."""
    row = connection.execute(
        "SELECT COALESCE(jsonb_agg(jsonb_build_array(id::text, content_hash) ORDER BY id), "
        "'[]'::jsonb)::text FROM brain.cells"
    ).fetchone()
    assert row is not None and isinstance(row[0], str)
    return snapshot_catalog(connection), row[0]


def assert_rejected_without_validator_write(
    connection: Connection[tuple[str]], dimension: str, mutation: str
) -> None:
    clean_snapshot = snapshot_catalog(connection)
    prior_autocommit = connection.autocommit
    connection.autocommit = False
    try:
        connection.execute("BEGIN")
        try:
            connection.execute(mutation.encode())
            before_validation = database_state(connection)
            assert before_validation[0] != clean_snapshot, dimension
            with pytest.raises(
                (RuntimeError, ValueError),
                match="complete v1 catalog|unsupported server or session settings",
            ):
                validate_catalog(connection)
            assert database_state(connection) == before_validation, dimension
        finally:
            connection.execute("ROLLBACK")
    finally:
        connection.autocommit = prior_autocommit


def upgrade_clean_database(database_dsn: str) -> None:
    result = subprocess.run(
        [sys.executable, "-m", "alembic", "-c", "alembic.ini", "upgrade", "head"],
        cwd=_BRAIN_ROOT,
        env={**os.environ, "POSTGRES_DSN": database_dsn, "BRAIN_SCHEMA": "brain"},
        capture_output=True,
        text=True,
        check=False,
        timeout=45,
    )
    assert result.returncode == 0, result.stderr


def assert_no_disposable_database_sessions(admin: Connection[tuple[int]], database: str) -> None:
    assert admin.execute(
        "SELECT count(*) FROM pg_stat_activity WHERE datname = %s AND pid <> pg_backend_pid()",
        (database,),
    ).fetchone() == (0,)


@pytest.fixture
def live_dsn() -> str:
    dsn = (os.environ.get("BRAIN_TEST_DSN") or "").strip()
    if not dsn:
        pytest.skip("BRAIN_TEST_DSN not set")
    return dsn


@pytest.fixture
def brain_root() -> Path:
    return _BRAIN_ROOT


@pytest.fixture
def catalog_live_support() -> CatalogLiveSupport:
    return CatalogLiveSupport(
        database_dsn=database_dsn,
        validate_catalog=validate_catalog,
        assert_rejected_without_validator_write=assert_rejected_without_validator_write,
        upgrade_clean_database=upgrade_clean_database,
        assert_no_disposable_database_sessions=assert_no_disposable_database_sessions,
    )
