from __future__ import annotations

import json
from pathlib import Path
from uuid import UUID

import pytest
from contextunity.core.cell_source import CellSourceResult
from contextunity.core.parsing import json_dumps
from contextunity.core.types import JsonDict, is_json_dict

from contextunity.brain.ingestion.publication_receipts import PublicationReceipt

_IDENTITY = "a" * 64
_MANIFEST = "b" * 64
_OPERATION = UUID("00000000-0000-4000-8000-000000000001")
_REVISION = UUID("10000000-0000-4000-8000-000000000001")
_SOURCE = UUID("20000000-0000-4000-8000-000000000001")


def _payload(**overrides: object) -> JsonDict:
    value: dict[str, object] = {
        "identity_hash": _IDENTITY,
        "manifest_hash": _MANIFEST,
        "operation_id": str(_OPERATION),
        "revision_id": str(_REVISION),
        "source_id": str(_SOURCE),
        "state": "active",
        "outcome": "created",
        "record_count": 1,
    }
    value.update(overrides)
    if not is_json_dict(value):
        raise AssertionError("receipt fixture must be a JSON object")
    return value


def _write_receipt(path: Path, payload: JsonDict) -> None:
    path.write_text(json_dumps(payload, sort_keys=True) + "\n")


def _result() -> CellSourceResult:
    return CellSourceResult(
        outcome="created",
        source_id=_SOURCE,
        revision_id=_REVISION,
        previous_revision_id=None,
        state="active",
        record_count=1,
    )


def test_load_returns_none_when_receipt_is_absent(tmp_path: Path) -> None:
    assert PublicationReceipt.load(tmp_path / "missing.json", identity_hash=_IDENTITY) is None


def test_write_then_load_roundtrip_preserves_receipt(tmp_path: Path) -> None:
    path = tmp_path / "receipt.json"
    receipt = PublicationReceipt.from_result(
        identity_hash=_IDENTITY,
        manifest_hash=_MANIFEST,
        operation_id=_OPERATION,
        result=_result(),
    )
    receipt.write(path)
    loaded = PublicationReceipt.load(path, identity_hash=_IDENTITY)
    assert loaded == receipt


def test_write_replaces_existing_receipt_material(tmp_path: Path) -> None:
    path = tmp_path / "receipt.json"
    first = PublicationReceipt.from_result(
        identity_hash=_IDENTITY,
        manifest_hash=_MANIFEST,
        operation_id=_OPERATION,
        result=_result(),
    )
    first.write(path)
    replacement = PublicationReceipt.from_result(
        identity_hash=_IDENTITY,
        manifest_hash="c" * 64,
        operation_id=UUID("00000000-0000-4000-8000-000000000002"),
        result=CellSourceResult(
            outcome="replaced",
            source_id=_SOURCE,
            revision_id=UUID("10000000-0000-4000-8000-000000000002"),
            previous_revision_id=_REVISION,
            state="active",
            record_count=2,
        ),
    )
    replacement.write(path)
    loaded = PublicationReceipt.load(path, identity_hash=_IDENTITY)
    assert loaded == replacement
    assert loaded is not None
    assert loaded.manifest_hash != first.manifest_hash


def test_load_rejects_symlink_receipt(tmp_path: Path) -> None:
    target = tmp_path / "target.json"
    _write_receipt(target, _payload())
    link = tmp_path / "receipt.json"
    link.symlink_to(target)
    with pytest.raises(ValueError, match="must not be a symlink"):
        PublicationReceipt.load(link, identity_hash=_IDENTITY)


def test_load_rejects_unknown_field_before_identity_cas(tmp_path: Path) -> None:
    path = tmp_path / "receipt.json"
    _write_receipt(path, _payload(extra="rejected"))
    with pytest.raises(ValueError, match="invalid private-ingestion publication receipt"):
        PublicationReceipt.load(path, identity_hash=_IDENTITY)


def test_load_rejects_missing_field_before_identity_cas(tmp_path: Path) -> None:
    path = tmp_path / "receipt.json"
    payload = _payload()
    del payload["outcome"]
    _write_receipt(path, payload)
    with pytest.raises(ValueError, match="invalid private-ingestion publication receipt"):
        PublicationReceipt.load(path, identity_hash=_IDENTITY)


@pytest.mark.parametrize(
    "field,value",
    [
        ("identity_hash", 1),
        ("manifest_hash", True),
        ("record_count", "1"),
        ("record_count", 1.0),
        ("state", 1),
        ("outcome", ["created"]),
        ("operation_id", 1),
    ],
)
def test_load_rejects_wrong_scalar_types_before_identity_cas(
    tmp_path: Path,
    field: str,
    value: object,
) -> None:
    path = tmp_path / "receipt.json"
    _write_receipt(path, _payload(**{field: value}))
    with pytest.raises(ValueError, match="invalid private-ingestion publication receipt"):
        PublicationReceipt.load(path, identity_hash=_IDENTITY)


@pytest.mark.parametrize(
    "field,value",
    [
        ("identity_hash", "A" * 64),
        ("identity_hash", "a" * 63),
        ("identity_hash", "sha256:" + "a" * 64),
        ("manifest_hash", "g" * 64),
        ("manifest_hash", ""),
    ],
)
def test_load_rejects_malformed_hashes_before_identity_cas(
    tmp_path: Path,
    field: str,
    value: str,
) -> None:
    path = tmp_path / "receipt.json"
    _write_receipt(path, _payload(**{field: value}))
    with pytest.raises(ValueError, match="invalid private-ingestion publication receipt"):
        PublicationReceipt.load(
            path, identity_hash=value if field == "identity_hash" else _IDENTITY
        )


def test_load_rejects_identity_mismatch_after_typed_validation(tmp_path: Path) -> None:
    path = tmp_path / "receipt.json"
    _write_receipt(path, _payload())
    with pytest.raises(ValueError, match="publication receipt identity mismatch"):
        PublicationReceipt.load(path, identity_hash="d" * 64)


def test_load_rejects_non_object_json(tmp_path: Path) -> None:
    path = tmp_path / "receipt.json"
    path.write_text("[]\n", encoding="utf-8")
    with pytest.raises(ValueError, match="invalid private-ingestion publication receipt"):
        PublicationReceipt.load(path, identity_hash=_IDENTITY)


def test_load_rejects_malformed_json(tmp_path: Path) -> None:
    path = tmp_path / "receipt.json"
    path.write_text("{", encoding="utf-8")
    with pytest.raises(ValueError, match="invalid private-ingestion publication receipt"):
        PublicationReceipt.load(path, identity_hash=_IDENTITY)


def test_from_result_copies_cell_source_fields() -> None:
    receipt = PublicationReceipt.from_result(
        identity_hash=_IDENTITY,
        manifest_hash=_MANIFEST,
        operation_id=_OPERATION,
        result=_result(),
    )
    assert receipt.identity_hash == _IDENTITY
    assert receipt.manifest_hash == _MANIFEST
    assert receipt.operation_id == _OPERATION
    assert receipt.revision_id == _REVISION
    assert receipt.source_id == _SOURCE
    assert receipt.state == "active"
    assert receipt.outcome == "created"
    assert receipt.record_count == 1


def test_written_receipt_is_canonical_json_object(tmp_path: Path) -> None:
    path = tmp_path / "receipt.json"
    PublicationReceipt.from_result(
        identity_hash=_IDENTITY,
        manifest_hash=_MANIFEST,
        operation_id=_OPERATION,
        result=_result(),
    ).write(path)
    parsed = json.loads(path.read_text(encoding="utf-8"))
    assert parsed == _payload()
