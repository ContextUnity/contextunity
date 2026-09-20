"""Boundary contracts for JSON-only disposable Engram View evidence sections."""

from __future__ import annotations

from hashlib import sha256
from uuid import UUID

import pytest
from contextunity.core.engram_view import (
    ENGRAM_VIEW_MAX_SECTION_BYTES,
    EngramViewEvidenceCell,
    EngramViewEvidenceSection,
    EngramViewSection,
)
from contextunity.core.parsing import json_dumps


def _rows(count: int) -> tuple[EngramViewEvidenceCell, ...]:
    return tuple(
        EngramViewEvidenceCell(cell_id=UUID(int=index + 1), content_hash=f"{index:064x}") for index in range(count)
    )


def _payload(rows: tuple[EngramViewEvidenceCell, ...]) -> str:
    return json_dumps(
        EngramViewEvidenceSection(rows=rows).model_dump(mode="json"),
        sort_keys=True,
        ensure_ascii=False,
    )


def _section(payload: str, *, source_rows: int, token_count: int = 1) -> EngramViewSection:
    return EngramViewSection(
        payload=payload,
        content_hash=sha256(payload.encode()).hexdigest(),
        token_count=token_count,
        source_rows=source_rows,
    )


@pytest.mark.unit
def test_json_evidence_section_accepts_exactly_128_rows() -> None:
    rows = _rows(128)
    payload = _payload(rows)

    assert _section(payload, source_rows=128).decoded().rows == rows


@pytest.mark.unit
def test_json_evidence_section_rejects_129_rows() -> None:
    with pytest.raises(ValueError, match="at most 128"):
        EngramViewEvidenceSection(rows=_rows(129))


@pytest.mark.unit
def test_json_evidence_section_accepts_exactly_64_kib_utf8() -> None:
    rows = _rows(1)
    payload = _payload(rows)
    padding = ENGRAM_VIEW_MAX_SECTION_BYTES - len(payload.encode())
    assert padding > 0
    exact_limit_payload = payload + (" " * padding)

    section = _section(exact_limit_payload, source_rows=len(rows))

    assert len(section.payload.encode()) == ENGRAM_VIEW_MAX_SECTION_BYTES
    assert section.decoded().rows == rows


@pytest.mark.unit
def test_json_evidence_section_rejects_token_count_above_its_limit() -> None:
    payload = _payload(_rows(1))

    with pytest.raises(ValueError, match="less than or equal to 100000"):
        _section(payload, source_rows=1, token_count=100_001)
