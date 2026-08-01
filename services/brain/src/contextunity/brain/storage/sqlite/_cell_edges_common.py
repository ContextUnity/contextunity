"""Revisioned canonical CellEdge storage for the SQLite backend."""

from __future__ import annotations

import sqlite3
from datetime import UTC, datetime

from contextunity.core.cell_edges import (
    CellEdgeBatchItem,
    CellEdgeBatchResult,
    CellEdgeFault,
    CellEdgeFaultCode,
    CellGraphEdge,
    CellGraphNode,
)
from contextunity.core.search_cells import SearchScope
from pydantic import TypeAdapter

from contextunity.brain.core.exceptions import (
    BrainCellDataContractError,
)

from .codecs import json_dumps

_CELL_GRAPH_EDGE_BATCH = TypeAdapter(tuple[CellGraphEdge, ...])
_CELL_GRAPH_NODE_BATCH = TypeAdapter(tuple[CellGraphNode, ...])


def utc_now() -> datetime:
    return datetime.now(UTC)


def scope_allows(scope: SearchScope, scope_path: str | None) -> bool:
    if scope.mode == "tenant":
        return True
    if scope_path is None or scope.path is None:
        return False
    if scope.mode == "exact":
        return scope_path == scope.path
    if scope_path == scope.path:
        return True
    prefix = f"{scope.path}."
    if not scope_path.startswith(prefix) or scope.max_depth is None:
        return False
    return len(scope_path.split(".")) - len(scope.path.split(".")) <= scope.max_depth


def reject(count: int, code: CellEdgeFaultCode, offender: int | None = None) -> CellEdgeBatchResult:
    return CellEdgeBatchResult(
        decision="rejected",
        items=tuple(
            CellEdgeBatchItem(
                input_index=index,
                status="rejected",
                fault=CellEdgeFault(
                    code=code
                    if offender is None or index == offender
                    else CellEdgeFaultCode.BATCH_ABORTED
                ),
            )
            for index in range(count)
        ),
    )


def reject_faults(count: int, faults: dict[int, CellEdgeFaultCode]) -> CellEdgeBatchResult:
    return CellEdgeBatchResult(
        decision="rejected",
        items=tuple(
            CellEdgeBatchItem(
                input_index=index,
                status="rejected",
                fault=CellEdgeFault(code=faults.get(index, CellEdgeFaultCode.BATCH_ABORTED)),
            )
            for index in range(count)
        ),
    )


def encode_json(value: object) -> str:
    encoded = json_dumps(value)
    if encoded is None:
        raise BrainCellDataContractError("CellEdge JSON encoding produced no value")
    return encoded


def stored_time(value: object) -> datetime:
    if not isinstance(value, str):
        raise BrainCellDataContractError("CellEdge timestamp is invalid")
    try:
        parsed = datetime.fromisoformat(value)
    except ValueError as exc:
        raise BrainCellDataContractError("CellEdge timestamp is invalid") from exc
    return parsed if parsed.tzinfo is not None else parsed.replace(tzinfo=UTC)


def cell_visible(row: sqlite3.Row, user_id: str | None) -> bool:
    visibility = row["visibility"]
    if visibility != "private":
        return visibility in {"tenant", "public"}
    return user_id is not None and row["user_id"] == user_id
