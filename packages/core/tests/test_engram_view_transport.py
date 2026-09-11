"""Focused typed pinned Engram View transport contracts."""

from __future__ import annotations

from uuid import UUID

import pytest
from contextunity.core.engram_view import (
    EngramViewBrainCellSource,
    EngramViewCellsResponse,
    EngramViewIndex,
    EngramViewLine,
    EngramViewPromptCacheMetadata,
    EngramViewRequest,
    decode_engram_view_request,
    encode_engram_view_request,
)
from contextunity.core.search_cells import SearchScope


def _metadata(*, source_hash: str = "a" * 64) -> EngramViewPromptCacheMetadata:
    return EngramViewPromptCacheMetadata(
        prompt_cache_key="d" * 64,
        parent_engram_id=UUID("11111111-1111-1111-1111-111111111111"),
        parent_revision=1,
        parent_source_hash=source_hash,
        parent_cache_key="e" * 64,
        parent_scope_hash="f" * 64,
        parent_cache_stability="source_bound",
    )


@pytest.mark.unit
def test_view_request_round_trips_all_required_parent_pins() -> None:
    """The view transport never loses a freshness or scope requirement."""
    request = EngramViewRequest(
        engram_id=UUID("11111111-1111-1111-1111-111111111111"),
        scope=SearchScope(mode="tenant"),
        expected_revision=1,
        expected_source_hash="a" * 64,
        expected_content_hash="b" * 64,
    )

    assert decode_engram_view_request(encode_engram_view_request(request)) == request


@pytest.mark.unit
def test_view_request_rejects_missing_freshness_pins() -> None:
    """An unpinned request cannot reach a Brain view read."""
    with pytest.raises(ValueError, match="expected_revision"):
        EngramViewRequest.model_validate(
            {
                "engram_id": "11111111-1111-1111-1111-111111111111",
                "scope": {"mode": "tenant"},
            }
        )


@pytest.mark.unit
def test_view_cells_response_rejects_more_than_its_transport_bound() -> None:
    """The bounded request cannot receive an unbounded response page."""
    with pytest.raises(ValueError, match="at most 128"):
        EngramViewCellsResponse(
            cells=tuple(
                EngramViewBrainCellSource(
                    cell_id=UUID(int=index + 1),
                    cell_kind="fact",
                    content="Canonical source content",
                    content_hash="sha256:" + "a" * 64,
                    source_type="manual",
                    confidence=0.5,
                    visibility="tenant",
                    metadata={},
                )
                for index in range(129)
            )
        )


@pytest.mark.unit
def test_view_cells_response_carries_a_canonical_braincell_source() -> None:
    """A View cell response is a typed current source record, not its projection row."""
    source = EngramViewBrainCellSource.model_validate(
        {
            "kind": "brain_cell",
            "cell_id": "11111111-1111-1111-1111-111111111111",
            "cell_kind": "fact",
            "content": "Canonical source content",
            "content_hash": "sha256:" + "a" * 64,
            "source_type": "manual",
            "source_ref": None,
            "scope_path": None,
            "confidence": 0.5,
            "visibility": "tenant",
            "metadata": {},
        }
    )

    response = EngramViewCellsResponse(cells=(source,))

    assert response.cells[0].content == "Canonical source content"


@pytest.mark.unit
def test_view_content_digest_changes_when_a_served_field_changes() -> None:
    """A persisted projection has one deterministic integrity receipt."""
    view = EngramViewIndex(
        engram_id=UUID("11111111-1111-1111-1111-111111111111"),
        revision=1,
        source_hash="a" * 64,
        parent_content_hash="b" * 64,
        content_hash="c" * 64,
        prompt_cache_metadata=_metadata(),
        lines=(EngramViewLine(line_id="summary", text="View"),),
        sections=(),
        references=(),
        token_estimate=1,
        token_reduction_percent=0,
        codec_decision="json_disabled",
        status="generated",
        pin_state="pin_set",
    )

    assert view.canonical_digest() != view.model_copy(update={"token_estimate": 2}).canonical_digest()


@pytest.mark.unit
def test_view_rejects_prompt_cache_metadata_for_a_different_parent_source() -> None:
    """A derived prompt-cache receipt cannot outlive its exact parent source hash."""
    metadata = _metadata(source_hash="f" * 64)

    with pytest.raises(ValueError, match="prompt cache parent source hash"):
        EngramViewIndex(
            engram_id=UUID("11111111-1111-1111-1111-111111111111"),
            revision=1,
            source_hash="a" * 64,
            parent_content_hash="b" * 64,
            content_hash="c" * 64,
            prompt_cache_metadata=metadata,
            lines=(EngramViewLine(line_id="summary", text="View"),),
            sections=(),
            references=(),
            token_estimate=1,
            token_reduction_percent=0,
            codec_decision="json_disabled",
            status="generated",
            pin_state="pin_set",
        )
