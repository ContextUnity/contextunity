"""Closed CellEdge wire-contract tests."""

from __future__ import annotations

import struct
from base64 import b64decode, b64encode
from collections.abc import Callable
from datetime import UTC, datetime
from uuid import uuid4

import pytest
from contextunity.core import _cell_edge_codec as cell_edge_codec
from contextunity.core import brain_pb2
from contextunity.core._cell_edge_models import MAX_TAGGED_WIRE_LENGTH, MAX_WIRE_BYTES
from contextunity.core.cell_edges import (
    CELL_EDGE_FORMAT_VERSION,
    CellEdgeBatchItem,
    CellEdgeBatchResult,
    CellEdgeCodecError,
    CellEdgeFault,
    CellEdgeFaultCode,
    CellEdgeProjection,
    CellEdgeReviewInput,
    CellEdgeRevisionContent,
    CellEdgeRevisionRef,
    CellGraphEdge,
    CellGraphNode,
    CellGraphTraversal,
    CellRelation,
    CreateCellEdgeMutation,
    CreateCellEdgesInput,
    ReviseCellEdgeMutation,
    ReviseCellEdgesInput,
    TraverseCellGraphInput,
    cell_edge_command_bytes,
    cell_edge_revision_content_hash,
    decode_cell_edge_command,
    decode_create_cell_edges,
    decode_create_cell_edges_result,
    decode_revise_cell_edges,
    decode_revise_cell_edges_result,
    decode_traverse_cell_graph,
    decode_traverse_cell_graph_result,
    encode_create_cell_edges,
    encode_create_cell_edges_result,
    encode_revise_cell_edges,
    encode_revise_cell_edges_result,
    encode_traverse_cell_graph,
    encode_traverse_cell_graph_result,
)
from contextunity.core.sdk import CreateCellEdgesInput as SdkCreateCellEdgesInput
from contextunity.core.search_cells import SearchScope
from contextunity.core.types import ContextUnitPayload


def _wire_bytes(payload: ContextUnitPayload) -> bytes:
    tagged = payload["canonical_payload_bytes"]
    assert isinstance(tagged, str)
    assert tagged.startswith("base64:")
    return b64decode(tagged.removeprefix("base64:"), validate=True)


def _wire_payload(raw: bytes, **updates: object) -> ContextUnitPayload:
    payload: ContextUnitPayload = {
        "format_version": CELL_EDGE_FORMAT_VERSION,
        "canonical_payload_bytes": "base64:" + b64encode(raw).decode("ascii"),
    }
    payload.update(updates)
    return payload


def _create_input() -> CreateCellEdgesInput:
    return CreateCellEdgesInput(
        tenant_id="tenant-a",
        mutations=(
            CreateCellEdgeMutation(
                command_id=uuid4(),
                source_cell_id=uuid4(),
                target_cell_id=uuid4(),
                relation=CellRelation.SUPPORTS,
                weight=0.5,
                evidence_refs=(),
                review=CellEdgeReviewInput(review_state="not_required"),
            ),
        ),
    )


def _projection() -> CellEdgeProjection:
    timestamp = datetime(2026, 7, 30, tzinfo=UTC)
    return CellEdgeProjection(
        tenant_id="tenant-a",
        edge_id=uuid4(),
        revision_id=uuid4(),
        revision_number=1,
        source_cell_id=uuid4(),
        target_cell_id=uuid4(),
        relation=CellRelation.SUPPORTS,
        weight=0.5,
        evidence_refs=(),
        review=CellEdgeReviewInput(review_state="not_required"),
        origin="api",
        created_at=timestamp,
        updated_at=timestamp,
    )


def test_batch_result_requires_one_item_per_contiguous_input_index() -> None:
    with pytest.raises(ValueError, match="at least 1"):
        CellEdgeBatchResult(decision="applied", items=())

    item = CellEdgeBatchItem(input_index=1, status="created", edge=_projection())
    with pytest.raises(ValueError, match="contiguous"):
        CellEdgeBatchResult(decision="applied", items=(item,))


def test_batch_result_rejects_partial_or_ambiguous_decisions() -> None:
    applied = CellEdgeBatchItem(input_index=0, status="created", edge=_projection())
    rejected = CellEdgeBatchItem(
        input_index=1,
        status="rejected",
        fault=CellEdgeFault(code=CellEdgeFaultCode.BATCH_ABORTED),
    )
    with pytest.raises(ValueError, match="all applied or all rejected"):
        CellEdgeBatchResult(decision="applied", items=(applied, rejected))

    duplicate = applied.model_copy(update={"input_index": 0})
    with pytest.raises(ValueError, match="contiguous"):
        CellEdgeBatchResult(decision="applied", items=(applied, duplicate))


