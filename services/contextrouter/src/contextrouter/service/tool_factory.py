"""Factory for creating BaseTool instances from registration config.

Converts project-provided tool config into real LangChain BaseTool instances
that execute inside Router's process.

Supported tool types:
- ``sql``: creates SQL executor with psycopg connection to project DB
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


def _create_sql_tools(
    name: str,
    description: str,
    config: dict[str, Any],
) -> list[BaseTool]:
    """Create SQL tools from config.

    Config keys:
        database_url (required): PostgreSQL connection string
        schema_description: DB schema for LLM prompt
        read_only: bool (default True) — SELECT only
        max_rows: int (default 500)
        statement_timeout_ms: int (default 5000)
        forbidden_keywords: list[str]

    The database_url is captured in a closure and never exposed.
    """
    database_url = config.get("database_url")
    if not database_url:
        raise ValueError("SQL tool config requires 'database_url'")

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
