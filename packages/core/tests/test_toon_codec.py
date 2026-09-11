"""Focused lossless TOON v0 contract tests."""

from __future__ import annotations

import hashlib
from uuid import UUID

import pytest
from contextunity.core.cell_edges import CellRelation
from contextunity.core.toon import (
    EncodedSection,
    StructuredBrainCellRow,
    StructuredCellEdgeRow,
    StructuredSection,
    TOONCodecError,
    decode_engram_evidence_section,
    encode_engram_evidence_section,
)


@pytest.mark.unit
def test_toon_round_trips_closed_rows_with_unicode_null_and_separators() -> None:
    """The encoded payload preserves every supported typed row exactly."""
    section = StructuredSection(
        rows=(
            StructuredBrainCellRow(
                cell_id=UUID("11111111-1111-1111-1111-111111111111"),
                content_hash="a" * 64,
                title="title|\nユニコード",
            ),
            StructuredCellEdgeRow(
                edge_id=UUID("22222222-2222-2222-2222-222222222222"),
                revision_id=UUID("33333333-3333-3333-3333-333333333333"),
                content_hash="b" * 64,
                relation=CellRelation.SUPPORTS,
            ),
        )
    )

    encoded = encode_engram_evidence_section(section)

    assert encoded.codec == "toon"
    assert decode_engram_evidence_section(encoded) == section


@pytest.mark.unit
def test_toon_rejects_rows_beyond_the_closed_contract() -> None:
    """Open dictionary-shaped rows cannot enter the reusable codec boundary."""
    with pytest.raises(ValueError, match="kind"):
        StructuredSection.model_validate({"rows": [{"kind": "unknown"}]})


@pytest.mark.unit
def test_toon_round_trips_an_empty_section() -> None:
    """The mandatory exact round-trip includes the empty bounded case."""
    section = StructuredSection(rows=())

    assert decode_engram_evidence_section(encode_engram_evidence_section(section)) == section


@pytest.mark.unit
def test_toon_rejects_a_declared_empty_row() -> None:
    """A forged source-row receipt cannot silently drop an empty TOON row."""
    payload = "TOON/0\n"
    section = EncodedSection(
        codec="toon",
        payload=payload,
        content_hash=hashlib.sha256(payload.encode()).hexdigest(),
        token_count=1,
        source_rows=1,
    )

    with pytest.raises(TOONCodecError, match="empty row"):
        decode_engram_evidence_section(section)


def _forged_section(payload: str, source_rows: int) -> EncodedSection:
    return EncodedSection(
        codec="toon",
        payload=payload,
        content_hash=hashlib.sha256(payload.encode()).hexdigest(),
        token_count=len(payload.split()),
        source_rows=source_rows,
    )


@pytest.mark.unit
@pytest.mark.parametrize(
    ("payload", "source_rows", "message"),
    (
        ("TOON/0\n", 1, "empty row"),
        ("TOON/0\n\n", 2, "empty row"),
        ("TOON/0\nB|11111111-1111-1111-1111-111111111111|" + "a" * 64 + "|bnVsbA==\n", 2, "empty row"),
        ("TOON/0", 1, "row count"),
        ("TOON/0\nB|11111111-1111-1111-1111-111111111111|" + "a" * 64 + "|bnVsbA==", 2, "row count"),
    ),
)
def test_toon_rejects_blank_trailing_and_forged_row_count_payloads(
    payload: str, source_rows: int, message: str
) -> None:
    """No malformed receipt may cause a decoder row to disappear silently."""
    with pytest.raises(TOONCodecError, match=message):
        decode_engram_evidence_section(_forged_section(payload, source_rows))


