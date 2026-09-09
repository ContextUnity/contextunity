"""Typed matching for CellEdge replay receipts invalidated by source purge."""

from __future__ import annotations

from collections.abc import Iterable

from contextunity.core.cell_edges import (
    CellEdgeCodecError,
    CellEdgeRevisionRef,
    decode_cell_edge_command,
)
from contextunity.core.engrams import EngramEvidenceUuidRef
from contextunity.core.parsing import json_loads
from contextunity.core.types import is_object_dict, is_object_list
from pydantic import ValidationError


def payload_contains_cell_ids(value: object, cell_ids: frozenset[str]) -> bool:
    """Return whether a decoded JSON payload names one of the purged Cells."""
    if not cell_ids:
        return False
    if isinstance(value, str):
        return value in cell_ids
    if is_object_list(value):
        return any(payload_contains_cell_ids(item, cell_ids) for item in value)
    if is_object_dict(value):
        return any(payload_contains_cell_ids(item, cell_ids) for item in value.values())
    return False


def encoded_payload_contains_cell_ids(
    value: object,
    cell_ids: frozenset[str],
) -> bool:
    """Decode one stored JSON/JSONB payload and inspect its typed value tree."""
    if isinstance(value, memoryview):
        value = value.tobytes()
    if isinstance(value, (bytes, bytearray)):
        raw = bytes(value).lstrip()
        try:
            return payload_contains_cell_ids(json_loads(raw), cell_ids)
        except ValueError:
            pass
        try:
            command = decode_cell_edge_command(bytes(value))
        except CellEdgeCodecError:
            return False
        return payload_contains_cell_ids(command.model_dump(mode="json"), cell_ids)
    if isinstance(value, str):
        try:
            return payload_contains_cell_ids(json_loads(value), cell_ids)
        except ValueError:
            return value in cell_ids
    return payload_contains_cell_ids(value, cell_ids)


def canonical_receipt_contains_cell_ids(value: object, cell_ids: frozenset[str]) -> bool:
    """Decode one canonical CellEdge command receipt or reject corrupt stored bytes."""
    if isinstance(value, memoryview):
        value = value.tobytes()
    if not isinstance(value, (bytes, bytearray)):
        raise ValueError("canonical CellEdge receipt is not bytes")
    try:
        command = decode_cell_edge_command(bytes(value))
    except CellEdgeCodecError as exc:
        raise ValueError("canonical CellEdge receipt is malformed") from exc
    return payload_contains_cell_ids(command.model_dump(mode="json"), cell_ids)


def receipt_payloads_contain_cell_ids(
    payloads: Iterable[object],
    cell_ids: frozenset[str],
) -> bool:
    """Match a replay receipt when any canonical/result payload names a Cell."""
    return any(encoded_payload_contains_cell_ids(payload, cell_ids) for payload in payloads)


def is_supported_engram_evidence_reference(value: object) -> bool:
    """Accept only the exact persisted evidence variants resolved by source purge."""
    try:
        decoded = json_loads(value) if isinstance(value, str) else value
        if not is_object_dict(decoded):
            return False
        kind = decoded.get("kind")
        if kind == "brain_cell":
            _ = EngramEvidenceUuidRef.model_validate(decoded)
            return True
        if kind == "cell_edge_revision":
            _ = CellEdgeRevisionRef.model_validate(decoded)
            return True
    except (TypeError, ValidationError, ValueError):
        return False
    return False


__all__ = [
    "canonical_receipt_contains_cell_ids",
    "encoded_payload_contains_cell_ids",
    "is_supported_engram_evidence_reference",
    "payload_contains_cell_ids",
    "receipt_payloads_contain_cell_ids",
]
