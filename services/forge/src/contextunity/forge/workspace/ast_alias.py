"""Public structural-search alias preserving compatibility hooks in the service facade."""
# pyright: reportPrivateUsage=false

from __future__ import annotations

from collections.abc import Callable
from typing import Annotated, Literal

from pydantic import Field

from .contracts import AstGrepResult
from .identity import LocalWorkspace

_workspace_provider: Callable[[], LocalWorkspace] | None = None
_runner: Callable[..., tuple[bytes, bytes]] | None = None


def configure(
    *,
    workspace_provider: Callable[[], LocalWorkspace],
    runner: Callable[..., tuple[bytes, bytes]],
) -> None:
    """Inject compatibility seams without importing the service facade."""
    global _workspace_provider, _runner
    _workspace_provider = workspace_provider
    _runner = runner


def ast_grep_search(
    pattern: Annotated[
        str | None,
        Field(max_length=4096, description="Raw ast-grep pattern; omit with construct/name."),
    ] = None,
    language: Annotated[
        Literal["javascript", "python", "typescript"],
        Field(description="Parser language for the structural pattern."),
    ] = "python",
    paths: Annotated[
        list[str] | None,
        Field(description="Up to 16 repository-relative files/directories; defaults to roots."),
    ] = None,
    limit: Annotated[int, Field(ge=1, le=100, description="Maximum returned matches.")] = 50,
    timeout_seconds: Annotated[
        int, Field(ge=1, le=30, description="Subprocess timeout seconds.")
    ] = 10,
    construct: Annotated[
        Literal["call", "class", "function"] | None,
        Field(description="Optional closed shorthand compiled to an ast-grep pattern."),
    ] = None,
    name: Annotated[
        str | None, Field(max_length=256, description="Dotted identifier required with construct.")
    ] = None,
) -> AstGrepResult:
    from . import ast_search
    from .ast_search import ast_grep_search as search

    if _workspace_provider is not None and _runner is not None:
        ast_search._workspace = _workspace_provider
        ast_search._run_ast_grep = _runner
    else:
        from . import service

        ast_search._workspace = service._workspace
        ast_search._run_ast_grep = service._run_ast_grep

    return search(pattern, language, paths, limit, timeout_seconds, construct, name)


__all__ = ["ast_grep_search", "configure"]
