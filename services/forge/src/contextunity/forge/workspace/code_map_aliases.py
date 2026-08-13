"""Concise operation-specific aliases over the generic local Code Map query."""

from __future__ import annotations

from collections.abc import Callable
from typing import Annotated, Literal

from pydantic import Field

from .constants import MAX_INSPECT_SOURCE_CONTEXT_LINES
from .contracts import CodeMapQueryResponse

_query_owner: Callable[..., CodeMapQueryResponse] | None = None


def configure(*, query: Callable[..., CodeMapQueryResponse]) -> None:
    """Inject the facade-owned generic query dispatcher."""
    global _query_owner
    _query_owner = query


def _query(**kwargs: object) -> CodeMapQueryResponse:
    if _query_owner is None:
        raise RuntimeError("Code Map aliases require their facade dispatcher")

    return _query_owner(**kwargs)


def code_map_explain(
    selector: Annotated[
        str,
        Field(max_length=512, description="Node selector such as rpc:Service.Method or file:path."),
    ],
    depth: Annotated[int, Field(ge=1, le=8, description="Traversal depth from 1 to 8.")] = 3,
    limit: Annotated[int, Field(ge=1, le=100, description="Maximum coherent graph items.")] = 80,
    profile: Annotated[
        Literal["runtime", "contract", "security", "config", "tests", "release"],
        Field(description="Deterministic ownership and boundary lens."),
    ] = "runtime",
    refresh: Annotated[
        Literal["auto", "force", "never"], Field(description="Code Map refresh policy.")
    ] = "auto",
) -> CodeMapQueryResponse:
    """Explain one exact owner and its bounded source relationships."""
    return _query(
        operation="explain",
        selector=selector,
        depth=depth,
        limit=limit,
        profile=profile,
        refresh=refresh,
    )


def code_map_inspect(
    selector: Annotated[
        str,
        Field(
            max_length=512,
            description="Exact function, class, method, or other Code Map selector.",
        ),
    ],
    context_lines: Annotated[
        int,
        Field(
            ge=1,
            le=MAX_INSPECT_SOURCE_CONTEXT_LINES,
            description="Source context lines before and after the symbol.",
        ),
    ] = 2,
    limit: Annotated[
        int, Field(ge=1, le=100, description="Maximum direct relationships and related nodes.")
    ] = 40,
    refresh: Annotated[
        Literal["auto", "force", "never"], Field(description="Code Map refresh policy.")
    ] = "auto",
) -> CodeMapQueryResponse:
    """Inspect one exact current symbol with bounded source and direct graph evidence."""
    return _query(
        operation="inspect",
        selector=selector,
        depth=context_lines,
        limit=limit,
        refresh=refresh,
    )


def code_map_overview(
    component: Annotated[
        str | None, Field(max_length=256, description="Optional repository component prefix.")
    ] = None,
    path_prefix: Annotated[
        str | None, Field(max_length=512, description="Optional repository source path prefix.")
    ] = None,
    source_class: Annotated[
        Literal["any", "production", "test"], Field(description="Production/test scope.")
    ] = "production",
    profile: Annotated[
        Literal["runtime", "contract", "security", "config", "tests", "release"],
        Field(description="Boundary and hotspot edge lens."),
    ] = "release",
    limit: Annotated[
        int, Field(ge=1, le=100, description="Maximum items per evidence group.")
    ] = 40,
    refresh: Annotated[
        Literal["auto", "force", "never"], Field(description="Code Map refresh policy.")
    ] = "auto",
) -> CodeMapQueryResponse:
    """Return bounded component topology, boundaries, hotspots, and dependency cycles."""
    return _query(
        operation="overview",
        component=component,
        path_prefix=path_prefix,
        source_class=source_class,
        profile=profile,
        limit=limit,
        refresh=refresh,
    )


def code_map_analyze(
    analysis_sql: Annotated[
        str,
        Field(
            min_length=1,
            max_length=4096,
            description="Read-only SELECT/WITH over documented Code Map tables.",
        ),
    ],
    limit: Annotated[int, Field(ge=1, le=100, description="Maximum returned rows.")] = 50,
    refresh: Annotated[
        Literal["auto", "force", "never"], Field(description="Code Map refresh policy.")
    ] = "auto",
) -> CodeMapQueryResponse:
    """Run one sandboxed bounded expert query over the current disposable graph."""
    return _query(
        operation="analyze",
        analysis_sql=analysis_sql,
        limit=limit,
        refresh=refresh,
    )


def code_map_impact(
    selector: Annotated[
        str, Field(max_length=512, description="Node selector such as function:name or file:path.")
    ],
    depth: Annotated[int, Field(ge=1, le=8, description="Traversal depth from 1 to 8.")] = 3,
    limit: Annotated[int, Field(ge=1, le=100, description="Maximum coherent graph items.")] = 80,
    view: Annotated[
        Literal["full", "paths-only", "summary"], Field(description="Impact response detail.")
    ] = "summary",
    profile: Annotated[
        Literal["runtime", "contract", "security", "config", "tests", "release"],
        Field(description="Deterministic impact lens."),
    ] = "runtime",
    refresh: Annotated[
        Literal["auto", "force", "never"], Field(description="Code Map refresh policy.")
    ] = "auto",
) -> CodeMapQueryResponse:
    """Return bounded reverse impact without operation-specific irrelevant fields."""
    return _query(
        operation="impact",
        selector=selector,
        depth=depth,
        limit=limit,
        view=view,
        profile=profile,
        refresh=refresh,
    )


__all__ = [
    "code_map_analyze",
    "code_map_explain",
    "code_map_impact",
    "code_map_inspect",
    "code_map_overview",
    "configure",
]
