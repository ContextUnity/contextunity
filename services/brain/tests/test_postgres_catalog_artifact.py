"""Unit proofs for the generated PostgreSQL v1 catalog artifact."""

from __future__ import annotations

import asyncio
import json
from collections.abc import Callable
from importlib.resources import files

import pytest
from services.brain.tests.postgres_catalog_artifact_support import CatalogArtifactFixture

from contextunity.brain.storage.postgres._schema_catalog_snapshot import (
    CATALOG_KEYS,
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


def test_catalog_artifact_uses_the_canonical_isolated_schema_acl() -> None:
    """Reject artifacts regenerated through a non-isolated default database role."""
    resource = files("contextunity.brain.storage.postgres").joinpath(
        "_schema_v1_catalog_artifact.json"
    )
    payload = json.loads(resource.read_text(encoding="utf-8"))
    assert payload["catalog"]["schema"] == [
        ["isolated_test", "{isolated_test=UC/isolated_test,brain_app=U/isolated_test}"]
    ]
    assert CATALOG_ARTIFACT.catalog["schema"] == (
        ("isolated_test", "{isolated_test=UC/isolated_test,brain_app=U/isolated_test}"),
    )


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
    """The integrity digest covers every catalog row and the source DDL hash."""
    resource = files("contextunity.brain.storage.postgres").joinpath(
        "_schema_v1_catalog_artifact.json"
    )
    tampered = json.loads(resource.read_text())
    tampered["catalog"]["relations"] = [["unexpected"]]

    with pytest.raises(ValueError, match="integrity digest"):
        parse_catalog_artifact(json.dumps(tampered))


def _catalog_fixture() -> CatalogArtifactFixture:
    return CatalogArtifactFixture.from_artifact(CATALOG_ARTIFACT)


def _runtime_snapshot(fixture: CatalogArtifactFixture, *, schema_name: str = "brain") -> str:
    catalog = {key: [list(row) for row in fixture.rows_for(key)] for key in CATALOG_KEYS}
    if schema_name != "brain":
        catalog = {
            key: [
                [
                    value.replace("isolated_test", "contextunity")
                    if isinstance(value, str)
                    else value
                    for value in row
                ]
                for row in rows
            ]
            for key, rows in catalog.items()
        }
        catalog["indexes"] = [
            [
                value.replace("brain.", f"{schema_name}.").replace('"brain"', f'"{schema_name}"')
                if isinstance(value, str)
                else value
                for value in row
            ]
            for row in catalog["indexes"]
        ]
    return json.dumps(catalog)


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
        ("profile", "150004", "server or session settings"),
        ("extensions", "0.7.0", "extension versions"),
        ("extensions", "0.9.0", "extension versions"),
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


def test_runtime_normalizes_only_a_pristine_dynamic_schema_bootstrap_acl() -> None:
    """Dynamic schema names retain the canonical owner and ACL invariant."""
    dynamic_schema = "root_brain_integration_catalog"
    pristine = (
        _catalog_fixture()
        .with_value("profile", 0, 5, dynamic_schema)
        .with_value("schema", 0, 0, "contextunity")
        .with_value("schema", 0, 1, "{contextunity=UC/contextunity,brain_app=U/contextunity}")
    )

    validate_catalog_snapshot(
        _runtime_snapshot(pristine, schema_name=dynamic_schema), schema_name=dynamic_schema
    )
    newer_patch = (
        pristine.with_value("profile", 0, 1, "160016")
        .with_value("profile", 0, 2, "16.16 (Debian 16.16-1.pgdg12+1)")
        .with_value("extensions", -1, 1, "0.8.7")
    )
    validate_catalog_snapshot(
        _runtime_snapshot(newer_patch, schema_name=dynamic_schema), schema_name=dynamic_schema
    )

    for mutation in (
        pristine.with_value("schema", 0, 0, "brain_app"),
        pristine.with_value(
            "schema", 0, 1, "{contextunity=UC/contextunity,brain_app=UC/contextunity}"
        ),
    ):
        with pytest.raises(RuntimeError, match="complete v1 catalog: schema"):
            validate_catalog_snapshot(
                _runtime_snapshot(mutation, schema_name=dynamic_schema), schema_name=dynamic_schema
            )


@pytest.mark.parametrize(
    ("catalog_key", "value_index"),
    (
        ("extensions", 2),
        ("memberships", 0),
        ("relations", 2),
        ("relations", 7),
        ("functions", 2),
    ),
)
@pytest.mark.parametrize("replacement", ("isolated_test", "alternate_owner"))
def test_runtime_rejects_split_dynamic_bootstrap_owner_or_acl_grantor(
    catalog_key: str, value_index: int, replacement: str
) -> None:
    """Each subordinate bootstrap owner and relation ACL grantor matches the schema owner."""
    dynamic_schema = "root_brain_integration_catalog"
    pristine = (
        _catalog_fixture()
        .with_value("profile", 0, 5, dynamic_schema)
        .with_value("schema", 0, 0, "contextunity")
        .with_value("schema", 0, 1, "{contextunity=UC/contextunity,brain_app=U/contextunity}")
    )
    catalog = json.loads(_runtime_snapshot(pristine, schema_name=dynamic_schema))
    if catalog_key == "relations":
        relation_acl = catalog[catalog_key][0][7]
        assert isinstance(relation_acl, str)
        catalog[catalog_key][0][7] = relation_acl.replace("/contextunity", f"/{replacement}")
        if value_index == 2:
            catalog[catalog_key][0][value_index] = replacement
    else:
        catalog[catalog_key][0][value_index] = replacement

    with pytest.raises(RuntimeError, match="complete v1 catalog"):
        validate_catalog_snapshot(json.dumps(catalog), schema_name=dynamic_schema)


def test_runtime_rejects_an_incompatible_vector_dimension_before_connecting() -> None:
    """An invalid deployment setting cannot reach a potentially mutable database session."""
    store = PostgresBrainStore(dsn="postgresql://unreachable.invalid/brain")
    with pytest.raises(RuntimeError, match="PGVECTOR_DIM=768"):
        asyncio.run(store.ensure_schema(vector_dim=VECTOR_DIMENSION - 1))
