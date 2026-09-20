from __future__ import annotations

import math
import struct
from base64 import b64decode, b64encode
from binascii import Error as Base64Error
from hashlib import sha256
from typing import Callable, TypeVar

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


def _encode_value(value: object, output: bytearray, depth: int = 0) -> None:
    if depth > MAX_WIRE_DEPTH:
        raise CellEdgeCodecError("wire value exceeds maximum depth")
    if value is None or isinstance(value, bool):
        output.append(78 if value is None else 84 if value else 70)
    elif isinstance(value, int):
        if not -(2**63) <= value < 2**63:
            raise CellEdgeCodecError("integer is outside canonical range")
        output.extend(struct.pack(">cq", b"I", value))
    elif isinstance(value, float):
        if not math.isfinite(value):
            raise CellEdgeCodecError("float must be finite")
        output.extend(struct.pack(">cd", b"D", value))
    elif isinstance(value, (str, bytes)):
        encoded = value.encode("utf-8") if isinstance(value, str) else value
        if len(encoded) > MAX_WIRE_BYTES:
            raise CellEdgeCodecError("wire value exceeds maximum size")
        output.append(83 if isinstance(value, str) else 66)
        output.extend(len(encoded).to_bytes(4, "big"))
        output.extend(encoded)
    elif is_object_sequence(value):
        if len(value) > MAX_WIRE_ITEMS:
            raise CellEdgeCodecError("wire array exceeds maximum size")
        output.append(65)
        output.extend(len(value).to_bytes(4, "big"))
        for item in value:
            _encode_value(item, output, depth + 1)
    elif is_object_dict(value):
        if len(value) > MAX_WIRE_ITEMS:
            raise CellEdgeCodecError("wire map exceeds maximum size")
        items = [(text_key.encode("utf-8"), item) for text_key, item in value.items()]
        items.sort()
        output.append(77)
        output.extend(len(items).to_bytes(4, "big"))
        for key, item in items:
            if len(key) > MAX_WIRE_BYTES:
                raise CellEdgeCodecError("wire value exceeds maximum size")
            output.extend(len(key).to_bytes(4, "big"))
            output.extend(key)
            _encode_value(item, output, depth + 1)
    else:
        raise CellEdgeCodecError("wire value has unsupported type")


def _decode_value(data: bytes, offset: int = 0, depth: int = 0) -> tuple[object, int]:
    if depth > MAX_WIRE_DEPTH or offset >= len(data):
        raise CellEdgeCodecError("truncated or deeply nested wire value")
    tag, offset = data[offset], offset + 1
    if tag in {78, 70, 84}:
        return {78: None, 70: False, 84: True}[tag], offset
    if tag == 73:
        if offset + 8 > len(data):
            raise CellEdgeCodecError("truncated integer")
        return struct.unpack_from(">q", data, offset)[0], offset + 8
    if tag == 68:
        if offset + 8 > len(data):
            raise CellEdgeCodecError("truncated float")
        value = struct.unpack_from(">d", data, offset)[0]
        if not math.isfinite(value):
            raise CellEdgeCodecError("float must be finite")
        return value, offset + 8
    if tag in {83, 66}:
        if offset + 4 > len(data):
            raise CellEdgeCodecError("truncated wire length")
        length, offset = struct.unpack_from(">I", data, offset)[0], offset + 4
        end = offset + length
        if end > len(data):
            raise CellEdgeCodecError("truncated byte value")
        raw = data[offset:end]
        if tag == 66:
            return raw, end
        try:
            return raw.decode("utf-8"), end
        except UnicodeDecodeError as error:
            raise CellEdgeCodecError("invalid utf-8 string") from error
    if tag == 65:
        if offset + 4 > len(data):
            raise CellEdgeCodecError("truncated wire length")
        count, offset = struct.unpack_from(">I", data, offset)[0], offset + 4
        if count > MAX_WIRE_ITEMS:
            raise CellEdgeCodecError("wire array exceeds maximum size")
        values: list[object] = []
        for _ in range(count):
            value, offset = _decode_value(data, offset, depth + 1)
            values.append(value)
        return values, offset
    if tag == 77:
        if offset + 4 > len(data):
            raise CellEdgeCodecError("truncated wire length")
        count, offset = struct.unpack_from(">I", data, offset)[0], offset + 4
        if count > MAX_WIRE_ITEMS:
            raise CellEdgeCodecError("wire map exceeds maximum size")
        result: dict[str, object] = {}
        previous_key: bytes | None = None
        for _ in range(count):
            if offset + 4 > len(data):
                raise CellEdgeCodecError("truncated wire length")
            key_length, offset = struct.unpack_from(">I", data, offset)[0], offset + 4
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


