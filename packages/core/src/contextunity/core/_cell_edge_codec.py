"""Canonical CellEdge binary codec and replay validation."""

from __future__ import annotations

import math
import struct
from base64 import b64decode, b64encode
from binascii import Error as Base64Error
from hashlib import sha256
from typing import TypeVar

from contextunity.core._cell_edge_models import (
    CELL_EDGE_BASE64_TAG,
    CELL_EDGE_FORMAT_VERSION,
    MAX_TAGGED_WIRE_LENGTH,
    MAX_WIRE_BYTES,
    MAX_WIRE_DEPTH,
    MAX_WIRE_ITEMS,
    WIRE_MAGIC,
    CellEdgeBatchResult,
    CellEdgeProjection,
    CellEdgeRevisionContent,
    CellEdgeWirePayload,
    CellGraphTraversal,
    CreateCellEdgeMutation,
    CreateCellEdgesInput,
    ReviseCellEdgeMutation,
    ReviseCellEdgesInput,
    TraverseCellGraphInput,
)
from contextunity.core.sdk.types import StrictPayloadModel
from contextunity.core.types import ContextUnitPayload, is_object_dict, is_object_sequence
from pydantic import ValidationError

_PayloadModel = TypeVar("_PayloadModel", bound=StrictPayloadModel)


class CellEdgeCodecError(ValueError):
    """One external-safe failure class for malformed CellEdge wire bytes."""


def _pack_length(length: int) -> bytes:
    if length > MAX_WIRE_BYTES:
        raise CellEdgeCodecError("wire value exceeds maximum size")
    return struct.pack(">I", length)


def _encode_value(value: object, depth: int = 0) -> bytes:
    if depth > MAX_WIRE_DEPTH:
        raise CellEdgeCodecError("wire value exceeds maximum depth")
    if value is None:
        return b"N"
    if value is False:
        return b"F"
    if value is True:
        return b"T"
    if isinstance(value, int):
        if not -(2**63) <= value < 2**63:
            raise CellEdgeCodecError("integer is outside canonical range")
        return b"I" + struct.pack(">q", value)
    if isinstance(value, float):
        if not math.isfinite(value):
            raise CellEdgeCodecError("float must be finite")
        return b"D" + struct.pack(">d", value)
    if isinstance(value, str):
        encoded = value.encode("utf-8")
        return b"S" + _pack_length(len(encoded)) + encoded
    if isinstance(value, bytes):
        return b"B" + _pack_length(len(value)) + value
    if is_object_sequence(value):
        if len(value) > MAX_WIRE_ITEMS:
            raise CellEdgeCodecError("wire array exceeds maximum size")
        return b"A" + _pack_length(len(value)) + b"".join(_encode_value(item, depth + 1) for item in value)
    if is_object_dict(value):
        if len(value) > MAX_WIRE_ITEMS:
            raise CellEdgeCodecError("wire map exceeds maximum size")
        items = sorted(((key.encode("utf-8"), item) for key, item in value.items()), key=lambda row: row[0])
        encoded_items = b"".join(_pack_length(len(key)) + key + _encode_value(item, depth + 1) for key, item in items)
        return b"M" + _pack_length(len(items)) + encoded_items
    raise CellEdgeCodecError("wire value has unsupported type")


def _read_length(data: bytes, offset: int) -> tuple[int, int]:
    if offset + 4 > len(data):
        raise CellEdgeCodecError("truncated wire length")
    return struct.unpack(">I", data[offset : offset + 4])[0], offset + 4


