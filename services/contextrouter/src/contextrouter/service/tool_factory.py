"""Factory for creating BaseTool instances from registration config.

Converts project-provided tool config into real LangChain BaseTool instances
that execute inside Router's process.

Supported tool types:
- ``sql``: creates SQL executor with psycopg connection to project DB

Security:
- DB credentials are resolved from Shield (GetSecret) — NEVER from payload directly
- ``database_key`` in config is REQUIRED; direct ``database_url`` is rejected
"""

from __future__ import annotations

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


def _resolve_database_url(config: dict[str, Any]) -> str:
    """Resolve database URL — from Shield secret or direct config.

    Priority:
    1. database_key → resolve from Shield via GetSecret
    2. database_url → direct (insecure fallback, logs warning)
    """
    database_key = config.get("database_key")

    if database_key:
        # Secure path: resolve from Shield
        shield_url = config.get("shield_url", "localhost:50060")
        tenant_id = config.get("tenant_id", "")

        logger.info(
            "Resolving DB secret from Shield: path=%s tenant=%s",
            database_key, tenant_id,
        )

        import grpc
        from contextcore import ContextUnit, context_unit_pb2
        from contextcore import shield_pb2_grpc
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
                raise ValueError(
                    f"Shield GetSecret failed for '{database_key}': "
                    f"{result.get('message', result['error'])}"
                )

            url = result.get("value", "")
            if not url:
                raise ValueError(f"Shield returned empty value for '{database_key}'")

            logger.info("DB secret resolved from Shield: path=%s", database_key)
            return url

        except grpc.RpcError as e:
            raise ValueError(
                f"Shield unavailable at {shield_url}: {e.code()}: {e.details()}"
            ) from e
        finally:
            channel.close()

    raise ValueError(
        "SQL tool config requires 'database_key' to resolve credentials from Shield. "
        "Direct 'database_url' in payload is not allowed."
    )


def _create_sql_tools(
    name: str,
    description: str,
    config: dict[str, Any],
) -> list[BaseTool]:
    """Create SQL tools from config.

    Config keys:
        database_key: Shield secret path (preferred, secure)
        database_url: Direct PostgreSQL connection string (fallback, insecure)
        shield_url: Shield gRPC endpoint (default: localhost:50060)
        tenant_id: Tenant ID for Shield ACL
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

    # Create db_executor closure — DB URL lives only here
    def db_executor(sql: str) -> dict[str, Any]:
        """Execute SQL via psycopg. Connection per call (safe for concurrent use)."""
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

    logger.info(
        "Created SQL tools for '%s' (max_rows=%d, timeout=%dms)",
        name,
        max_rows,
        statement_timeout_ms,
    )
    return tools


__all__ = ["create_tool_from_config"]
