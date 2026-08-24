"""Unit proofs for the generated PostgreSQL v1 catalog artifact."""

from __future__ import annotations

import asyncio
import json
from collections.abc import Callable
from hashlib import sha256
from importlib.resources import files

import pytest
from contextunity.core.types import is_object_dict, is_object_list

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


def _artifact_text(schema: str, ddl_digest: str, catalog: dict[str, object]) -> str:
    content = {
        "schema": schema,
        "ddl_digest": ddl_digest,
        "catalog": catalog,
    }
    return json.dumps(
        {
            **content,
            "integrity_digest": sha256(
                json.dumps(content, sort_keys=True, separators=(",", ":")).encode()
            ).hexdigest(),
        },
        sort_keys=True,
        separators=(",", ":"),
    )


def _object(value: object) -> dict[str, object]:
    assert is_object_dict(value)
    return dict(value)


def _list(value: object) -> list[object]:
    assert is_object_list(value)
    return list(value)


def _artifact_payload() -> tuple[str, str, dict[str, object]]:
    resource = files("contextunity.brain.storage.postgres").joinpath(
        "_schema_v1_catalog_artifact.json"
    )
    raw = _object(json.loads(resource.read_text()))
    schema = raw["schema"]
    ddl_digest = raw["ddl_digest"]
    assert isinstance(schema, str) and isinstance(ddl_digest, str)
    return schema, ddl_digest, _object(raw["catalog"])


def _duplicate_outer(schema: str, ddl_digest: str, catalog: dict[str, object]) -> str:
    return _artifact_text(schema, ddl_digest, catalog)[:-1] + f',"schema":"{schema}"}}'


def _duplicate_catalog(schema: str, ddl_digest: str, catalog: dict[str, object]) -> str:
    return _artifact_text(schema, ddl_digest, catalog).replace(
        '"catalog":{',
        f'"catalog":{{"profile":{json.dumps(catalog["profile"])},',
        1,
    )


@pytest.mark.parametrize(
    "duplicate",
    (
        _duplicate_outer,
        _duplicate_catalog,
    ),
)
def test_catalog_artifact_loader_rejects_duplicate_keys_with_valid_integrity(
    duplicate: Callable[[str, str, dict[str, object]], str],
) -> None:
    """Duplicate keys cannot overwrite artifact values at any object nesting."""
    schema, ddl_digest, catalog = _artifact_payload()
    with pytest.raises(ValueError, match="invalid JSON"):
        parse_catalog_artifact(duplicate(schema, ddl_digest, catalog))


@pytest.mark.parametrize("constant", (float("nan"), float("inf"), float("-inf")))
def test_catalog_artifact_loader_rejects_nonstandard_constants_with_valid_integrity(
    constant: float,
) -> None:
    """NaN and infinity remain rejected even when their digest is recomputed."""
    schema, ddl_digest, catalog = _artifact_payload()
    profile = _list(catalog["profile"])
    profile_row = _list(profile[0])
    profile_row[-1] = constant
    profile[0] = profile_row
    catalog["profile"] = profile
    content = {
        "schema": schema,
        "ddl_digest": ddl_digest,
        "catalog": catalog,
    }
    text = json.dumps(
        {
            **content,
            "integrity_digest": sha256(
                json.dumps(content, sort_keys=True, separators=(",", ":")).encode()
            ).hexdigest(),
        },
        sort_keys=True,
        separators=(",", ":"),
    )
    with pytest.raises(ValueError, match="invalid JSON"):
        parse_catalog_artifact(text)


@pytest.mark.parametrize(
    ("catalog_key", "value", "message"),
    (
        ("profile", "170000", "server or session settings"),
        ("extensions", "0.7.0", "extension versions"),
    ),
)
def test_catalog_artifact_loader_rejects_incompatible_runtime_assumptions(
    catalog_key: str, value: str, message: str
) -> None:
    """A recomputed artifact cannot change PostgreSQL or extension contracts."""
    schema, ddl_digest, catalog = _artifact_payload()
    if catalog_key == "profile":
        profile = _list(catalog[catalog_key])
        profile_row = _list(profile[0])
        profile_row[1] = value
        profile[0] = profile_row
        catalog[catalog_key] = profile
    else:
        extensions = _list(catalog[catalog_key])
        vector = _list(extensions[-1])
        vector[1] = value
        extensions[-1] = vector
        catalog[catalog_key] = extensions
    with pytest.raises(ValueError, match=message):
        parse_catalog_artifact(_artifact_text(schema, ddl_digest, catalog))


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
