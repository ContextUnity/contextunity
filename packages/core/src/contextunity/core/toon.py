"""Closed, lossless TOON v0 sections for Brain-owned Engram Views."""

from __future__ import annotations

import base64
import binascii
import hashlib
from typing import Annotated, Literal, TypeAlias
from uuid import UUID

from pydantic import ConfigDict, Field, StrictInt, model_validator

from .cell_edges import CellRelation
from .exceptions import ContextUnityError
from .parsing import json_dumps, json_loads
from .sdk.types import StrictPayloadModel

TOON_MAX_ROWS = 128
TOON_MAX_PAYLOAD_BYTES = 65_536
TOON_MAX_TOKENS = 100_000
TOONCodecDecision: TypeAlias = Literal[
    "toon",
    "json_disabled",
    "json_unsafe_redaction",
    "json_unsupported_row",
    "json_encode_error",
    "json_round_trip_failed",
    "json_insufficient_savings",
]


class TOONCodecError(ContextUnityError):
    """Raised when a bounded TOON v0 payload violates its closed contract."""


class StructuredBrainCellRow(StrictPayloadModel):
    """One closed BrainCell evidence row, intentionally tenant-free."""

    model_config = ConfigDict(extra="forbid", frozen=True)

    kind: Literal["brain_cell"] = "brain_cell"
    cell_id: UUID
    content_hash: str = Field(pattern=r"^[0-9a-f]{64}$")
    title: str | None = Field(default=None, max_length=256)


class StructuredCellEdgeRow(StrictPayloadModel):
    """One closed CellEdge revision evidence row, intentionally tenant-free."""

    model_config = ConfigDict(extra="forbid", frozen=True)

    kind: Literal["cell_edge_revision"] = "cell_edge_revision"
    edge_id: UUID
    revision_id: UUID
    content_hash: str = Field(pattern=r"^[0-9a-f]{64}$")
    relation: CellRelation


StructuredEvidenceRow: TypeAlias = Annotated[
    StructuredBrainCellRow | StructuredCellEdgeRow,
    Field(discriminator="kind"),
]


class StructuredSection(StrictPayloadModel):
    """Bounded evidence rows eligible for the internal TOON codec only."""

    model_config = ConfigDict(extra="forbid", frozen=True)

    rows: tuple[StructuredEvidenceRow, ...] = Field(max_length=TOON_MAX_ROWS)


class EncodedSection(StrictPayloadModel):
    """A validated encoded section plus its independent integrity receipt."""

    model_config = ConfigDict(extra="forbid", frozen=True)

    codec: TOONCodecDecision
    payload: str
    content_hash: str = Field(pattern=r"^[0-9a-f]{64}$")
    token_count: StrictInt = Field(ge=0, le=TOON_MAX_TOKENS)
    source_rows: StrictInt = Field(ge=0, le=TOON_MAX_ROWS)

    @model_validator(mode="after")
    def _validate_payload(self) -> "EncodedSection":
        if len(self.payload.encode("utf-8")) > TOON_MAX_PAYLOAD_BYTES:
            raise ValueError("TOON payload exceeds the 64 KiB UTF-8 limit")
        if hashlib.sha256(self.payload.encode("utf-8")).hexdigest() != self.content_hash:
            raise ValueError("TOON payload content hash mismatch")
        return self


def _json_scalar(value: str | None) -> str:
    raw = json_dumps(value, ensure_ascii=False).encode("utf-8")
    return base64.urlsafe_b64encode(raw).decode("ascii")


def _row_line(row: StructuredEvidenceRow) -> str:
    if isinstance(row, StructuredBrainCellRow):
        return "|".join(("B", str(row.cell_id), row.content_hash, _json_scalar(row.title)))
    return "|".join(("E", str(row.edge_id), str(row.revision_id), row.content_hash, row.relation.value))


def encode_engram_evidence_section(section: StructuredSection) -> EncodedSection:
    """Encode one bounded typed section without exposing a general codec API."""
    payload = "TOON/0" if not section.rows else "TOON/0\n" + "\n".join(_row_line(row) for row in section.rows)
    encoded = payload.encode("utf-8")
    if len(encoded) > TOON_MAX_PAYLOAD_BYTES:
        raise TOONCodecError("TOON payload exceeds the 64 KiB UTF-8 limit")
    return EncodedSection(
        codec="toon",
        payload=payload,
        content_hash=hashlib.sha256(encoded).hexdigest(),
        token_count=len(payload.split()),
        source_rows=len(section.rows),
    )


def _decode_line(line: str) -> StructuredEvidenceRow:
    fields = line.split("|")
    if fields[:1] == ["B"] and len(fields) == 4:
        try:
            raw = base64.b64decode(fields[3], altchars=b"-_", validate=True)
            if base64.urlsafe_b64encode(raw).decode("ascii") != fields[3]:
                raise TOONCodecError("noncanonical BrainCell title encoding")
            title = json_loads(raw)
        except (UnicodeDecodeError, ValueError, binascii.Error) as exc:
            raise TOONCodecError("invalid BrainCell title encoding") from exc
        if title is not None and not isinstance(title, str):
            raise TOONCodecError("BrainCell title must be a string or null")
        return StructuredBrainCellRow(cell_id=UUID(fields[1]), content_hash=fields[2], title=title)
    if fields[:1] == ["E"] and len(fields) == 5:
        return StructuredCellEdgeRow(
            edge_id=UUID(fields[1]),
            revision_id=UUID(fields[2]),
            content_hash=fields[3],
            relation=CellRelation(fields[4]),
        )
    raise TOONCodecError("unsupported TOON v0 row")


def decode_engram_evidence_section(section: EncodedSection) -> StructuredSection:
    """Decode only an exact, integrity-checked TOON v0 section."""
    if section.codec != "toon":
        raise TOONCodecError("only TOON sections may be decoded")
    if section.payload == "TOON/0":
        if section.source_rows != 0:
            raise TOONCodecError("TOON source row count mismatch")
        return StructuredSection(rows=())
    if not section.payload.startswith("TOON/0\n"):
        raise TOONCodecError("unsupported TOON version")
    lines = section.payload.split("\n")[1:]
    if len(lines) != section.source_rows:
        raise TOONCodecError("TOON source row count mismatch")
    if not lines or any(not line for line in lines):
        raise TOONCodecError("TOON payload contains an empty row")
    try:
        decoded = StructuredSection(rows=tuple(_decode_line(line) for line in lines))
    except ValueError as exc:
        raise TOONCodecError("TOON row violates its closed contract") from exc
    if encode_engram_evidence_section(decoded).payload != section.payload:
        raise TOONCodecError("noncanonical TOON payload")
    return decoded


__all__ = (
    "EncodedSection",
    "StructuredBrainCellRow",
    "StructuredCellEdgeRow",
    "StructuredEvidenceRow",
    "StructuredSection",
    "TOONCodecDecision",
)
