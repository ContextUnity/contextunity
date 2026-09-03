"""Thin stdio MCP adapters for Forge workspace intelligence services."""

from __future__ import annotations

from collections.abc import Callable
from functools import wraps
from typing import Annotated, Literal, cast

from fastmcp import FastMCP
from pydantic import Field

from contextunity.forge.workspace import service as workspace_service
from contextunity.forge.workspace.code_map_query import (
    QueryRequest,
    run_workspace_request,
    run_workspace_request_with_preflight,
)
from contextunity.forge.workspace.code_map_request import (
    TerminalStalePreflight,
    VerifiedGenerationPreflight,
)
from contextunity.forge.workspace.contracts import WorktreeResponse


def _worktree(
    action: Annotated[
        Literal["list", "init", "purge", "diff"],
        Field(description="Closed worktree action: list, init, purge, or diff."),
    ],
    path: Annotated[
        str | None,
        Field(min_length=1, max_length=2048, description="Canonical path; valid only for init."),
    ] = None,
    workspace_id: Annotated[
        str | None,
        Field(
            pattern=r"^[0-9a-f]{24}$",
            description="Workspace identity; valid for purge or diff.",
        ),
    ] = None,
    other_workspace_id: Annotated[
        str | None,
        Field(
            pattern=r"^[0-9a-f]{24}$",
            description="Distinct workspace identity; valid only for diff.",
        ),
    ] = None,
    limit: Annotated[
        int | None,
        Field(ge=1, le=100, strict=True, description="Diff identities per change group."),
    ] = None,
) -> WorktreeResponse:
    """Apply the closed public MCP schema before the service resolves workspace state."""
    return workspace_service.worktree(
        action=action,
        path=path,
        workspace_id=workspace_id,
        other_workspace_id=other_workspace_id,
        limit=limit,
    )


