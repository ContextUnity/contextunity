"""Fail-closed Code Map cache raw-byte payload parity."""

from __future__ import annotations

import hashlib
import json
from pathlib import Path
from typing import Literal

import pytest
from support.code_map_parity import _connection, _count_extractions

from contextunity.forge.workspace.code_map import index_builder
from contextunity.forge.workspace.code_map.index_types import parse_json_object

type JsonByteMutation = Literal["noncanonical", "trailing", "malformed"]

JSON_BYTE_MUTATIONS: tuple[JsonByteMutation, ...] = (
    "noncanonical",
    "trailing",
    "malformed",
)


def _payload_bytes(raw: object) -> bytes:
    if isinstance(raw, bytes):
        return raw
    if isinstance(raw, str):
        return raw.encode("utf-8")
    raise AssertionError("file extraction payload must be text")


def test_incremental_cache_persists_exact_canonical_json_v1_bytes(
    full_repo: tuple[Path, Path],
) -> None:
    from contextunity.forge.workspace.code_map import index_cache

    root, canonical = full_repo
    index_builder.build(root, canonical, force=True)
    with _connection(canonical) as connection:
        payload, payload_format, payload_digest, payload_bytes = connection.execute(
            "SELECT payload, payload_format, payload_digest, payload_bytes "
            "FROM file_extractions ORDER BY path LIMIT 1"
        ).fetchone()

    raw = _payload_bytes(payload)
    parsed = parse_json_object(raw.decode("utf-8"))
    canonical_bytes = json.dumps(
        parsed,
        sort_keys=True,
        separators=(",", ":"),
        ensure_ascii=False,
        allow_nan=False,
    ).encode("utf-8")
    assert payload_format == "json-v1" == index_cache.PAYLOAD_FORMAT
    assert raw == canonical_bytes
    assert payload_digest == hashlib.sha256(raw).hexdigest()
    assert payload_bytes == len(raw)


@pytest.mark.parametrize("mutation", JSON_BYTE_MUTATIONS)
def test_incremental_cache_rejects_noncanonical_or_invalid_json_bytes_independently(
    full_repo: tuple[Path, Path],
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    mutation: JsonByteMutation,
) -> None:
    root, canonical = full_repo
    index_builder.build(root, canonical, force=True)
    target = "packages/sdk/src/contextunity/sdk/helpers.py"
    with _connection(canonical) as connection:
        payload = connection.execute(
            "SELECT payload FROM file_extractions WHERE path=?", (target,)
        ).fetchone()[0]
        raw = _payload_bytes(payload)
        if mutation == "noncanonical":
            mutated = json.dumps(parse_json_object(raw.decode("utf-8")), ensure_ascii=False).encode(
                "utf-8"
            )
        elif mutation == "trailing":
            mutated = raw + b"\n"
        else:
            mutated = b"{"
        mutated_digest = hashlib.sha256(mutated).hexdigest()
        connection.execute(
            "UPDATE file_extractions SET payload=?, payload_bytes=?, payload_digest=?, "
            "canonical_digest=?, canonical_bytes=? WHERE path=?",
            (mutated, len(mutated), mutated_digest, mutated_digest, len(mutated), target),
        )
    extracted, _reset = _count_extractions(monkeypatch)

    index_builder.build(root, tmp_path / f"{mutation}.sqlite", force=True, reuse_database=canonical)

    assert extracted == [target]
