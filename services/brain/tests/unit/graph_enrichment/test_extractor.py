"""Focused proofs for the closed deterministic document-graph extractor."""

from __future__ import annotations

import json
from hashlib import sha256
from uuid import UUID, uuid5

import pytest
from contextunity.core.cell_edges import CellRelation

from contextunity.brain.core.config import GraphEnrichmentConfig
from contextunity.brain.graph_enrichment import (
    GRAPH_ENRICHMENT_EXTRACTOR_ID,
    GraphEnrichmentBatchRejected,
    GraphEnrichmentExtractorRejected,
    GraphEnrichmentRequest,
    ImmutableSourceRevisionSnapshot,
    SnapshotMember,
)
from contextunity.brain.graph_enrichment._canonical import canonical_json_bytes
from contextunity.brain.graph_enrichment._models import graph_enrichment_semantic_commitment_bytes
from contextunity.brain.graph_enrichment.extractor import (
    extract_document_graph,
    validate_document_graph_batch,
)

_SOURCE_ID = UUID("10000000-0000-4000-8000-000000000001")
_REVISION_ID = UUID("20000000-0000-4000-8000-000000000002")


def _member(
    ordinal: int,
    record_key: str,
    *,
    title: str | None = None,
    reference_label: str | None = None,
    reference_locator: str | None = None,
    reference_anchor: str | None = None,
) -> SnapshotMember:
    content = f"canonical content for {record_key}"
    return SnapshotMember(
        ordinal=ordinal,
        record_key=record_key,
        content=content,
        content_hash=sha256(content.encode("utf-8")).hexdigest(),
        manifest_cell_id=UUID(f"30000000-0000-4000-8000-{ordinal + 1:012d}"),
        title=title,
        reference_label=reference_label,
        reference_locator=reference_locator,
        reference_anchor=reference_anchor,
        scope_path="documents.proof",
        source_visibility="user",
    )


def _snapshot(*members: SnapshotMember) -> ImmutableSourceRevisionSnapshot:
    return ImmutableSourceRevisionSnapshot(
        tenant_id="tenant-proof",
        source_id=_SOURCE_ID,
        source_revision_id=_REVISION_ID,
        source_owner_user_id="user-proof",
        source_visibility="user",
        scope_path="documents.proof",
        manifest_digest="sha256:" + "a" * 64,
        members=members,
    )


def _node_key(record_key: str) -> str:
    return "r:" + sha256(record_key.encode("utf-8")).hexdigest()


def test_snapshot_canonical_bytes_preserve_content_nulls_references_hashes_and_order() -> None:
    first = _member(
        0,
        "record:z",
        title="A title",
        reference_label="Reference label",
        reference_locator="https://example.test/document",
        reference_anchor="section-1",
    )
    second = _member(1, "record:a")
    snapshot = _snapshot(first, second)

    payload = json.loads(snapshot.canonical_bytes())

    assert snapshot.canonical_bytes() == json.dumps(
        payload,
        ensure_ascii=False,
        separators=(",", ":"),
        sort_keys=True,
    ).encode("utf-8")
    assert b": " not in snapshot.canonical_bytes()
    assert b", " not in snapshot.canonical_bytes()
    assert list(payload) == sorted(payload)
    assert [member["record_key"] for member in payload["members"]] == ["record:z", "record:a"]
    assert payload["members"][0] == {
        "content": first.content,
        "content_hash": sha256(first.content.encode("utf-8")).hexdigest(),
        "manifest_cell_id": str(first.manifest_cell_id),
        "ordinal": 0,
        "record_key": "record:z",
        "reference_anchor": "section-1",
        "reference_label": "Reference label",
        "reference_locator": "https://example.test/document",
        "scope_path": "documents.proof",
        "source_visibility": "user",
        "title": "A title",
    }
    assert payload["members"][1]["title"] is None
    assert payload["members"][1]["reference_label"] is None
    assert payload["members"][1]["reference_locator"] is None
    assert payload["members"][1]["reference_anchor"] is None
    assert snapshot.snapshot_digest() == sha256(snapshot.canonical_bytes()).hexdigest()


def test_snapshot_rejects_zero_records_noncontiguous_order_and_orphan_anchor() -> None:
    with pytest.raises(ValueError):
        _snapshot()
    with pytest.raises(ValueError, match="contiguous and ordered"):
        _snapshot(_member(1, "record:one"))
    with pytest.raises(ValueError, match="requires a locator"):
        _member(0, "record:anchor", reference_anchor="section-1")


def test_semantic_commitment_bytes_are_compact_sorted_jcs_utf8() -> None:
    request = GraphEnrichmentRequest(
        tenant_id="tenant-proof",
        source_id=_SOURCE_ID,
        source_revision_id=_REVISION_ID,
        operation_id=UUID("40000000-0000-4000-8000-000000000004"),
        snapshot_digest="a" * 64,
    )
    assert graph_enrichment_semantic_commitment_bytes(request=request) == (
        b'{"extractor_id":"document_graph/v1","snapshot_digest":"'
        + b"a" * 64
        + b'","source_id":"10000000-0000-4000-8000-000000000001",'
        b'"source_revision_id":"20000000-0000-4000-8000-000000000002",'
        b'"tenant_id":"tenant-proof"}'
    )