def test_create_wire_round_trip_is_binary_and_exact() -> None:
    payload = _create_input()

    wire_payload = encode_create_cell_edges(payload)

    assert wire_payload["format_version"] == CELL_EDGE_FORMAT_VERSION
    assert not _wire_bytes(wire_payload).startswith(b"{")
    assert decode_create_cell_edges(wire_payload) == payload


def test_all_cell_edge_rpcs_use_universal_contextunit() -> None:
    service = brain_pb2.DESCRIPTOR.services_by_name["BrainService"]

    for method_name in ("CreateCellEdges", "ReviseCellEdges", "TraverseCellGraph"):
        method = service.methods_by_name[method_name]
        assert method.input_type.full_name == "contextunity.core.ContextUnit"
        assert method.output_type.full_name == "contextunity.core.ContextUnit"


def test_core_relation_enum_matches_the_closed_proto_vocabulary() -> None:
    proto_relations = {name for name in brain_pb2.CellRelation.keys() if name != "CELL_RELATION_UNSPECIFIED"}

    assert proto_relations == {relation.value for relation in CellRelation}
    assert SdkCreateCellEdgesInput is CreateCellEdgesInput


def test_command_ledger_bytes_decode_to_the_exact_mutation() -> None:
    mutation = _create_input().mutations[0]

    assert decode_cell_edge_command(cell_edge_command_bytes(mutation)) == mutation


def test_revision_hash_is_stable_and_sensitive_to_complete_revision_state() -> None:
    mutation = _create_input().mutations[0]
    content = CellEdgeRevisionContent(
        source_cell_id=mutation.source_cell_id,
        target_cell_id=mutation.target_cell_id,
        relation=mutation.relation,
        weight=mutation.weight,
        evidence_refs=mutation.evidence_refs,
        review=mutation.review,
        origin="api",
    )

    baseline = cell_edge_revision_content_hash(content)

    assert cell_edge_revision_content_hash(content.model_copy()) == baseline
    assert cell_edge_revision_content_hash(content.model_copy(update={"weight": 0.75})) != baseline
    assert cell_edge_revision_content_hash(content.model_copy(update={"origin": "migration"})) != baseline


def test_revision_content_rejects_unreviewed_opposes_without_evidence() -> None:
    with pytest.raises(ValueError, match="OPPOSES requires evidence"):
        CellEdgeRevisionContent(
            source_cell_id=uuid4(),
            target_cell_id=uuid4(),
            relation=CellRelation.OPPOSES,
            weight=0.5,
            evidence_refs=(),
            review=CellEdgeReviewInput(review_state="not_required"),
            origin="api",
        )


def test_decoder_rejects_wrong_command_kind_before_domain_use() -> None:
    envelope = encode_create_cell_edges(_create_input())

    with pytest.raises(CellEdgeCodecError, match="command kind"):
        decode_revise_cell_edges(envelope)


def test_decoder_rejects_duplicate_noncanonical_map_keys() -> None:
    duplicate_key = b"kind"
    raw = (
        b"CUCE\x01M"
        + struct.pack(">I", 2)
        + struct.pack(">I", len(duplicate_key))
        + duplicate_key
        + b"S"
        + struct.pack(">I", 6)
        + b"create"
        + struct.pack(">I", len(duplicate_key))
        + duplicate_key
        + b"S"
        + struct.pack(">I", 6)
        + b"create"
    )

    with pytest.raises(CellEdgeCodecError, match="duplicate or non-canonical"):
        decode_create_cell_edges(_wire_payload(raw))


def test_decoder_rejects_noncanonical_uuid_lexeme() -> None:
    payload = _create_input()
    source_id = payload.mutations[0].source_cell_id
    wire_payload = encode_create_cell_edges(payload)
    noncanonical = _wire_bytes(wire_payload).replace(
        str(source_id).encode(),
        str(source_id).upper().encode(),
        1,
    )

    with pytest.raises(CellEdgeCodecError, match="non-canonical"):
        decode_create_cell_edges(_wire_payload(noncanonical))


def test_decoder_translates_domain_validation_to_codec_error() -> None:
    wire_payload = encode_create_cell_edges(_create_input())
    invalid_relation = _wire_bytes(wire_payload).replace(
        b"SUPPORTS",
        b"INVALID!",
        1,
    )

    with pytest.raises(CellEdgeCodecError, match="invalid CellEdge payload"):
        decode_create_cell_edges(_wire_payload(invalid_relation))


