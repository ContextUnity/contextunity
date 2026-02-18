"""Factory for creating BaseTool instances from registration config.

Converts project-provided tool config into real LangChain BaseTool instances
that execute inside Router's process.

Supported tool types:
- ``sql``: creates SQL executor with smart delegation:
  1. Stream executor (bidi callback to project) — if project connected
  2. Direct psycopg connection (via Shield DSN) — fallback

The db_executor closure checks StreamExecutorManager on every call,
so projects can connect/disconnect dynamically without tool re-creation.
"""

from __future__ import annotations

import asyncio
import logging
from typing import Any

from langchain_core.tools import BaseTool

logger = logging.getLogger(__name__)


def create_tool_from_config(
    name: str,
    tool_type: str,
    description: str,
    config: dict[str, Any],
) -> list[BaseTool]:
    """Create BaseTool instance(s) from registration config.

    Args:
        name: Tool name
        tool_type: Tool type (sql, search, custom)
        description: Human-readable description
        config: Type-specific config dict

    Returns:
        List of BaseTool instances

    Raises:
        ValueError: Unknown tool type or missing config
    """
    if tool_type == "sql":
        return _create_sql_tools(name, description, config)
    else:
        raise ValueError(f"Unknown tool type: {tool_type}. Supported: sql")


def _resolve_database_url(config: dict[str, Any]) -> str | None:
    """Resolve database URL — from Shield secret or direct config.

    Priority:
    1. database_key → resolve from Shield via GetSecret
    2. None → no direct DB access (stream executor expected)

    Returns:
        Database URL string, or None if not available.
    """
    database_key = config.get("database_key")

    if not database_key:
        # No database_key — project likely uses bidi stream callback
        logger.info(
            "No database_key in tool config — direct DB access unavailable, "
            "stream executor expected"
        )
        return None

    # Secure path: resolve from Shield
    shield_url = config.get("shield_url", "localhost:50060")
    tenant_id = config.get("tenant_id", "")

    logger.info(
        "Resolving DB secret from Shield: path=%s tenant=%s",
        database_key,
        tenant_id,
    )

    import grpc
    from contextcore import ContextUnit, context_unit_pb2, shield_pb2_grpc
    from contextcore.grpc_utils import create_channel_sync
    from contextcore.sdk.models import SecurityScopes

    channel = create_channel_sync(shield_url)
    stub = shield_pb2_grpc.ShieldServiceStub(channel)

    unit = ContextUnit(
        payload={
            "path": database_key,
            "tenant_id": tenant_id,
        },
        provenance=["contextrouter:tool_factory:get_secret"],
        security=SecurityScopes(read=["secrets:read"]),
    )
    pb = unit.to_protobuf(context_unit_pb2)

    try:
        response = stub.GetSecret(pb)
        from google.protobuf.json_format import MessageToDict

        result = MessageToDict(response.payload)

        if result.get("error"):
            logger.warning(
                "Shield GetSecret failed for '%s': %s — falling back to stream executor",
                database_key,
                result.get("message", result["error"]),
            )
            return None

        url = result.get("value", "")
        if not url:
            logger.warning(
                "Shield returned empty value for '%s' — falling back to stream executor",
                database_key,
            )
            return None

        logger.info("DB secret resolved from Shield: path=%s", database_key)
        return url

    except grpc.RpcError as e:
        logger.warning(
            "Shield unavailable at %s: %s — falling back to stream executor",
            shield_url,
            e.code(),
        )
        return None
    finally:
        channel.close()