@pytest.mark.parametrize(
    ("value", "expected"),
    (
        (333333333.33333329, b"333333333.3333333"),
        (1e30, b"1e+30"),
        (1e-6, b"0.000001"),
        (1e-7, b"1e-7"),
        (1e21, b"1e+21"),
        (9007199254740992, b"9007199254740992"),
        (-0.0, b"0"),
    ),
)
def test_private_canonical_serializer_matches_rfc_8785_number_vectors(
    value: float, expected: bytes
) -> None:
    assert canonical_json_bytes(value) == expected


def test_private_canonical_serializer_sorts_rfc_8785_utf16_property_names() -> None:
    value = {
        "€": "Euro Sign",
        "\r": "Carriage Return",
        "דּ": "Hebrew Letter Dalet With Dagesh",
        "1": "One",
        "😀": "Smiley Symbol",
    }

    assert canonical_json_bytes(value) == (
        '{"\\r":"Carriage Return","1":"One","€":"Euro Sign",'
        '"😀":"Smiley Symbol","דּ":"Hebrew Letter Dalet With Dagesh"}'
    ).encode("utf-8")


def test_private_canonical_serializer_rejects_non_finite_numbers() -> None:
    with pytest.raises(ValueError, match="non-finite"):
        canonical_json_bytes(float("nan"))


def test_private_canonical_serializer_rejects_nonrepresentable_integer() -> None:
    with pytest.raises(ValueError, match="exactly representable"):
        canonical_json_bytes(9007199254740993)


def test_private_canonical_serializer_uses_one_ieee_754_boundary_identity() -> None:
    integer = 10**21

    assert canonical_json_bytes(integer) == canonical_json_bytes(float(integer)) == b"1e+21"


def test_extractor_emits_deterministic_uuidv5_nodes_and_adjacent_evidenced_edges() -> None:
    snapshot = _snapshot(
        _member(0, "record:z"),
        _member(1, "record:a"),
        _member(2, "record:m"),
    )

    first = extract_document_graph(snapshot=snapshot, config=GraphEnrichmentConfig(enabled=True))
    second = extract_document_graph(snapshot=snapshot, config=GraphEnrichmentConfig(enabled=True))

    assert first == second
    assert [node.source_local_node_key for node in first.nodes] == sorted(
        _node_key(member.record_key) for member in snapshot.members
    )
    assert len(first.nodes) == 3
    assert len(first.edges) == 2
    for node in first.nodes:
        assert node.cell_id == uuid5(
            _REVISION_ID,
            f"{GRAPH_ENRICHMENT_EXTRACTOR_ID}:node:{node.source_local_node_key}",
        )
        assert node.content_hash == sha256(node.content.encode("utf-8")).hexdigest()
        assert node.visibility == "private"
    expected_edges = {
        (
            _node_key(source.record_key),
            _node_key(target.record_key),
            source.manifest_cell_id,
        )
        for source, target in zip(snapshot.members, snapshot.members[1:])
    }
    for edge in first.edges:
        source_key = edge.source_local_node_key
        target_key = edge.target_local_node_key
        evidence_id = edge.evidence_ref.id
        assert (source_key, target_key, evidence_id) in expected_edges
        expected_edges.remove((source_key, target_key, evidence_id))
        assert edge.command_id == uuid5(
            _REVISION_ID,
            f"{GRAPH_ENRICHMENT_EXTRACTOR_ID}:edge:{source_key}:{target_key}",
        )
        assert edge.source_local_node_key == source_key
        assert edge.target_local_node_key == target_key
        assert edge.relation is CellRelation.RELATED_TO
        assert edge.weight == 1.0
        assert edge.evidence_ref.kind == "brain_cell"
        assert edge.evidence_ref.id == evidence_id
        assert edge.review.review_state == "not_required"
        assert edge.review.review_ref is None
    assert expected_edges == set()


def test_extractor_has_one_node_zero_edges_and_rejects_instead_of_truncating() -> None:
    single = _snapshot(_member(0, "record:only"))
    batch = extract_document_graph(snapshot=single, config=GraphEnrichmentConfig(enabled=True))

    assert len(batch.nodes) == 1
    assert batch.edges == ()
    assert batch.batch_bytes == len(batch.canonical_bytes())
    assert batch.batch_digest() == sha256(batch.canonical_bytes()).hexdigest()
    assert b'"confidence":1.0' not in batch.canonical_bytes()
    assert b'"weight":1.0' not in batch.canonical_bytes()

    multiple = _snapshot(
        _member(0, "record:one"), _member(1, "record:two"), _member(2, "record:three")
    )
    with pytest.raises(GraphEnrichmentExtractorRejected, match="node limit"):
        extract_document_graph(
            snapshot=multiple,
            config=GraphEnrichmentConfig(enabled=True, max_nodes=2),
        )
    with pytest.raises(GraphEnrichmentExtractorRejected, match="edge limit"):
        extract_document_graph(
            snapshot=multiple,
            config=GraphEnrichmentConfig(enabled=True, max_edges=1),
        )
    with pytest.raises(GraphEnrichmentExtractorRejected, match="byte limit"):
        extract_document_graph(
            snapshot=single,
            config=GraphEnrichmentConfig(enabled=True, max_batch_bytes=1),
        )


def test_batch_validator_rejects_a_modified_canonical_output() -> None:
    snapshot = _snapshot(_member(0, "record:only"))
    config = GraphEnrichmentConfig(enabled=True)
    batch = extract_document_graph(snapshot=snapshot, config=config)
    modified = batch.model_copy(update={"snapshot_digest": "f" * 64})

    with pytest.raises(GraphEnrichmentBatchRejected):
        validate_document_graph_batch(snapshot=snapshot, batch=modified, config=config)