def test_command_decoder_translates_domain_validation_to_codec_error() -> None:
    command = cell_edge_command_bytes(_create_input().mutations[0]).replace(
        b"SUPPORTS",
        b"INVALID!",
        1,
    )

    with pytest.raises(CellEdgeCodecError, match="invalid CellEdge command"):
        decode_cell_edge_command(command)


def test_create_preserves_duplicate_logical_identities_for_typed_batch_rejection() -> None:
    source_id = uuid4()
    target_id = uuid4()
    common = {
        "source_cell_id": source_id,
        "target_cell_id": target_id,
        "relation": CellRelation.SUPPORTS,
        "weight": 0.5,
        "evidence_refs": (),
        "review": CellEdgeReviewInput(review_state="not_required"),
    }
    payload = CreateCellEdgesInput(
        tenant_id="tenant-a",
        mutations=(
            CreateCellEdgeMutation(command_id=uuid4(), **common),
            CreateCellEdgeMutation(command_id=uuid4(), **common),
        ),
    )

    decoded = decode_create_cell_edges(encode_create_cell_edges(payload))

    assert decoded == payload
    assert len(decoded.mutations) == 2


def test_traversal_v1_round_trip_preserves_exact_provenance() -> None:
    source_id = uuid4()
    target_id = uuid4()
    traversal = CellGraphTraversal(
        nodes=tuple(
            CellGraphNode(
                cell_id=cell_id,
                cell_kind="concept",
                scope_path="portable.test",
                source_type="test",
                visibility="tenant",
            )
            for cell_id in (source_id, target_id)
        ),
        edges=(
            CellGraphEdge(
                edge_id=uuid4(),
                revision_id=uuid4(),
                source_cell_id=source_id,
                target_cell_id=target_id,
                relation=CellRelation.SUPPORTS,
                weight=0.5,
                depth=1,
                evidence_refs=(),
                review=CellEdgeReviewInput(review_state="not_required"),
                origin="api",
            ),
        ),
        truncated=False,
    )

    wire_payload = encode_traverse_cell_graph_result(traversal)
    decoded = decode_traverse_cell_graph_result(wire_payload)

    assert wire_payload["format_version"] == CELL_EDGE_FORMAT_VERSION
    assert decoded == traversal
    assert decoded.edges[0].origin == "api"
    assert set(decoded.edges[0].model_dump()) == {
        "edge_id",
        "revision_id",
        "source_cell_id",
        "target_cell_id",
        "relation",
        "weight",
        "depth",
        "evidence_refs",
        "review",
        "origin",
    }


def test_traversal_result_is_deterministically_truncated_to_wire_budget() -> None:
    cell_ids = tuple(uuid4() for _ in range(1_001))
    nodes = tuple(
        CellGraphNode(
            cell_id=cell_id,
            cell_kind="concept",
            scope_path="portable.test",
            source_type="test",
            visibility="tenant",
            display_label="x" * 256,
        )
        for cell_id in cell_ids
    )
    edges = tuple(
        CellGraphEdge(
            edge_id=uuid4(),
            revision_id=uuid4(),
            source_cell_id=cell_ids[index],
            target_cell_id=cell_ids[index + 1],
            relation=CellRelation.SUPPORTS,
            weight=0.5,
            depth=1,
            evidence_refs=(),
            review=CellEdgeReviewInput(review_state="not_required"),
            origin="api",
        )
        for index in range(1_000)
    )

    encoded = encode_traverse_cell_graph_result(CellGraphTraversal(nodes=nodes, edges=edges, truncated=False))
    decoded = decode_traverse_cell_graph_result(encoded)

    assert len(_wire_bytes(encoded)) <= 262_144
    assert decoded.truncated is True
    assert len(decoded.edges) < len(edges)
    assert {edge.source_cell_id for edge in decoded.edges}.union(edge.target_cell_id for edge in decoded.edges) <= {
        node.cell_id for node in decoded.nodes
    }


def test_decoder_rejects_non_v1_payload() -> None:
    canonical = encode_create_cell_edges(_create_input())
    unsupported = {
        **canonical,
        "format_version": f"{CELL_EDGE_FORMAT_VERSION[:-1]}2",
    }

    with pytest.raises(CellEdgeCodecError, match="invalid CellEdge v1 payload"):
        decode_create_cell_edges(unsupported)


def test_decoder_rejects_unknown_wire_payload_fields() -> None:
    payload = {**encode_create_cell_edges(_create_input()), "alternate": True}

    with pytest.raises(CellEdgeCodecError, match="invalid CellEdge v1 payload"):
        decode_create_cell_edges(payload)