@pytest.mark.unit
def test_toon_rejects_all_unrepresentable_toon_v0_rows() -> None:
    """The public decoder rejects each unrepresentable TOON v0 row form."""
    noncanonical_uuid = "TOON/0\nB|11111111111111111111111111111111|" + "a" * 64 + "|bnVsbA=="
    invalid_base64 = "TOON/0\nB|11111111-1111-1111-1111-111111111111|" + "a" * 64 + "|!!!!"
    noncanonical_base64 = "TOON/0\nB|11111111-1111-1111-1111-111111111111|" + "a" * 64 + "|bnVsbA"
    invalid_edge_relation = (
        "TOON/0\nE|22222222-2222-2222-2222-222222222222|33333333-3333-3333-3333-333333333333|" + "b" * 64 + "|invented"
    )

    for payload in (
        "TOON/1",
        "TOON/0\nX|unsupported",
        noncanonical_uuid,
        invalid_base64,
        noncanonical_base64,
        invalid_edge_relation,
    ):
        with pytest.raises(TOONCodecError):
            decode_engram_evidence_section(_forged_section(payload, 1))


@pytest.mark.unit
def test_toon_encoded_receipts_enforce_declared_input_bounds() -> None:
    """Receipt metadata cannot bypass the codec's row, byte, or token limits."""
    payload = "TOON/0"
    receipt = {
        "codec": "toon",
        "payload": payload,
        "content_hash": hashlib.sha256(payload.encode()).hexdigest(),
    }

    with pytest.raises(ValueError):
        EncodedSection.model_validate({**receipt, "token_count": 100_001, "source_rows": 0})
    with pytest.raises(ValueError):
        EncodedSection.model_validate({**receipt, "token_count": 0, "source_rows": 129})

    oversized_payload = "x" * 65_537
    with pytest.raises(ValueError):
        EncodedSection(
            codec="toon",
            payload=oversized_payload,
            content_hash=hashlib.sha256(oversized_payload.encode()).hexdigest(),
            token_count=0,
            source_rows=0,
        )


@pytest.mark.unit
def test_toon_accepts_exact_declared_row_payload_and_token_limits() -> None:
    """The closed models retain values exactly at every declared upper limit."""
    row = StructuredBrainCellRow(
        cell_id=UUID("11111111-1111-1111-1111-111111111111"),
        content_hash="a" * 64,
    )
    section = StructuredSection(rows=(row,) * 128)
    payload = "x" * 65_536
    receipt = EncodedSection(
        codec="toon",
        payload=payload,
        content_hash=hashlib.sha256(payload.encode()).hexdigest(),
        token_count=100_000,
        source_rows=128,
    )

    assert len(section.rows) == 128
    assert len(receipt.payload.encode()) == 65_536
    assert receipt.token_count == 100_000

    with pytest.raises(ValueError):
        StructuredSection(rows=(row,) * 129)


@pytest.mark.unit
def test_toon_rejects_a_receipt_with_a_mismatched_content_hash() -> None:
    """Integrity validation rejects altered payload receipts before decode."""
    with pytest.raises(ValueError, match="content hash mismatch"):
        EncodedSection(
            codec="toon",
            payload="TOON/0",
            content_hash="a" * 64,
            token_count=1,
            source_rows=0,
        )


@pytest.mark.unit
@pytest.mark.parametrize("encoded_title", ("ew==", "dHJ1ZQ=="))
def test_toon_rejects_malformed_or_nonstring_brain_cell_titles(encoded_title: str) -> None:
    """A title must decode as canonical JSON string or null, never another JSON value."""
    payload = "TOON/0\nB|11111111-1111-1111-1111-111111111111|" + "a" * 64 + f"|{encoded_title}"

    with pytest.raises(TOONCodecError):
        decode_engram_evidence_section(_forged_section(payload, 1))


@pytest.mark.unit
def test_toon_rejects_non_toon_fallback_receipts() -> None:
    """JSON fallback decisions cannot enter the TOON-only decode boundary."""
    payload = "fallback"
    section = EncodedSection(
        codec="json_disabled",
        payload=payload,
        content_hash=hashlib.sha256(payload.encode()).hexdigest(),
        token_count=1,
        source_rows=0,
    )

    with pytest.raises(TOONCodecError, match="only TOON"):
        decode_engram_evidence_section(section)
