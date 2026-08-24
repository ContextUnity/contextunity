"""Strict loader for the generated PostgreSQL v1 catalog artifact."""

from __future__ import annotations

import json
from dataclasses import dataclass
from hashlib import sha256
from importlib.resources import files

from contextunity.core.types import is_object_dict

from ._schema_catalog_snapshot import Catalog, catalog_from_json_text

_ARTIFACT_NAME = "_schema_v1_catalog_artifact.json"
_ARTIFACT_SCHEMA = "contextunity.brain.postgres-v1-catalog/v1"


@dataclass(frozen=True)
class CatalogArtifact:
    """Immutable derived catalog with independently checked content provenance."""

    ddl_digest: str
    integrity_digest: str
    catalog: Catalog


def _canonical_payload(payload: dict[str, object]) -> bytes:
    return json.dumps(payload, sort_keys=True, separators=(",", ":"), allow_nan=False).encode()


def _reject_constant(value: str) -> None:
    raise ValueError(f"PostgreSQL catalog artifact has invalid JSON constant {value!r}")


def _reject_float(value: str) -> None:
    raise ValueError(f"PostgreSQL catalog artifact has invalid JSON number {value!r}")


def _object_without_duplicates(pairs: list[tuple[object, object]]) -> dict[str, object]:
    decoded: dict[str, object] = {}
    for key, value in pairs:
        if not isinstance(key, str) or key in decoded:
            raise ValueError("PostgreSQL catalog artifact has duplicate object keys")
        decoded[key] = value
    return decoded


def _object_mapping(value: object) -> dict[str, object]:
    if not is_object_dict(value):
        raise ValueError("PostgreSQL catalog artifact must be an object")
    mapping: dict[str, object] = {}
    for key, item in value.items():
        mapping[key] = item
    return mapping


def parse_catalog_artifact(text: str) -> CatalogArtifact:
    """Parse one artifact strictly, rejecting unknown, malformed, and tampered data."""
    try:
        decoded_object: object = json.loads(
            text,
            object_pairs_hook=_object_without_duplicates,
            parse_constant=_reject_constant,
            parse_float=_reject_float,
        )
    except (json.JSONDecodeError, ValueError) as error:
        raise ValueError("PostgreSQL catalog artifact is invalid JSON") from error
    decoded = _object_mapping(decoded_object)
    if set(decoded) != {
        "schema",
        "ddl_digest",
        "integrity_digest",
        "catalog",
    }:
        raise ValueError("PostgreSQL catalog artifact has unexpected keys")
    schema = decoded["schema"]
    ddl_digest = decoded["ddl_digest"]
    integrity_digest = decoded["integrity_digest"]
    catalog = decoded["catalog"]
    if schema != _ARTIFACT_SCHEMA or not isinstance(ddl_digest, str):
        raise ValueError("PostgreSQL catalog artifact has an invalid schema or DDL digest")
    catalog_mapping = _object_mapping(catalog)
    if not isinstance(integrity_digest, str):
        raise ValueError("PostgreSQL catalog artifact has invalid provenance")
    expected_integrity = sha256(
        _canonical_payload({"schema": schema, "ddl_digest": ddl_digest, "catalog": catalog_mapping})
    ).hexdigest()
    if integrity_digest != expected_integrity:
        raise ValueError("PostgreSQL catalog artifact integrity digest does not match content")
    return CatalogArtifact(
        ddl_digest=ddl_digest,
        integrity_digest=integrity_digest,
        catalog=catalog_from_json_text(json.dumps(catalog_mapping, separators=(",", ":"))),
    )


def load_catalog_artifact() -> CatalogArtifact:
    """Load the artifact from installed package resources, never a source-path fallback."""
    return parse_catalog_artifact(files(__package__).joinpath(_ARTIFACT_NAME).read_text())


CATALOG_ARTIFACT = load_catalog_artifact()

__all__ = ("CATALOG_ARTIFACT", "CatalogArtifact", "load_catalog_artifact", "parse_catalog_artifact")