@pytest.mark.parametrize(
    "encoded",
    [
        "not-tagged",
        "base64:***",
        "base64:AB==",
    ],
)
def test_decoder_rejects_invalid_or_noncanonical_tagged_base64(encoded: str) -> None:
    payload = {
        "format_version": CELL_EDGE_FORMAT_VERSION,
        "canonical_payload_bytes": encoded,
    }

    with pytest.raises(CellEdgeCodecError):
        decode_create_cell_edges(payload)


def test_decoder_rejects_trailing_canonical_bytes() -> None:
    canonical = encode_create_cell_edges(_create_input())

    with pytest.raises(CellEdgeCodecError, match="non-canonical"):
        decode_create_cell_edges(_wire_payload(_wire_bytes(canonical) + b"N"))


def test_every_contextunit_cell_edge_parser_rejects_each_noncanonical_outer_form() -> None:
    projection = _projection()
    create_result = CellEdgeBatchResult(
        decision="applied",
        items=(CellEdgeBatchItem(input_index=0, status="created", edge=projection),),
    )
    revise_result = CellEdgeBatchResult(
        decision="applied",
        items=(CellEdgeBatchItem(input_index=0, status="revised", edge=projection),),
    )
    parser_payloads: tuple[tuple[Callable[[object], object], ContextUnitPayload], ...] = (
        (decode_create_cell_edges, encode_create_cell_edges(_create_input())),
        (
            decode_revise_cell_edges,
            encode_revise_cell_edges(
                ReviseCellEdgesInput(
                    tenant_id="tenant-a",
                    mutations=(
                        ReviseCellEdgeMutation(
                            command_id=uuid4(),
                            edge_id=projection.edge_id,
                            expected_revision_id=projection.revision_id,
                            weight=0.75,
                            evidence_refs=(),
                            review=CellEdgeReviewInput(review_state="not_required"),
                        ),
                    ),
                )
            ),
        ),
        (
            decode_traverse_cell_graph,
            encode_traverse_cell_graph(
                TraverseCellGraphInput(
                    tenant_id="tenant-a",
                    entrypoint_ids=(projection.source_cell_id,),
                    scope=SearchScope(mode="tenant"),
                    max_hops=1,
                    limit=10,
                )
            ),
        ),
        (decode_create_cell_edges_result, encode_create_cell_edges_result(create_result)),
        (decode_revise_cell_edges_result, encode_revise_cell_edges_result(revise_result)),
        (
            decode_traverse_cell_graph_result,
            encode_traverse_cell_graph_result(CellGraphTraversal(nodes=(), edges=(), truncated=False)),
        ),
    )

    for parser, canonical in parser_payloads:
        raw = _wire_bytes(canonical)
        invalid_payloads: tuple[object, ...] = (
            {**canonical, "unknown": True},
            {**canonical, "format_version": "contextunity.celledge/v2"},
            {
                "format_version": CELL_EDGE_FORMAT_VERSION,
                "canonical_payload_bytes": "base64:***",
            },
            {
                "format_version": CELL_EDGE_FORMAT_VERSION,
                "canonical_payload_bytes": "base64:AB==",
            },
            _wire_payload(raw + b"N"),
            _wire_payload(b"x" * (MAX_WIRE_BYTES + 1)),
        )
        for payload in invalid_payloads:
            with pytest.raises(CellEdgeCodecError):
                parser(payload)


def test_command_ledger_parser_rejects_oversized_canonical_bytes() -> None:
    with pytest.raises(CellEdgeCodecError, match="maximum wire size"):
        decode_cell_edge_command(b"x" * (MAX_WIRE_BYTES + 1))


def test_tagged_bytes_reject_oversized_text_before_base64_decode(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    def fail_decode(*_args: object, **_kwargs: object) -> bytes:
        raise AssertionError("oversized tagged input reached base64 decoding")

    monkeypatch.setattr(cell_edge_codec, "b64decode", fail_decode)
    oversized = "base64:" + "A" * MAX_TAGGED_WIRE_LENGTH

    with pytest.raises(CellEdgeCodecError, match="maximum wire size"):
        cell_edge_codec.decode_tagged_cell_edge_bytes(oversized)


@pytest.mark.parametrize(
    "content_hash",
    [
        "",
        "a" * 63,
        "a" * 65,
        "A" * 64,
        "g" * 64,
        "sha256:" + "a" * 64,
    ],
)
def test_revision_ref_rejects_noncanonical_content_hash(content_hash: str) -> None:
    with pytest.raises(ValueError, match="content_hash"):
        CellEdgeRevisionRef(
            edge_id=uuid4(),
            revision_id=uuid4(),
            content_hash=content_hash,
        )