def _decode_value(data: bytes, offset: int = 0, depth: int = 0) -> tuple[object, int]:
    if depth > MAX_WIRE_DEPTH or offset >= len(data):
        raise CellEdgeCodecError("truncated or deeply nested wire value")
    tag = data[offset : offset + 1]
    offset += 1
    if tag == b"N":
        return None, offset
    if tag == b"F":
        return False, offset
    if tag == b"T":
        return True, offset
    if tag == b"I":
        if offset + 8 > len(data):
            raise CellEdgeCodecError("truncated integer")
        return struct.unpack(">q", data[offset : offset + 8])[0], offset + 8
    if tag == b"D":
        if offset + 8 > len(data):
            raise CellEdgeCodecError("truncated float")
        value = struct.unpack(">d", data[offset : offset + 8])[0]
        if not math.isfinite(value):
            raise CellEdgeCodecError("float must be finite")
        return value, offset + 8
    if tag in {b"S", b"B"}:
        length, offset = _read_length(data, offset)
        end = offset + length
        if end > len(data):
            raise CellEdgeCodecError("truncated byte value")
        raw = data[offset:end]
        if tag == b"B":
            return raw, end
        try:
            return raw.decode("utf-8"), end
        except UnicodeDecodeError as error:
            raise CellEdgeCodecError("invalid utf-8 string") from error
    if tag == b"A":
        count, offset = _read_length(data, offset)
        if count > MAX_WIRE_ITEMS:
            raise CellEdgeCodecError("wire array exceeds maximum size")
        values: list[object] = []
        for _ in range(count):
            value, offset = _decode_value(data, offset, depth + 1)
            values.append(value)
        return values, offset
    if tag == b"M":
        count, offset = _read_length(data, offset)
        if count > MAX_WIRE_ITEMS:
            raise CellEdgeCodecError("wire map exceeds maximum size")
        result: dict[str, object] = {}
        previous_key: bytes | None = None
        for _ in range(count):
            key_length, offset = _read_length(data, offset)
            end = offset + key_length
            if end > len(data):
                raise CellEdgeCodecError("truncated map key")
            raw_key = data[offset:end]
            if previous_key is not None and raw_key <= previous_key:
                raise CellEdgeCodecError("map keys are duplicate or non-canonical")
            previous_key = raw_key
            try:
                key = raw_key.decode("utf-8")
            except UnicodeDecodeError as error:
                raise CellEdgeCodecError("invalid utf-8 map key") from error
            value, offset = _decode_value(data, end, depth + 1)
            result[key] = value
        return result, offset
    raise CellEdgeCodecError("unknown wire tag")


def _encode_payload(kind: str, payload: StrictPayloadModel) -> ContextUnitPayload:
    encoded = WIRE_MAGIC + _encode_value({"kind": kind, "payload": payload.model_dump(mode="json")})
    if len(encoded) > MAX_WIRE_BYTES:
        raise CellEdgeCodecError("CellEdge payload exceeds maximum wire size")
    return CellEdgeWirePayload(
        canonical_payload_bytes=CELL_EDGE_BASE64_TAG + b64encode(encoded).decode("ascii")
    ).model_dump(mode="json")


def encode_create_cell_edges(payload: CreateCellEdgesInput) -> ContextUnitPayload:
    return _encode_payload("create", payload)


def encode_revise_cell_edges(payload: ReviseCellEdgesInput) -> ContextUnitPayload:
    return _encode_payload("revise", payload)


def encode_traverse_cell_graph(payload: TraverseCellGraphInput) -> ContextUnitPayload:
    return _encode_payload("traverse", payload)


def decode_tagged_cell_edge_bytes(value: object) -> bytes:
    """Decode the sole bounded canonical tagged-base64 CellEdge representation."""
    if not isinstance(value, str) or not value.startswith(CELL_EDGE_BASE64_TAG):
        raise CellEdgeCodecError("invalid CellEdge tagged base64")
    if len(value) > MAX_TAGGED_WIRE_LENGTH:
        raise CellEdgeCodecError("CellEdge payload exceeds maximum wire size")
    encoded = value.removeprefix(CELL_EDGE_BASE64_TAG)
    try:
        raw = b64decode(encoded, validate=True)
    except (Base64Error, ValueError) as error:
        raise CellEdgeCodecError("invalid CellEdge tagged base64") from error
    if b64encode(raw).decode("ascii") != encoded:
        raise CellEdgeCodecError("non-canonical CellEdge tagged base64")
    if len(raw) > MAX_WIRE_BYTES:
        raise CellEdgeCodecError("CellEdge payload exceeds maximum wire size")
    return raw


