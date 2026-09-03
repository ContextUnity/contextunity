"""Unit proofs for the generated PostgreSQL v1 catalog artifact."""

from __future__ import annotations

import asyncio
import json
from collections.abc import Callable
from importlib.resources import files

import pytest
from services.brain.tests.postgres_catalog_artifact_support import CatalogArtifactFixture

from contextunity.brain.storage.postgres._schema_catalog_snapshot import (
    VECTOR_DIMENSION,
    catalog_ddl_digest,
)
from contextunity.brain.storage.postgres._schema_catalog_validation import (
    catalog_validation_query,
    validate_catalog_snapshot,
)
from contextunity.brain.storage.postgres._schema_v1_catalog_artifact import (
    CATALOG_ARTIFACT,
    load_catalog_artifact,
    parse_catalog_artifact,
)
from contextunity.brain.storage.postgres.store import PostgresBrainStore


def test_catalog_artifact_is_packaged_and_bound_to_canonical_ddl() -> None:
    """The installed resource has independent content and source-DDL provenance."""
    resource = files("contextunity.brain.storage.postgres").joinpath(
        "_schema_v1_catalog_artifact.json"
    )

    assert resource.is_file()
    assert load_catalog_artifact() == CATALOG_ARTIFACT
    assert CATALOG_ARTIFACT.ddl_digest == catalog_ddl_digest()
    assert CATALOG_ARTIFACT.catalog["profile"][0][-1] == VECTOR_DIMENSION


@pytest.mark.parametrize(
    ("replacement", "message"),
    [
        ("[]", "must be an object"),
        ('{"schema":"wrong"}', "unexpected keys"),
        (
            '{"schema":"contextunity.brain.postgres-v1-catalog/v1","ddl_digest":"","integrity_digest":"","catalog":{}}',
            "integrity",
        ),
    ],
)
def test_catalog_artifact_loader_rejects_malformed_data(replacement: str, message: str) -> None:
    """Malformed artifacts never become a permissive runtime baseline."""
    with pytest.raises(ValueError, match=message):
        parse_catalog_artifact(replacement)


def test_catalog_artifact_loader_rejects_content_tampering() -> None:
    """The integrity digest covers every catalog row, not only the source DDL hash."""
    resource = files("contextunity.brain.storage.postgres").joinpath(
        "_schema_v1_catalog_artifact.json"
    )
    tampered = json.loads(resource.read_text())
    tampered["catalog"]["relations"] = [["unexpected"]]

    with pytest.raises(ValueError, match="integrity digest"):
        parse_catalog_artifact(json.dumps(tampered))


def _catalog_fixture() -> CatalogArtifactFixture:
    return CatalogArtifactFixture.from_artifact(CATALOG_ARTIFACT)


def _duplicate_outer(fixture: CatalogArtifactFixture) -> str:
    return fixture.render()[:-1] + f',"schema":"{fixture.schema}"}}'


def _duplicate_catalog(fixture: CatalogArtifactFixture) -> str:
    return fixture.render().replace(
        '"catalog":{',
        f'"catalog":{{"profile":{json.dumps(fixture.rows_for("profile"))},',
        1,
    )


@pytest.mark.parametrize(
    "duplicate",
    (
        _duplicate_outer,
        _duplicate_catalog,
    ),
)
def test_catalog_artifact_loader_rejects_duplicate_keys_with_typed_fixture(
    duplicate: Callable[[CatalogArtifactFixture], str],
) -> None:
    """Duplicate keys cannot overwrite artifact values at any object nesting."""
    with pytest.raises(ValueError, match="invalid JSON"):
        parse_catalog_artifact(duplicate(_catalog_fixture()))


@pytest.mark.parametrize("constant", (float("nan"), float("inf"), float("-inf")))
def test_catalog_artifact_loader_rejects_nonstandard_constants_with_typed_fixture(
    constant: float,
) -> None:
    """NaN and infinity remain rejected even when their digest is recomputed."""
    text = _catalog_fixture().with_value("profile", 0, -1, constant).render()
    with pytest.raises(ValueError, match="invalid JSON"):
        parse_catalog_artifact(text)


@pytest.mark.parametrize(
    ("catalog_key", "value", "message"),
    (
        ("profile", "170000", "server or session settings"),
        ("extensions", "0.7.0", "extension versions"),
    ),
)
def test_catalog_artifact_loader_rejects_incompatible_runtime_assumptions_with_typed_fixture(
    catalog_key: str, value: str, message: str
) -> None:
    """A recomputed artifact cannot change PostgreSQL or extension contracts."""
    if catalog_key == "profile":
        fixture = _catalog_fixture().with_value(catalog_key, 0, 1, value)
    else:
        fixture = _catalog_fixture().with_value(catalog_key, -1, 1, value)
    with pytest.raises(ValueError, match=message):
        parse_catalog_artifact(fixture.render())


def test_catalog_validator_is_one_read_only_query_with_fixed_dimension() -> None:
    """Startup has no validator-side DDL and cannot silently change vector dimensions."""
    query = catalog_validation_query()

    assert query.lstrip().upper().startswith("SELECT")
    assert all(token not in query.upper() for token in ("DO $$", "CREATE ", "ALTER ", "DROP "))
    with pytest.raises(RuntimeError, match="PGVECTOR_DIM=768"):
        catalog_validation_query(vector_dimension=VECTOR_DIMENSION - 1)


def test_runtime_extension_mutation_reaches_the_exact_catalog_mismatch() -> None:
    """Runtime snapshots compare extension versions to the canonical artifact."""
    mutated_snapshot = json.dumps(CATALOG_ARTIFACT.catalog).replace(
        '"pgcrypto", "1.3"', '"pgcrypto", "999"', 1
    )

    with pytest.raises(RuntimeError, match="complete v1 catalog: extensions"):
        validate_catalog_snapshot(mutated_snapshot)


def test_runtime_rejects_an_incompatible_vector_dimension_before_connecting() -> None:
    """An invalid deployment setting cannot reach a potentially mutable database session."""
    store = PostgresBrainStore(dsn="postgresql://unreachable.invalid/brain")
    with pytest.raises(RuntimeError, match="PGVECTOR_DIM=768"):
        asyncio.run(store.ensure_schema(vector_dim=VECTOR_DIMENSION - 1))
