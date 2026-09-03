"""Immutable catalog artifact fixtures for strict loader regression tests."""

from __future__ import annotations

import json
from dataclasses import dataclass, replace
from hashlib import sha256

from contextunity.brain.storage.postgres._schema_catalog_snapshot import CatalogScalar
from contextunity.brain.storage.postgres._schema_v1_catalog_artifact import CatalogArtifact

CatalogFixtureValue = CatalogScalar | float
CatalogFixtureRows = tuple[tuple[CatalogFixtureValue, ...], ...]
CatalogFixtureRecords = tuple[tuple[str, CatalogFixtureRows], ...]


@dataclass(frozen=True)
class CatalogArtifactFixture:
    """Immutable valid artifact data with functional mutations for rejection tests."""

    schema: str
    ddl_digest: str
    catalog: CatalogFixtureRecords

    @classmethod
    def from_artifact(cls, artifact: CatalogArtifact) -> CatalogArtifactFixture:
        """Capture canonical artifact rows in an immutable fixture record."""
        return cls(
            schema="contextunity.brain.postgres-v1-catalog/v1",
            ddl_digest=artifact.ddl_digest,
            catalog=tuple((key, rows) for key, rows in artifact.catalog.items()),
        )

    def with_value(
        self,
        catalog_key: str,
        row_index: int,
        value_index: int,
        value: CatalogFixtureValue,
    ) -> CatalogArtifactFixture:
        """Return a fixture with one catalog value functionally replaced."""
        records: list[tuple[str, CatalogFixtureRows]] = []
        for key, rows in self.catalog:
            if key != catalog_key:
                records.append((key, rows))
                continue
            normalized_row_index = row_index if row_index >= 0 else len(rows) + row_index
            row = rows[normalized_row_index]
            normalized_value_index = value_index if value_index >= 0 else len(row) + value_index
            updated_row = (
                row[:normalized_value_index] + (value,) + row[normalized_value_index + 1 :]
            )
            records.append(
                (
                    key,
                    rows[:normalized_row_index] + (updated_row,) + rows[normalized_row_index + 1 :],
                )
            )
        return replace(self, catalog=tuple(records))

    def render(self) -> str:
        """Render valid-integrity JSON for the represented catalog content."""
        payload = {
            "schema": self.schema,
            "ddl_digest": self.ddl_digest,
            "catalog": {key: [list(row) for row in rows] for key, rows in self.catalog},
        }
        return json.dumps(
            {
                **payload,
                "integrity_digest": sha256(
                    json.dumps(payload, sort_keys=True, separators=(",", ":")).encode()
                ).hexdigest(),
            },
            sort_keys=True,
            separators=(",", ":"),
        )

    def rows_for(self, catalog_key: str) -> CatalogFixtureRows:
        """Return immutable rows for exact duplicate-key fixture construction."""
        for key, rows in self.catalog:
            if key == catalog_key:
                return rows
        raise ValueError(f"Catalog fixture has no {catalog_key!r} rows")