def _create_sql_tools(
    name: str,
    description: str,
    config: dict[str, Any],
) -> list[BaseTool]:
    """Create SQL tools with smart db_executor delegation.

    The db_executor checks on every call:
    1. Stream executor available? → execute remotely via bidi stream
    2. Direct database_url available? → execute locally via psycopg
    3. Neither? → return error

    This means projects can connect/disconnect their stream dynamically
    and the tool transparently switches between execution modes.

    Config keys:
        database_key: Shield secret path (optional — for fallback)
        shield_url: Shield gRPC endpoint (default: localhost:50060)
        tenant_id: Tenant ID for Shield ACL / stream routing
        project_id: Project ID for stream routing (falls back to tenant_id)
        schema_description: DB schema for LLM prompt
        read_only: bool (default True) — SELECT only
        max_rows: int (default 500)
        statement_timeout_ms: int (default 5000)
        forbidden_keywords: list[str]
    """
    database_url = _resolve_database_url(config)

    schema_description = config.get("schema_description", "")
    max_rows = config.get("max_rows", 500)
    statement_timeout_ms = config.get("statement_timeout_ms", 5000)
    forbidden_keywords = config.get("forbidden_keywords", [])
    project_id = config.get("project_id", config.get("tenant_id", ""))

    # Capture the main event loop at tool-creation time.
    # db_executor is a sync function that LangChain runs in a thread-pool thread
    # (via ainvoke → run_in_executor).  From that thread we need to schedule
    # the async manager.execute() on the MAIN loop where the stream's Futures
    # and Queues live.  asyncio.run() would create a NEW loop → cross-loop
    # deadlock (30s guaranteed timeout)!
    _main_loop: asyncio.AbstractEventLoop | None = None
    try:
        _main_loop = asyncio.get_running_loop()
    except RuntimeError:
        pass  # Will be set lazily on first call if not available now

    # Smart db_executor closure — delegates to stream or direct psycopg
    def db_executor(sql: str) -> dict[str, Any]:
        """Execute SQL — stream first, psycopg fallback.

        On every call, checks if project has active bidi stream.
        If yes → execute remotely (DSN stays in project's process).
        If no → fallback to direct psycopg (DSN from Shield).
        """
        nonlocal _main_loop
        from contextrouter.service.stream_executors import get_stream_executor_manager

        manager = get_stream_executor_manager()

        # 1. Stream executor available? Execute remotely via bidi stream
        if manager.is_available(project_id, name):
            import asyncio

            # If we don't have the main loop yet, try to get it
            if _main_loop is None:
                try:
                    _main_loop = asyncio.get_running_loop()
                except RuntimeError:
                    pass

            if _main_loop is not None and _main_loop.is_running():
                # Schedule coroutine on the MAIN event loop (where stream
                # Futures and asyncio.Queues live) and block this thread
                # until the result arrives.
                future = asyncio.run_coroutine_threadsafe(
                    manager.execute(project_id, name, {"sql": sql}),
                    _main_loop,
                )
                return future.result(timeout=35)
            else:
                # Fallback: no main loop (unlikely in production)
                return asyncio.run(manager.execute(project_id, name, {"sql": sql}))

        # 2. Fallback: direct psycopg (DSN from Shield)
        if database_url:
            import psycopg

            with psycopg.connect(database_url, autocommit=True) as conn:
                conn.execute(f"SET statement_timeout = {statement_timeout_ms}")
                with conn.cursor() as cur:
                    cur.execute(sql)
                    columns = [desc.name for desc in cur.description or []]
                    rows = cur.fetchall()
                    return {
                        "columns": columns,
                        "rows": [dict(zip(columns, row)) for row in rows],
                        "row_count": len(rows),
                    }

        # 3. Neither available
        return {
            "error": (
                f"No SQL executor available for project '{project_id}': "
                f"stream not connected and no database_url configured. "
                f"Project should open ToolExecutorStream or provide database_key."
            )
        }

    from contextrouter.modules.tools.sql import SQLToolConfig, create_sql_tools

    sql_config = SQLToolConfig(
        schema_description=schema_description,
        db_executor=db_executor,
        dialect="postgresql",
        max_rows=max_rows,
        statement_timeout_ms=statement_timeout_ms,
        forbidden_keywords=forbidden_keywords,
    )

    tools = create_sql_tools(sql_config)

    # Override tool names/descriptions if provided
    for tool in tools:
        if "execute" in tool.name:
            tool.name = name
            if description:
                tool.description = description
        elif "validate" in tool.name:
            tool.name = f"{name}_validate"

    mode = "stream+direct" if database_url else "stream-only"
    logger.info(
        "Created SQL tools for '%s' (mode=%s, project=%s, max_rows=%d, timeout=%dms)",
        name,
        mode,
        project_id,
        max_rows,
        statement_timeout_ms,
    )
    return tools


__all__ = ["create_tool_from_config"]
