"""Canonical revisioned CellEdge persistence for PostgreSQL."""

from __future__ import annotations

from typing import TYPE_CHECKING

from contextunity.core.cell_edges import (
    CellEdgeBatchItem,
    CellEdgeBatchResult,
    CellEdgeFault,
    CellEdgeFaultCode,
)
from contextunity.core.search_cells import SearchScope
from contextunity.core.types import JsonDict

if TYPE_CHECKING:
    pass

from .helpers import PgConnection, execute, fetch_all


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


def scope_allows(scope: SearchScope, scope_path: object) -> bool:
    if scope.mode == "tenant":
        return True
    if not isinstance(scope_path, str) or scope.path is None:
        return False
    if scope.mode == "exact":
        return scope_path == scope.path
    if scope_path == scope.path:
        return True
    prefix = f"{scope.path}."
    return (
        scope_path.startswith(prefix)
        and scope.max_depth is not None
        and len(scope_path.split(".")) - len(scope.path.split(".")) <= scope.max_depth
    )


def visible(row: JsonDict, user_id: str | None) -> bool:
    visibility = row.get("visibility")
    if visibility in {"tenant", "public"}:
        return True
    return visibility == "private" and user_id is not None and row.get("user_id") == user_id


async def lock_source_cell_lifecycle(
    conn: PgConnection,
    *,
    tenant_id: str,
    source_id: object,
    source_revision_id: object,
) -> bool:
    """Lock a source aggregate without invoking generic Cell mutation policy."""
    if source_id is None and source_revision_id is None:
        return True
    if not isinstance(source_id, str) or not source_id:
        return False
    if not isinstance(source_revision_id, str) or not source_revision_id:
        return False
    await execute(
        conn,
        "SELECT pg_advisory_xact_lock(hashtextextended(%(lock_key)s, 0))",
        {"lock_key": f"source-lifecycle:{tenant_id}:{source_id}"},
    )
    rows = await fetch_all(
        conn,
        """
        SELECT 1
        FROM cell_sources
        WHERE tenant_id = %(tenant_id)s AND source_id = %(source_id)s
          AND current_revision_id = %(source_revision_id)s AND state = 'active'
        """,
        {
            "tenant_id": tenant_id,
            "source_id": source_id,
            "source_revision_id": source_revision_id,
        },
    )
    return bool(rows)


async def acquire_mutation_locks(conn: PgConnection, lock_keys: set[str]) -> None:
    """Serialize absent-row identity and command claims in a global key order."""
    for lock_key in sorted(lock_keys):
        await execute(
            conn,
            "SELECT pg_advisory_xact_lock(hashtextextended(%(lock_key)s, 0))",
            {"lock_key": lock_key},
        )


async def acquire_engram_operation_lock(
    conn: PgConnection, *, tenant_id: str, operation_id: str
) -> None:
    """Serialize replay claims before any Engram identity or aggregate lock."""
    await execute(
        conn,
        "SELECT pg_advisory_xact_lock(hashtextextended(%(lock_key)s, 0))",
        {"lock_key": f"engram-operation:{tenant_id}:{operation_id}"},
    )


async def acquire_engram_identity_lock(
    conn: PgConnection,
    *,
    tenant_id: str,
    user_id: str | None,
    project_id: str,
    source_hash: str,
    owner_kind: str | None = None,
    owner_id: str | None = None,
) -> None:
    """Serialize archival and creation writes for one exact canonical owner/source."""
    if owner_kind is None:
        if user_id is None or owner_id is not None:
            raise ValueError("user Engram identity lock requires its exact user row key")
        identity = f"{tenant_id}:{user_id}:{project_id}"
    else:
        if owner_kind not in {"project", "tenant"} or not owner_id or user_id is not None:
            raise ValueError("service Engram identity lock requires an exact typed owner")
        identity = f"{tenant_id}:{owner_kind}:{owner_id}"
    await execute(
        conn,
        "SELECT pg_advisory_xact_lock(hashtextextended(%(lock_key)s, 0))",
        {"lock_key": f"engram-archive-identity:{identity}:{source_hash}"},
    )


def scope_sql(alias: str, scope: SearchScope, parameter: str) -> tuple[str, dict[str, object]]:
    """Return a parameterized scope predicate equivalent to ``_scope_allows``."""
    if scope.mode == "tenant":
        return "TRUE", {}
    if scope.path is None:
        return "FALSE", {}
    if scope.mode == "exact":
        return f"{alias}.scope_path::text = %({parameter}_path)s", {f"{parameter}_path": scope.path}
    params: dict[str, object] = {f"{parameter}_path": scope.path}
    if scope.max_depth is None:
        return f"{alias}.scope_path::text = %({parameter}_path)s", params
    escaped_path = scope.path.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_")
    params[f"{parameter}_prefix"] = f"{escaped_path}.%"
    params[f"{parameter}_max_depth"] = len(scope.path.split(".")) + scope.max_depth
    return (
        f"({alias}.scope_path::text = %({parameter}_path)s OR "
        f"({alias}.scope_path::text LIKE %({parameter}_prefix)s ESCAPE '\\' AND "
        f"array_length(string_to_array({alias}.scope_path::text, '.'), 1) "
        f"<= %({parameter}_max_depth)s))",
        params,
    )


def visibility_sql(alias: str) -> str:
    return (
        f"({alias}.visibility IN ('tenant', 'public') OR "
        f"({alias}.visibility = 'private' AND {alias}.user_id = %(user_id)s))"
    )
