"""Canonical SearchCells request encoder and EOF-aware stream decoder."""

from __future__ import annotations

from collections.abc import AsyncIterator

from contextunity.core.sdk.contextunit import ContextUnit
from contextunity.core.search_cells import (
    SearchCell,
    SearchCellsItem,
    SearchCellsProtocolError,
    SearchCellsRequest,
    SearchCellsResult,
    SearchCellsSummary,
    SearchScope,
)
from contextunity.core.types import ContextUnitPayload, JsonDict
from pydantic import TypeAdapter, ValidationError


def _scope_payload(scope: SearchScope) -> JsonDict:
    payload: JsonDict = {"mode": scope.mode}
    if scope.path is not None:
        payload["path"] = scope.path
    if scope.max_depth is not None:
        payload["max_depth"] = scope.max_depth
    return payload


def encode_search_cells_request(request: SearchCellsRequest) -> ContextUnitPayload:
    """Encode the sole canonical request without compatibility fields."""
    metadata_filter: JsonDict = {}
    if request.metadata_filter.service is not None:
        metadata_filter["service"] = request.metadata_filter.service
    if request.metadata_filter.source_key_prefix is not None:
        metadata_filter["source_key_prefix"] = request.metadata_filter.source_key_prefix
    return {
        "tenant_id": request.tenant_id,
        "query_text": request.query_text,
        "scope": _scope_payload(request.scope),
        "cell_kinds": list(request.cell_kinds),
        "source_types": list(request.source_types),
        "metadata_filter": metadata_filter,
        "limit": request.limit,
        "retrieval_strategy": request.retrieval_strategy,
    }


async def decode_search_cells(stream: AsyncIterator[ContextUnit], *, limit: int) -> SearchCellsResult:
    """Consume to EOF and reject every malformed stream state as one error set."""
    cells: list[SearchCell] = []
    summary: SearchCellsSummary | None = None
    errors: list[str] = []
    adapter: TypeAdapter[SearchCellsItem] = TypeAdapter(SearchCellsItem)

    def record(code: str) -> None:
        if code not in errors:
            errors.append(code)

    async for unit in stream:
        try:
            item = adapter.validate_python(unit.payload)
        except ValidationError:
            record("unknown_or_invalid_item")
            continue
        if summary is not None:
            record("duplicate_summary" if item.kind == "summary" else "cell_after_summary")
            continue
        if item.kind == "cell":
            if len(cells) >= limit:
                record("server_over_limit")
                continue
            cells.append(item.cell)
        else:
            summary = item.summary

    if summary is None:
        record("missing_summary")
    elif summary.decision == "gate_off" and cells:
        record("cells_with_gate_off")
    if errors:
        raise SearchCellsProtocolError(tuple(errors))
    if summary is None:
        raise SearchCellsProtocolError(("missing_summary",))
    return SearchCellsResult(cells=tuple(cells), summary=summary)


__all__ = ["decode_search_cells", "encode_search_cells_request"]
