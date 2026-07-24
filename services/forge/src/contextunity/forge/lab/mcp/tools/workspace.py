"""Thin stdio MCP adapters for Forge workspace intelligence services."""

from __future__ import annotations

from fastmcp import FastMCP

from contextunity.forge.workspace import service as workspace_service


def register(mcp: FastMCP) -> None:
    """Register checkout tools only on the dedicated stdio FastMCP instance."""
    read_only = {
        "readOnlyHint": True,
        "destructiveHint": False,
        "idempotentHint": True,
        "openWorldHint": False,
    }
    cache_write = {
        "readOnlyHint": False,
        "destructiveHint": False,
        "idempotentHint": True,
        "openWorldHint": False,
    }
    query_write = {
        "readOnlyHint": False,
        "destructiveHint": False,
        "idempotentHint": False,
        "openWorldHint": False,
    }
    checkpoint_write = {
        "readOnlyHint": False,
        "destructiveHint": True,
        "idempotentHint": False,
        "openWorldHint": False,
    }
    mcp.tool(
        name="code_map_build",
        title="Queue Local Code Map Refresh",
        description=(
            "Durably enqueue a derived Code Map refresh for the trusted checkout and return "
            "bounded job metadata immediately. force=true creates a unique rebuild request; "
            "the MCP request never opens source files or publishes the cache."
        ),
        tags={"local", "code-map", "action"},
        annotations={**query_write, "title": "Queue Local Code Map Refresh"},
    )(workspace_service.code_map_build)
    mcp.tool(
        name="code_map_query",
        title="Query Local Code Map",
        description=(
            "Navigate coherently bounded source relationships with query, explain, diff-impact, "
            "neighbors, impact, ranked path, slice, unwired, or doctor. Code Map is derived "
            "navigation evidence, not "
            "architecture authority."
        ),
        tags={"local", "code-map", "query"},
        annotations={**query_write, "title": "Query Local Code Map"},
    )(workspace_service.code_map_query)
    mcp.tool(
        name="ast_grep_search",
        title="Search Checkout AST",
        description=(
            "Structurally search Python, JavaScript, or TypeScript in allowlisted checkout "
            "paths. Use valid ast-grep code patterns ($X matches one node, $$$ARGS a sequence); "
            "paths are repository-relative and results are bounded and read-only."
        ),
        tags={"local", "ast", "query"},
        annotations={**read_only, "title": "Search Checkout AST"},
    )(workspace_service.ast_grep_search)
    mcp.tool(
        name="get_workspace_job_status",
        title="Get Workspace Job Status",
        description="Read one bounded Forge workspace-maintenance job by exact UUID.",
        tags={"local", "jobs", "query"},
        annotations={**read_only, "title": "Get Workspace Job Status"},
    )(workspace_service.get_workspace_job_status)
    mcp.tool(
        name="subscribe_workspace_job",
        title="Subscribe to Workspace Job",
        description=(
            "Create or renew a bounded local pull subscription for one exact job; "
            "no callback or network egress is accepted."
        ),
        tags={"local", "jobs", "action"},
        annotations={**cache_write, "title": "Subscribe to Workspace Job"},
    )(workspace_service.subscribe_workspace_job)
    mcp.tool(
        name="read_workspace_job_events",
        title="Read Workspace Job Events",
        description="Read redacted ordered events with an optional bounded local long-poll.",
        tags={"local", "jobs", "query"},
        annotations={**read_only, "title": "Read Workspace Job Events"},
    )(workspace_service.read_workspace_job_events)
    mcp.tool(
        name="acknowledge_workspace_job_events",
        title="Acknowledge Workspace Job Events",
        description="Advance one scoped subscription cursor without changing the job.",
        tags={"local", "jobs", "action"},
        annotations={**cache_write, "title": "Acknowledge Workspace Job Events"},
    )(workspace_service.acknowledge_workspace_job_events)
    mcp.tool(
        name="session_checkpoint",
        title="Checkpoint Workspace Evidence",
        description=(
            "Create one bounded handoff receipt for the current Git changed set. It scopes "
            "work to the expected-path allowlist, reports other changed paths as unowned, "
            "refreshes Code Map, and enqueues docs without running the documentation worker."
        ),
        tags={"local", "checkpoint", "action"},
        annotations={**checkpoint_write, "title": "Checkpoint Workspace Evidence"},
    )(workspace_service.session_checkpoint)


__all__ = ["register"]
