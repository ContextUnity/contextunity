"""Closed manifest types for the Phase 4 fixture corpus."""

from __future__ import annotations

from typing import Annotated, Literal

from pydantic import Field, TypeAdapter, model_validator

from .models import DIRECTIONS, VARIANTS, ClosedModel, Direction, Sha256Ref, TenantId, Variant


class ManifestFileRecord(ClosedModel):
    bytes: Annotated[int, Field(gt=0)]
    sha256: Sha256Ref


class ManifestCounts(ClosedModel):
    by_direction: dict[Direction, Annotated[int, Field(gt=0)]]
    by_variant: dict[Variant, Annotated[int, Field(gt=0)]]
    by_tenant: dict[TenantId, Annotated[int, Field(gt=0)]]
    scenarios_total: Annotated[int, Field(gt=0)]

    @model_validator(mode="after")
    def validate_closed_dimensions(self) -> ManifestCounts:
        if set(self.by_direction) != set(DIRECTIONS):
            raise ValueError("manifest direction counts are not closed")
        if set(self.by_variant) != set(VARIANTS):
            raise ValueError("manifest variant counts are not closed")
        expected_tenants = {
            "acme_backend",
            "commerce-pim",
            "contextmed",
            "_doc",
            "_test",
            "_system",
        }
        if set(self.by_tenant) != expected_tenants:
            raise ValueError("manifest tenant counts are not closed")
        return self


class FixtureManifest(ClosedModel):
    corpus_schema: Literal["contextunity.phase4.scenarios/v1"]
    counts: ManifestCounts
    files: dict[Literal["scenarios_seed_44.json"], ManifestFileRecord]
    generated_by: Literal["tests.fixtures.phase4.generate_phase4_fixtures"]
    schema_version: Literal["contextunity.phase4.fixture-manifest/v1"] = Field(alias="schema")
    seed: Literal[44]

    @model_validator(mode="after")
    def validate_single_corpus_file(self) -> FixtureManifest:
        if set(self.files) != {"scenarios_seed_44.json"}:
            raise ValueError("manifest files are not closed")
        return self


MANIFEST_ADAPTER: TypeAdapter[FixtureManifest] = TypeAdapter(FixtureManifest)
