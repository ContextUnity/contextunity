"""Fail-closed, read-only PostgreSQL v1 catalog validation."""

from __future__ import annotations

from hashlib import sha256

from ._schema_catalog_snapshot import (
    VECTOR_DIMENSION,
    catalog_ddl_digest,
    catalog_from_json_text,
    catalog_snapshot_select_sql,
    normalize_catalog_bootstrap_owner,
)
from ._schema_v1_catalog_artifact import CATALOG_ARTIFACT


def _normalized_schema_rows(
    rows: tuple[tuple[str | bool | int, ...], ...], *, schema_name: str
) -> tuple[tuple[str | bool | int, ...], ...]:
    """Normalize only the configured schema qualifier in catalog definitions."""
    if schema_name == "brain":
        return rows
    return tuple(
        tuple(
            value.replace(f'"{schema_name}".', '"brain".').replace(f"{schema_name}.", "brain.")
            if isinstance(value, str)
            else value
            for value in row
        )
        for row in rows
    )


def _normalized_index_rows(
    rows: tuple[tuple[str | bool | int, ...], ...], *, schema_name: str
) -> tuple[tuple[str | bool | int, ...], ...]:
    """Normalize deployment-local schema and extension placement in index rows."""
    normalized: list[tuple[str | bool | int, ...]] = []
    for row in rows:
        definition = row[2]
        opclasses = row[7]
        if not isinstance(definition, str) or not isinstance(opclasses, str):
            raise RuntimeError("PostgreSQL v1 catalog index row has invalid physical fields")
        canonical_definition = definition.replace(f"{schema_name}.", "brain.")
        canonical_opclasses = opclasses.replace(f', "{schema_name}"]', ', "extension"]')
        canonical_opclasses = canonical_opclasses.replace(', "public"]', ', "extension"]')
        normalized.append((*row[:2], canonical_definition, *row[3:7], canonical_opclasses))
    return tuple(normalized)


def _verify_artifact_provenance(*, vector_dimension: int) -> None:
    if vector_dimension != VECTOR_DIMENSION:
        raise RuntimeError(
            f"PostgreSQL v1 catalog requires PGVECTOR_DIM={VECTOR_DIMENSION}, got {vector_dimension}"
        )
    if CATALOG_ARTIFACT.ddl_digest != catalog_ddl_digest(vector_dimension=vector_dimension):
        raise RuntimeError(
            "PostgreSQL v1 catalog artifact does not match canonical DDL; regenerate it"
        )


def catalog_validation_query(*, vector_dimension: int = VECTOR_DIMENSION) -> str:
    """Return the sole catalog-read query used to validate the v1 baseline."""
    _verify_artifact_provenance(vector_dimension=vector_dimension)
    return catalog_snapshot_select_sql(vector_dimension=vector_dimension)


def validate_catalog_snapshot(
    snapshot: str,
    *,
    vector_dimension: int = VECTOR_DIMENSION,
    schema_name: str = "brain",
) -> None:
    """Reject any catalog difference without mutating the connected database."""
    _verify_artifact_provenance(vector_dimension=vector_dimension)
    actual = normalize_catalog_bootstrap_owner(
        catalog_from_json_text(
            snapshot,
            require_canonical_extension_versions=False,
            schema_name=schema_name,
        )
    )
    for catalog_name, expected_rows in CATALOG_ARTIFACT.catalog.items():
        actual_rows = actual[catalog_name]
        expected_rows = _normalized_schema_rows(expected_rows, schema_name="brain")
        actual_rows = _normalized_schema_rows(actual_rows, schema_name=schema_name)
        if catalog_name == "indexes":
            expected_rows = _normalized_index_rows(expected_rows, schema_name="brain")
            actual_rows = _normalized_index_rows(actual_rows, schema_name=schema_name)
        if actual_rows != expected_rows:
            expected_digest = sha256(repr(expected_rows).encode()).hexdigest()
            actual_digest = sha256(repr(actual_rows).encode()).hexdigest()
            missing_rows = tuple(row for row in expected_rows if row not in actual_rows)
            unexpected_rows = tuple(row for row in actual_rows if row not in expected_rows)
            raise RuntimeError(
                "Brain schema violates the complete v1 catalog: "
                f"{catalog_name}; expected={expected_digest}; actual={actual_digest}; "
                f"missing={missing_rows[:3]!r}; unexpected={unexpected_rows[:3]!r}"
            )


__all__ = ("catalog_validation_query", "validate_catalog_snapshot")