def _decode_payload(
    payload: object,
    expected_kind: str,
    model: type[_PayloadModel],
) -> _PayloadModel:
    try:
        wire_payload = CellEdgeWirePayload.model_validate(payload)
    except ValidationError as error:
        raise CellEdgeCodecError("invalid CellEdge v1 payload") from error
    raw = decode_tagged_cell_edge_bytes(wire_payload.canonical_payload_bytes)
    if not raw.startswith(WIRE_MAGIC):
        raise CellEdgeCodecError("invalid CellEdge wire framing")
    value, offset = _decode_value(raw, len(WIRE_MAGIC))
    if offset != len(raw) or not is_object_dict(value):
        raise CellEdgeCodecError("non-canonical CellEdge payload")
    if set(value) != {"kind", "payload"} or value["kind"] != expected_kind:
        raise CellEdgeCodecError("wrong CellEdge command kind")
    try:
        decoded = model.model_validate(value["payload"])
    except ValidationError as error:
        raise CellEdgeCodecError("invalid CellEdge payload") from error
    canonical = _encode_payload(expected_kind, decoded)["canonical_payload_bytes"]
    if not isinstance(canonical, str) or b64decode(canonical.removeprefix(CELL_EDGE_BASE64_TAG), validate=True) != raw:
        raise CellEdgeCodecError("non-canonical CellEdge payload")
    return decoded


def decode_create_cell_edges(payload: object) -> CreateCellEdgesInput:
    return _decode_payload(payload, "create", CreateCellEdgesInput)


def decode_revise_cell_edges(payload: object) -> ReviseCellEdgesInput:
    return _decode_payload(payload, "revise", ReviseCellEdgesInput)


def decode_traverse_cell_graph(payload: object) -> TraverseCellGraphInput:
    return _decode_payload(payload, "traverse", TraverseCellGraphInput)


def cell_edge_revision_content_hash(content: CellEdgeRevisionContent) -> str:
    """Return the stable digest of one complete immutable revision state."""
    return sha256(_encode_value(content.model_dump(mode="json"))).hexdigest()


def cell_edge_command_bytes(
    command: CreateCellEdgeMutation | ReviseCellEdgeMutation,
) -> bytes:
    """Return the canonical bytes retained by the tenant-scoped command ledger."""
    return WIRE_MAGIC + _encode_value(command.model_dump(mode="json"))


def cell_edge_command_digest(
    command: CreateCellEdgeMutation | ReviseCellEdgeMutation,
) -> str:
    """Return the stable semantic digest for one create or revise command."""
    return sha256(cell_edge_command_bytes(command)).hexdigest()


def decode_cell_edge_command(
    canonical_payload_bytes: bytes,
) -> CreateCellEdgeMutation | ReviseCellEdgeMutation:
    """Decode and canonicality-check one persisted command-ledger entry."""
    raw = canonical_payload_bytes
    if len(raw) > MAX_WIRE_BYTES:
        raise CellEdgeCodecError("CellEdge command exceeds maximum wire size")
    if not raw.startswith(WIRE_MAGIC):
        raise CellEdgeCodecError("invalid CellEdge command wire framing")
    value, offset = _decode_value(raw, len(WIRE_MAGIC))
    if offset != len(raw) or not is_object_dict(value):
        raise CellEdgeCodecError("non-canonical CellEdge command")
    operation = value.get("operation")
    model: type[CreateCellEdgeMutation | ReviseCellEdgeMutation]
    if operation == "create":
        model = CreateCellEdgeMutation
    elif operation == "revise":
        model = ReviseCellEdgeMutation
    else:
        raise CellEdgeCodecError("unknown CellEdge command operation")
    try:
        decoded = model.model_validate(value)
    except ValidationError as error:
        raise CellEdgeCodecError("invalid CellEdge command") from error
    if cell_edge_command_bytes(decoded) != raw:
        raise CellEdgeCodecError("non-canonical CellEdge command")
    return decoded