def _matches_canonical_structure(decoded: object, normalized: object) -> bool:
    if type(decoded) is not type(normalized):
        return False
    if isinstance(decoded, float):
        return struct.pack(">d", decoded) == struct.pack(">d", normalized)
    if is_object_sequence(decoded) and is_object_sequence(normalized):
        return len(decoded) == len(normalized) and all(
            _matches_canonical_structure(item, expected) for item, expected in zip(decoded, normalized, strict=True)
        )
    if is_object_dict(decoded) and is_object_dict(normalized):
        return decoded.keys() == normalized.keys() and all(
            _matches_canonical_structure(item, normalized[key]) for key, item in decoded.items()
        )
    return decoded == normalized


def _encode_payload(kind: str, payload: StrictPayloadModel) -> ContextUnitPayload:
    encoded = bytearray(WIRE_MAGIC)
    _encode_value({"kind": kind, "payload": payload.model_dump(mode="json")}, encoded)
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


def _decode_payload(payload: object, expected_kind: str, model: type[_PayloadModel]) -> _PayloadModel:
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
    if not _matches_canonical_structure(value, {"kind": expected_kind, "payload": decoded.model_dump(mode="json")}):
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
    encoded = bytearray()
    _encode_value(content.model_dump(mode="json"), encoded)
    return sha256(encoded).hexdigest()


def cell_edge_command_bytes(
    command: CreateCellEdgeMutation | ReviseCellEdgeMutation,
) -> bytes:
    """Return the canonical bytes retained by the tenant-scoped command ledger."""
    encoded = bytearray(WIRE_MAGIC)
    _encode_value(command.model_dump(mode="json"), encoded)
    return bytes(encoded)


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
    if not _matches_canonical_structure(value, decoded.model_dump(mode="json")):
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


def decode_create_cell_edges_result(payload: object) -> CellEdgeBatchResult:
    return _decode_payload(payload, "create_result", CellEdgeBatchResult)


def encode_revise_cell_edges_result(payload: CellEdgeBatchResult) -> ContextUnitPayload:
    return _encode_payload("revise_result", payload)


def decode_revise_cell_edges_result(payload: object) -> CellEdgeBatchResult:
    return _decode_payload(payload, "revise_result", CellEdgeBatchResult)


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

    def largest_fitting(high: int, make: Callable[[int], CellGraphTraversal]) -> int:
        low = 0
        while low < high:
            midpoint = (low + high + 1) // 2
            try:
                _encode_payload("traverse_result", make(midpoint))
            except CellEdgeCodecError:
                high = midpoint - 1
            else:
                low = midpoint
        return low

    retained_edge_count = largest_fitting(len(payload.edges), candidate)
    retained_ids = {
        cell_id
        for edge in payload.edges[:retained_edge_count]
        for cell_id in (edge.source_cell_id, edge.target_cell_id)
    }
    extra_node_total = sum(node.cell_id not in retained_ids for node in payload.nodes)
    retained_node_count = largest_fitting(extra_node_total, lambda count: candidate(retained_edge_count, count))
    return _encode_payload("traverse_result", candidate(retained_edge_count, retained_node_count))


def decode_traverse_cell_graph_result(payload: object) -> CellGraphTraversal:
    return _decode_payload(payload, "traverse_result", CellGraphTraversal)