def _workspace_tool(operation: Callable[..., object]) -> Callable[..., object]:
    """Preserve a synchronous public schema while retaining admission through cleanup."""

    @wraps(operation)
    async def invoke(*args: object, **kwargs: object) -> object:
        if operation.__name__ in {
            "code_map_query",
            "code_map_explain",
            "code_map_inspect",
            "code_map_impact",
            "code_map_overview",
            "code_map_analyze",
        }:
            if kwargs.get("refresh") == "never" or kwargs.get("operation") == "doctor":
                return await run_workspace_request(operation, *args, **kwargs)
            from contextunity.forge.workspace import (
                code_map_currentness,
                code_map_verification,
                service,
            )
            from contextunity.forge.workspace.exceptions import (
                LocalEvidenceQueryTimeoutError,
                LocalEvidenceUnavailableError,
            )

            async def verify_generation(
                request: QueryRequest,
            ) -> VerifiedGenerationPreflight | TerminalStalePreflight:
                workspace = service.current_workspace()
                try:
                    generation = await code_map_verification.verify(
                        workspace,
                        check=request.deadline.require_remaining,
                        request=request,
                    )
                except LocalEvidenceQueryTimeoutError:
                    raise
                except (OSError, LocalEvidenceUnavailableError) as error:
                    unavailable = (
                        error
                        if isinstance(error, LocalEvidenceUnavailableError)
                        else LocalEvidenceUnavailableError("Unable to capture Code Map freshness")
                    )
                    requested_operation = kwargs.get("operation")
                    result_operation = (
                        requested_operation
                        if isinstance(requested_operation, str)
                        else operation.__name__.removeprefix("code_map_")
                    )
                    return TerminalStalePreflight(
                        code_map_currentness.freshness_unavailable_result(
                            workspace,
                            operation=result_operation,
                            database=code_map_currentness.index_database(workspace),
                            error=unavailable,
                            deadline=request.deadline,
                        )
                    )
                return VerifiedGenerationPreflight(generation)

            return await run_workspace_request_with_preflight(
                verify_generation,
                operation,
                *args,
                **kwargs,
            )
        return await run_workspace_request(operation, *args, **kwargs)

    return cast(Callable[..., object], invoke)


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
    worktree_write = {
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
    )(_workspace_tool(workspace_service.code_map_build))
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
    )(_workspace_tool(workspace_service.code_map_query))
    mcp.tool(
        name="code_map_explain",
        title="Explain Local Code Owner",
        description=(
            "Explain one exact Code Map owner, boundary, and bounded dependency context without "
            "the operation-specific parameters of the generic query tool."
        ),
        tags={"local", "code-map", "query"},
        annotations={**query_write, "title": "Explain Local Code Owner"},
    )(_workspace_tool(workspace_service.code_map_explain))
    mcp.tool(
        name="code_map_inspect",
        title="Inspect Local Code Symbol",
        description=(
            "Inspect one exact current Code Map symbol with digest-verified bounded source, "
            "direct callers, callees, related nodes, and direct test evidence."
        ),
        tags={"local", "code-map", "query"},
        annotations={**query_write, "title": "Inspect Local Code Symbol"},
    )(_workspace_tool(workspace_service.code_map_inspect))
    mcp.tool(
        name="code_map_overview",
        title="Analyze Local Code Architecture",
        description=(
            "Summarize current component topology, exact/high-confidence boundaries, graph "
            "hotspots, and module dependency cycles under one bounded scope."
        ),
        tags={"local", "code-map", "query"},
        annotations={**query_write, "title": "Analyze Local Code Architecture"},
    )(_workspace_tool(workspace_service.code_map_overview))
    mcp.tool(
        name="code_map_analyze",
        title="Query Local Code Graph",
        description=(
            "Run one sandboxed read-only SELECT/WITH query against allowlisted current Code Map "
            "tables with strict execution and response budgets."
        ),
        tags={"local", "code-map", "query"},
        annotations={**query_write, "title": "Query Local Code Graph"},
    )(_workspace_tool(workspace_service.code_map_analyze))
    mcp.tool(
        name="code_map_impact",
        title="Analyze Local Code Impact",
        description=(
            "Analyze bounded reverse impact for one Code Map selector with explicit depth, view, "
            "risk profile, and refresh policy."
        ),
        tags={"local", "code-map", "query"},
        annotations={**query_write, "title": "Analyze Local Code Impact"},
    )(_workspace_tool(workspace_service.code_map_impact))
    mcp.tool(
        name="code_map_prove_removal",
        title="Prove Static Removal",
        description=(
            "Evaluate bounded graph, residual-source, Git, and replacement evidence for "
            "declared repository-relative corpus paths. Each forbidden row is "
            "`{kind, value, replacement}`; the server derives `module:`, `symbol:`, "
            "`import:`, `entrypoint:`, or `config:` internally. "
            "module_path is a suffix-free dotted module, never a repository path. "
            'Example: `{"kind": "module_path", "value": "legacy.module", '
            '"replacement": "replacement.module"}`. This tool never executes commands.'
        ),
        tags={"local", "code-map", "query"},
        annotations={**read_only, "title": "Prove Static Removal"},
    )(_workspace_tool(workspace_service.code_map_prove_removal))
    mcp.tool(
        name="ast_grep_search",
        title="Search Checkout AST",
        description=(
            "Structurally search Python, JavaScript, or TypeScript in allowlisted checkout "
            "paths. Use a raw ast-grep pattern ($X matches one node, $$$ARGS a sequence) or the "
            "closed call/function/class construct shorthand; current matches include their exact "
            "enclosing Code Map symbol when available."
        ),
        tags={"local", "ast", "query"},
        annotations={**read_only, "title": "Search Checkout AST"},
    )(_workspace_tool(workspace_service.ast_grep_search))
    mcp.tool(
        name="get_workspace_job_status",
        title="Get Workspace Job Status",
        description="Read one bounded Forge workspace-maintenance job by exact UUID.",
        tags={"local", "jobs", "query"},
        annotations={**read_only, "title": "Get Workspace Job Status"},
    )(_workspace_tool(workspace_service.get_workspace_job_status))
    mcp.tool(
        name="subscribe_workspace_job",
        title="Subscribe to Workspace Job",
        description=(
            "Create or renew a bounded local pull subscription for one exact job; "
            "no callback or network egress is accepted."
        ),
        tags={"local", "jobs", "action"},
        annotations={**cache_write, "title": "Subscribe to Workspace Job"},
    )(_workspace_tool(workspace_service.subscribe_workspace_job))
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
    )(_workspace_tool(workspace_service.acknowledge_workspace_job_events))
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
    )(_workspace_tool(workspace_service.session_checkpoint))
    mcp.tool(
        name="worktree",
        title="Manage Local Worktree Evidence",
        description=(
            "List or initialize same-common-dir worktree manifests, compare two persisted "
            "Code Map snapshots, or purge one admitted orphan worktree cache. "
            "This stdio-only tool never mutates Git or refreshes a Code Map."
        ),
        tags={"local", "worktree", "query"},
        annotations={**worktree_write, "title": "Manage Local Worktree Evidence"},
    )(_workspace_tool(_worktree))


__all__ = ["register"]
