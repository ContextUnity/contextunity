"""Typed matching for CellEdge replay receipts invalidated by source purge."""

from __future__ import annotations

from collections.abc import Iterable

from contextunity.core.cell_edges import CellEdgeCodecError, decode_cell_edge_command
from contextunity.core.parsing import json_loads
from contextunity.core.types import is_object_dict, is_object_list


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


def receipt_payloads_contain_cell_ids(
    payloads: Iterable[object],
    cell_ids: frozenset[str],
) -> bool:
    """Match a replay receipt when any canonical/result payload names a Cell."""
    return any(encoded_payload_contains_cell_ids(payload, cell_ids) for payload in payloads)


__all__ = [
    "encoded_payload_contains_cell_ids",
    "payload_contains_cell_ids",
    "receipt_payloads_contain_cell_ids",
]
