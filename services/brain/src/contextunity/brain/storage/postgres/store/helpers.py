"""Shared helpers for PostgreSQL storage."""

from __future__ import annotations

from collections.abc import Mapping
from datetime import date, datetime
from decimal import Decimal
from uuid import UUID

from contextunity.core.types import (
    JsonDict,
    JsonValue,
    WireValue,
    is_json_dict,
    is_object_dict,
    is_object_list,
)
from psycopg import AsyncConnection, errors
from psycopg.rows import dict_row
from psycopg.types.json import Json

from contextunity.brain.core.exceptions import BrainStorageError
from contextunity.brain.storage.tenant_context import require_concrete_tenant_id

type PgConnection = AsyncConnection[object]


def vec(v: list[float]) -> str:
    """Format vector for pgvector: [0.1,0.2,0.3]"""
    return "[" + ",".join(f"{float(x):.8f}" for x in v) + "]"


async def execute(conn: PgConnection, query: str, params: Mapping[str, object]) -> object:
    """Execute query with params."""
    return await conn.execute(query.encode(), params)


async def fetch_all(conn: PgConnection, query: str, params: Mapping[str, object]) -> list[JsonDict]:
    """Execute query and fetch all rows as dicts."""
    normalized = await fetch_all_normalized(conn, query, params)
    return [row for row in normalized if is_json_dict(row)]


async def fetch_all_normalized(
    conn: PgConnection, query: str, params: Mapping[str, object]
) -> list[dict[str, object]]:
    """Fetch rows after scalar normalization without dropping invalid values."""
    cur = conn.cursor(row_factory=dict_row)
    result = await cur.execute(query.encode(), params)
    rows = await result.fetchall()
    return [_json_safe_row(row) for row in rows if is_object_dict(row)]


async def fetch_all_raw(
    conn: PgConnection,
    query: str,
    params: Mapping[str, object],
) -> list[dict[str, object]]:
    """Fetch rows without coercing PostgreSQL BYTEA into JSON-safe text."""
    cur = conn.cursor(row_factory=dict_row)
    result = await cur.execute(query.encode(), params)
    rows = await result.fetchall()
    return [dict(row) for row in rows if is_object_dict(row)]


async def fetch_cell_edge_command(
    conn: PgConnection, *, tenant_id: str, command_id: str
) -> dict[str, object] | None:
    """Read one CellEdge command ledger row without JSON-normalizing BYTEA."""
    cur = conn.cursor(row_factory=dict_row)
    result = await cur.execute(
        "SELECT semantic_digest, format_version, canonical_payload_bytes, "
        "decision, result_payload FROM cell_edge_commands "
        "WHERE tenant_id = %(tenant_id)s AND command_id = %(command_id)s".encode(),
        {"tenant_id": tenant_id, "command_id": command_id},
    )
    row = await result.fetchone()
    if not is_object_dict(row):
        return None
    command = dict(row)
    raw_payload = command.get("canonical_payload_bytes")
    if isinstance(raw_payload, memoryview):
        command["canonical_payload_bytes"] = raw_payload.tobytes()
    return command


def _json_safe_value(value: WireValue) -> JsonValue:
    if isinstance(value, Decimal):
        return int(value) if value == value.to_integral_value() else float(value)
    if isinstance(value, datetime | date):
        return value.isoformat()
    if isinstance(value, UUID):
        return str(value)
    if is_object_list(value):
        return [_json_safe_value(item) for item in value]
    if is_object_dict(value):
        return {key: _json_safe_value(item) for key, item in value.items()}
    if value is None or isinstance(value, str | int | float | bool):
        return value
    return str(value)


def _json_safe_row(row: dict[str, object]) -> dict[str, object]:
    return {key: _json_safe_value(value) for key, value in row.items()}


async def set_tenant_context(
    conn: PgConnection,
    tenant_id: str | None,
    user_id: str | None = None,
    *,
    search_path: str | None = None,
) -> None:
    """Set the RLS execution role and tenant context for the current transaction.

    Must be called INSIDE a transaction (autocommit=False) so that
    ``SET LOCAL`` scopes the setting to the current transaction only.
    After COMMIT/ROLLBACK the setting reverts automatically.

    ``SET LOCAL ROLE brain_app`` drops superuser/owner privileges for the
    transaction so PostgreSQL actually enforces the RLS policies — without
    it a superuser DSN (common in docker-compose) silently bypasses RLS.

    Args:
        conn: psycopg async connection (must be in a transaction)
        tenant_id: The concrete tenant/project ID to scope queries to.
        user_id: Optional user identifier for intra-tenant isolation.
            If None, sets to '*' (bypasses user-level RLS).
        search_path: Optional store-owned schema search path set for this
            transaction alongside tenant and user settings.

    Raises:
        BrainValidationError: If tenant_id is not a concrete tenant identity.
        BrainStorageError: If the RLS execution role is not provisioned.
    """
    concrete_tenant_id = require_concrete_tenant_id(tenant_id)
    await _set_rls_context(
        conn,
        tenant_id=concrete_tenant_id,
        user_id=user_id if user_id is not None else "*",
        search_path=search_path,
    )


async def set_admin_context(
    conn: PgConnection,
    *,
    search_path: str | None = None,
) -> None:
    """Set the privileged cross-tenant RLS context for authorized admin operations."""
    await _set_rls_context(conn, tenant_id="*", user_id="*", search_path=search_path)


async def _set_rls_context(
    conn: PgConnection,
    *,
    tenant_id: str,
    user_id: str,
    search_path: str | None,
) -> None:
    """Apply a validated tenant or explicitly privileged admin context."""
    # Transaction-scoped role switch: enforce RLS even for superuser/owner
    # DSNs. A missing role means RLS cannot be enforced and must fail closed.
    try:
        _ = await conn.execute("SET LOCAL ROLE brain_app")
    except (errors.InvalidParameterValue, errors.UndefinedObject) as exc:
        raise BrainStorageError() from exc
    # SET LOCAL is transaction-scoped — reverts after COMMIT/ROLLBACK.
    # We use format() here because SET doesn't support $1 parameters,
    # but tenant_id is validated (not empty, no SQL injection risk because
    # it comes from validated payload, not raw user input).
    # Set tenant, user, and the store-owned search path together so secure
    # per-operation setup costs one protocol round-trip. All remain transaction-local.
    settings = [tenant_id, user_id]
    if search_path is None:
        _ = await conn.execute(
            """
            SELECT
                set_config('app.current_tenant', %s, true),
                set_config('app.current_user', %s, true)
            """,
            settings,
        )
    else:
        _ = await conn.execute(
            """
            SELECT
                set_config('app.current_tenant', %s, true),
                set_config('app.current_user', %s, true),
                set_config('search_path', %s, true)
            """,
            [*settings, search_path],
        )


__all__ = [
    "PgConnection",
    "vec",
    "execute",
    "fetch_all",
    "fetch_all_normalized",
    "Json",
    "set_admin_context",
    "set_tenant_context",
]