def validate_cell_edge_command_replay(
    command: CreateCellEdgeMutation | ReviseCellEdgeMutation,
    *,
    format_version: object,
    canonical_payload_bytes: object,
    semantic_digest: object,
    decision: object,
    result_payload: object,
) -> CellEdgeProjection:
    """Validate a persisted command-ledger row before returning its replay projection."""
    expected_bytes = cell_edge_command_bytes(command)
    if (
        format_version != CELL_EDGE_FORMAT_VERSION
        or canonical_payload_bytes != expected_bytes
        or semantic_digest != sha256(expected_bytes).hexdigest()
        or decision != "applied"
    ):
        raise CellEdgeCodecError("persisted CellEdge command ledger is inconsistent")
    projection = CellEdgeProjection.model_validate(result_payload)
    if (
        projection.origin != "api"
        or projection.weight != command.weight
        or projection.evidence_refs != command.evidence_refs
        or projection.review != command.review
    ):
        raise CellEdgeCodecError("persisted CellEdge replay projection is inconsistent")
    if isinstance(command, CreateCellEdgeMutation):
        if (
            projection.source_cell_id != command.source_cell_id
            or projection.target_cell_id != command.target_cell_id
            or projection.relation != command.relation
        ):
            raise CellEdgeCodecError("persisted CellEdge create replay is inconsistent")
    elif projection.edge_id != command.edge_id:
        raise CellEdgeCodecError("persisted CellEdge revise replay is inconsistent")
    return projection


def encode_create_cell_edges_result(payload: CellEdgeBatchResult) -> ContextUnitPayload:
    return _encode_payload("create_result", payload)


def encode_revise_cell_edges_result(payload: CellEdgeBatchResult) -> ContextUnitPayload:
    return _encode_payload("revise_result", payload)


def encode_traverse_cell_graph_result(payload: CellGraphTraversal) -> ContextUnitPayload:
    try:
        return _encode_payload("traverse_result", payload)
    except CellEdgeCodecError as error:
        if "maximum wire size" not in str(error):
            raise

    def candidate(edge_count: int, extra_node_count: int = 0) -> CellGraphTraversal:
        edges = payload.edges[:edge_count]
        required_ids = {cell_id for edge in edges for cell_id in (edge.source_cell_id, edge.target_cell_id)}
        extra_ids = tuple(node.cell_id for node in payload.nodes if node.cell_id not in required_ids)[:extra_node_count]
        included_ids = required_ids.union(extra_ids)
        return CellGraphTraversal(
            nodes=tuple(node for node in payload.nodes if node.cell_id in included_ids),
            edges=edges,
            truncated=True,
        )

    low = 0
    high = len(payload.edges)
    while low < high:
        midpoint = (low + high + 1) // 2
        try:
            _encode_payload("traverse_result", candidate(midpoint))
        except CellEdgeCodecError:
            high = midpoint - 1
        else:
            low = midpoint

    retained_edge_count = low
    retained_ids = {
        cell_id
        for edge in payload.edges[:retained_edge_count]
        for cell_id in (edge.source_cell_id, edge.target_cell_id)
    }
    extra_node_total = sum(node.cell_id not in retained_ids for node in payload.nodes)
    low = 0
    high = extra_node_total
    while low < high:
        midpoint = (low + high + 1) // 2
        try:
            _encode_payload(
                "traverse_result",
                candidate(retained_edge_count, midpoint),
            )
        except CellEdgeCodecError:
            high = midpoint - 1
        else:
            low = midpoint
    return _encode_payload(
        "traverse_result",
        candidate(retained_edge_count, low),
    )


def decode_create_cell_edges_result(payload: object) -> CellEdgeBatchResult:
    return _decode_payload(payload, "create_result", CellEdgeBatchResult)


def decode_revise_cell_edges_result(payload: object) -> CellEdgeBatchResult:
    return _decode_payload(payload, "revise_result", CellEdgeBatchResult)


def decode_traverse_cell_graph_result(payload: object) -> CellGraphTraversal:
    return _decode_payload(payload, "traverse_result", CellGraphTraversal)
