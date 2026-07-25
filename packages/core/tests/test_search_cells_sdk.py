"""EOF-aware canonical SearchCells SDK decoder tests."""

from collections.abc import AsyncIterator

import pytest
from contextunity.core.sdk.contextunit import ContextUnit
from contextunity.core.search_cells import SearchCellsRequest
from pydantic import ValidationError


def _cell_payload(cell_id: str = "cell-1") -> dict[str, object]:
    return {
        "kind": "cell",
        "cell": {
            "id": cell_id,
            "tenant_id": "tenant-1",
            "cell_kind": "documentation",
            "content": "bounded content",
            "score": 0.8,
            "source_type": "docs",
            "scope_path": "system.blueprints",
            "metadata": {},
        },
    }


def _summary_payload(decision: str = "applied") -> dict[str, object]:
    summary: dict[str, object] = {"decision": decision}
    if decision == "applied":
        summary["effective_scope"] = {
            "mode": "descendants",
            "path": "system.blueprints",
            "max_depth": 3,
        }
    return {"kind": "summary", "summary": summary}


async def _stream(*payloads: dict[str, object]) -> AsyncIterator[ContextUnit]:
    for payload in payloads:
        yield ContextUnit(payload=payload)


@pytest.mark.asyncio
async def test_decoder_returns_cells_only_after_one_terminal_summary() -> None:
    from contextunity.core.sdk.clients.brain.search_cells import decode_search_cells

    result = await decode_search_cells(
        _stream(_cell_payload(), _summary_payload()),
        limit=1,
    )

    assert result.summary.decision == "applied"
    assert tuple(cell.id for cell in result.require_applied()) == ("cell-1",)


@pytest.mark.asyncio
@pytest.mark.parametrize(
    ("payloads", "codes"),
    (
        ((_cell_payload(),), ("missing_summary",)),
        ((_summary_payload(), _summary_payload()), ("duplicate_summary",)),
        ((_summary_payload(), _cell_payload()), ("cell_after_summary",)),
        (({"kind": "unknown"}, _summary_payload()), ("unknown_or_invalid_item",)),
        ((_cell_payload(), _summary_payload("gate_off")), ("cells_with_gate_off",)),
        (
            (_cell_payload("cell-1"), _cell_payload("cell-2"), _summary_payload()),
            ("server_over_limit",),
        ),
    ),
)
async def test_decode_state_matrix(
    payloads: tuple[dict[str, object], ...],
    codes: tuple[str, ...],
) -> None:
    from contextunity.core.sdk.clients.brain.search_cells import decode_search_cells
    from contextunity.core.search_cells import SearchCellsProtocolError

    with pytest.raises(SearchCellsProtocolError) as exc_info:
        await decode_search_cells(_stream(*payloads), limit=1)

    assert exc_info.value.codes == codes


@pytest.mark.asyncio
async def test_gate_off_is_typed_and_requires_explicit_handling() -> None:
    from contextunity.core.sdk.clients.brain.search_cells import decode_search_cells
    from contextunity.core.search_cells import SearchCellsGateOffError

    result = await decode_search_cells(_stream(_summary_payload("gate_off")), limit=10)

    assert result.cells == ()
    with pytest.raises(SearchCellsGateOffError, match="search_cells_gate_off"):
        result.require_applied()


def test_search_request_cell_kind_contract() -> None:
    base = {
        "tenant_id": "tenant-a",
        "query_text": "contract",
        "scope": {"mode": "tenant"},
    }
    assert SearchCellsRequest.model_validate(base).cell_kinds == ()
    assert SearchCellsRequest.model_validate({**base, "cell_kinds": ["fact", "summary"]}).cell_kinds == (
        "fact",
        "summary",
    )
    with pytest.raises(ValidationError, match="cell_kinds"):
        SearchCellsRequest.model_validate({**base, "cell_kinds": ["fact", "fact"]})
    with pytest.raises(ValidationError, match="cell_kinds"):
        SearchCellsRequest.model_validate({**base, "cell_kinds": ["unknown"]})


@pytest.mark.asyncio
async def test_decoder_consumes_stream_to_eof_after_protocol_error() -> None:
    from contextunity.core.sdk.clients.brain.search_cells import decode_search_cells
    from contextunity.core.search_cells import SearchCellsProtocolError

    consumed: list[str] = []

    async def stream() -> AsyncIterator[ContextUnit]:
        for cell_id in ("cell-1", "cell-2"):
            consumed.append(cell_id)
            yield ContextUnit(payload=_cell_payload(cell_id))
        consumed.append("summary")
        yield ContextUnit(payload=_summary_payload())

    with pytest.raises(SearchCellsProtocolError):
        await decode_search_cells(stream(), limit=1)

    assert consumed == ["cell-1", "cell-2", "summary"]
