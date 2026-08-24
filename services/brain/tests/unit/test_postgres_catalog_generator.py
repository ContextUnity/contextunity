"""Unit proofs for the direct PostgreSQL v1 catalog generator installer."""

from __future__ import annotations

from collections.abc import Callable
from pathlib import Path
from runpy import run_path
from typing import TypeGuard

from contextunity.brain.storage.postgres._schema_catalog_snapshot import VECTOR_DIMENSION
from contextunity.brain.storage.postgres.schema import (
    build_extension_sql,
    build_rls_sql,
    build_schema_sql,
)

_BRAIN_ROOT = Path(__file__).resolve().parents[2]
_GENERATOR = _BRAIN_ROOT / "scripts/generate_postgres_v1_catalog.py"


def _is_statement_owner(value: object) -> TypeGuard[Callable[[], tuple[str, ...]]]:
    return callable(value)


def _canonical_statements(namespace: dict[str, object]) -> tuple[str, ...]:
    installer_statements = namespace["_canonical_v1_statements"]
    assert _is_statement_owner(installer_statements)
    result = installer_statements()
    assert all(isinstance(statement, str) for statement in result)
    return result


def test_generator_derives_installer_statements_from_canonical_ddl_owners() -> None:
    """Generation uses precisely the extension, schema, then RLS v1 DDL owners."""
    generator = run_path(str(_GENERATOR))
    source = _GENERATOR.read_text(encoding="utf-8")

    assert _canonical_statements(generator) == (
        *build_extension_sql(),
        *build_schema_sql(vector_dim=VECTOR_DIMENSION),
        *build_rls_sql(),
    )
    assert "CREATE SCHEMA IF NOT EXISTS {}" in source
    assert "SET search_path TO {}, public" in source


def test_generator_has_no_alembic_or_runtime_validator_bypass() -> None:
    """Generation installs canonical DDL directly and never relaxes runtime checks."""
    source = _GENERATOR.read_text(encoding="utf-8")

    assert "subprocess" not in source
    assert "alembic" not in source.lower()
    assert "_schema_catalog_validation" not in source
    assert "catalog_validation_query" not in source
    assert "validate_catalog_snapshot" not in source
