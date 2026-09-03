"""Fresh local-stdio contract tests for canonical documentation readers."""

from __future__ import annotations

import os
import sys
from collections.abc import AsyncGenerator, Mapping
from contextlib import asynccontextmanager
from pathlib import Path

import pytest
from contextunity.core.narrowing import as_int, as_str, await_object, object_attr
from contextunity.core.types import is_object_list
from fastmcp.client import Client, PythonStdioTransport
from fastmcp.exceptions import ToolError
from support.canonical_git import CanonicalGit

pytest_plugins = ("support.workspace_mcp_fixtures",)


class _ToolClient:
    """Public FastMCP client operation used by the docs transport seam."""

    def __init__(self, client: Client[PythonStdioTransport]) -> None:
        self._client = client

    async def call_tool(self, name: str, arguments: Mapping[str, object]) -> object:
        return await await_object(self._client.call_tool(name, dict(arguments)))


def _environment(
    workspace: Path,
    scenario: str,
    *,
    close_observation: Path | None = None,
) -> dict[str, str]:
    """Return one isolated subprocess environment for a Brain-only fake."""
    environment = dict(os.environ)
    environment.update(
        {
            "MONOREPO_ROOT": str(workspace),
            "FORGE_WORKSPACE_ROOT": str(workspace.parent),
            "FORGE_WORKSPACE_CACHE_ROOT": str(workspace.parent / ".cache"),
            "CU_FORGE_MCP_RUNTIME_DIR": str(workspace.parent / "runtime"),
            "CU_FORGE_MCP_CAPACITY_GLOBAL": "1",
            "CU_FORGE_MCP_CAPACITY_HEAVY": "1",
            "CU_FORGE_MCP_CAPACITY_LONG_POLL": "1",
            "CU_TEST_DOCS_SCENARIO": scenario,
            "HOME": str(workspace.parent / "home"),
            "PYTHONDONTWRITEBYTECODE": "1",
            "PYTHONUNBUFFERED": "1",
            "XDG_CACHE_HOME": str(workspace.parent / "cache"),
        }
    )
    if close_observation is not None:
        environment["CU_TEST_DOCS_CLOSE_OBSERVATION"] = str(close_observation)
    return environment


@asynccontextmanager
async def _docs_client(
    workspace: Path,
    scenario: str,
    *,
    close_observation: Path | None = None,
) -> AsyncGenerator[_ToolClient, None]:
    """Run the real local MCP server with only its external Brain dependency faked."""
    CanonicalGit.at(workspace).seed_isolated_cli()
    helper = Path(__file__).parents[1] / "support" / "docs_stdio_server.py"
    async with Client(
        PythonStdioTransport(
            helper,
            python_cmd=sys.executable,
            env=_environment(workspace, scenario, close_observation=close_observation),
            cwd=str(Path(__file__).parents[4]),
        ),
        timeout=10,
    ) as client:
        yield _ToolClient(client)


def _successful_data(result: object) -> object:
    """Return a successful FastMCP data payload without an untyped client escape."""
    assert object_attr(result, "is_error") is False
    return object_attr(result, "data")


def _first_item(data: object) -> object:
    """Return exactly one asserted search item from a public result payload."""
    items = object_attr(data, "items")
    assert is_object_list(items)
    assert len(items) == 1
    return items[0]


@pytest.mark.asyncio
async def test_search_docs_stdio_projects_current_workspace_filter_and_citation(
    workspace: Path,
) -> None:
    """The registered tool forwards the exact `_doc` workspace scope and citation fields."""
    async with _docs_client(workspace, "semantic") as client:
        result = await client.call_tool("search_docs", {"query": "canonical", "limit": 10})

    data = _successful_data(result)
    item = _first_item(data)
    assert as_int(object_attr(data, "result_count")) == 1
    assert as_str(object_attr(data, "ranking_mode")) == "semantic"
    assert object_attr(data, "degraded_reason") is None
    assert as_str(object_attr(item, "source_path")) == "docs/current.md"
    assert as_str(object_attr(item, "record_key")) == "markdown:1"
    assert as_str(object_attr(item, "revision_id")) == "revision-1"
    assert as_str(object_attr(item, "label")) == "Section"


@pytest.mark.asyncio
@pytest.mark.parametrize(
    "tool_name,arguments",
    [("search_docs", {"query": "canonical"}), ("get_doc", {"source_path": "docs/current.md"})],
)
async def test_docs_stdio_timeout_closes_brain_and_projects_sanitized_json(
    workspace: Path,
    tool_name: str,
    arguments: dict[str, str],
) -> None:
    """Both registered reads close the timed-out Brain client and expose no dependency detail."""
    close_observation = workspace.parent / f"{tool_name}-closed"
    async with _docs_client(workspace, "timeout", close_observation=close_observation) as client:
        with pytest.raises(ToolError) as raised:
            await client.call_tool(tool_name, arguments)

    assert str(raised.value) == (
        '{"error_code":"FORGE_BRAIN_DEPENDENCY_TIMEOUT",'
        '"message":"Forge could not complete the Brain request within its dependency budget",'
        '"remedy":"Repeat the search.","retryable":true}'
    )
    assert close_observation.read_text(encoding="utf-8") == "closed"
    assert "dependency-private-detail" not in str(raised.value)


@pytest.mark.asyncio
async def test_search_docs_stdio_uses_lexical_fallback_with_exact_limit(workspace: Path) -> None:
    """Embedding unavailability selects canonical lexical QueryCells without over-returning."""
    async with _docs_client(workspace, "lexical") as client:
        result = await client.call_tool("search_docs", {"query": "needle", "limit": 10})

    data = _successful_data(result)
    items = object_attr(data, "items")
    assert is_object_list(items)
    assert as_str(object_attr(data, "ranking_mode")) == "lexical"
    assert as_str(object_attr(data, "degraded_reason")) == "embedding_runtime_unavailable"
    assert len(items) == 10
    assert object_attr(data, "truncated") is True


@pytest.mark.asyncio
async def test_search_docs_stdio_projects_late_provider_degradation(workspace: Path) -> None:
    """A semantic response can report its late provider degradation over real stdio IPC."""
    async with _docs_client(workspace, "late-degradation") as client:
        result = await client.call_tool("search_docs", {"query": "canonical", "limit": 10})

    data = _successful_data(result)
    assert as_int(object_attr(data, "result_count")) == 1
    assert as_str(object_attr(data, "ranking_mode")) == "lexical"
    assert as_str(object_attr(data, "degraded_reason")) == "embedding_provider_unavailable"


@pytest.mark.asyncio
async def test_get_doc_stdio_preserves_revision_order_and_pagination(workspace: Path) -> None:
    """The public tool retains exact source filter, canonical ordinals, and continuation."""
    async with _docs_client(workspace, "pagination") as client:
        result = await client.call_tool("get_doc", {"source_path": "docs/current.md", "limit": 2})

    data = _successful_data(result)
    records = object_attr(data, "records")
    assert is_object_list(records)
    assert as_str(object_attr(data, "source_path")) == "docs/current.md"
    assert as_str(object_attr(data, "revision_id")) == "revision-1"
    assert as_int(object_attr(data, "record_count")) == 2
    assert as_int(object_attr(data, "next_offset")) == 2
    assert object_attr(data, "truncated") is True
    assert [as_str(object_attr(record, "record_key")) for record in records] == [
        "markdown:1",
        "markdown:2",
    ]
    assert [as_int(object_attr(record, "ordinal")) for record in records] == [0, 1]


@pytest.mark.asyncio
async def test_get_doc_stdio_rejects_mixed_revisions(workspace: Path) -> None:
    """The production MCP error boundary rejects a non-canonical mixed revision page."""
    async with _docs_client(workspace, "mixed-revision") as client:
        with pytest.raises(ToolError, match="Error calling tool 'get_doc'"):
            await client.call_tool("get_doc", {"source_path": "docs/current.md", "limit": 2})


@pytest.mark.asyncio
async def test_get_doc_stdio_bounds_utf8_page_at_first_omitted_record(workspace: Path) -> None:
    """UTF-8 response sizing truncates only at a complete canonical record boundary."""
    async with _docs_client(workspace, "utf8-bound") as client:
        result = await client.call_tool("get_doc", {"source_path": "docs/current.md", "limit": 3})

    data = _successful_data(result)
    content = object_attr(result, "content")
    assert is_object_list(content)
    assert len(content) == 1
    assert as_int(object_attr(data, "record_count")) == 1
    assert object_attr(data, "truncated") is True
    assert as_int(object_attr(data, "next_offset")) == 1
    assert len(as_str(object_attr(content[0], "text")).encode()) <= 96 * 1024


@pytest.mark.asyncio
async def test_get_doc_stdio_rejects_oversized_unicode_record_without_cursor_advance(
    workspace: Path,
) -> None:
    """One record beyond the UTF-8 response budget fails rather than consuming its ordinal."""
    async with _docs_client(workspace, "oversized-unicode") as client:
        with pytest.raises(ToolError, match="Error calling tool 'get_doc'"):
            await client.call_tool("get_doc", {"source_path": "docs/current.md", "limit": 1})


@pytest.mark.asyncio
async def test_docs_stdio_round_trips_canonical_sqlite_metadata(workspace: Path) -> None:
    """Production normalization and SQLite lifecycle metadata survive both registered readers."""
    source = workspace / "docs" / "guide.md"
    source.parent.mkdir()
    source.write_bytes(b"# Guide\r\nCanonical metadata.\r\n\r\n## Use\r\nRound trip.\r\n")
    async with _docs_client(workspace, "sqlite") as client:
        search_result = await client.call_tool("search_docs", {"query": "Canonical"})
        document_result = await client.call_tool("get_doc", {"source_path": "docs/guide.md"})

    search = _successful_data(search_result)
    document = _successful_data(document_result)
    item = _first_item(search)
    records = object_attr(document, "records")
    assert is_object_list(records)
    assert as_str(object_attr(item, "source_path")) == "docs/guide.md"
    assert as_str(object_attr(search, "ranking_mode")) == "lexical"
    assert as_str(object_attr(search, "degraded_reason")) == "embedding_disabled"
    assert as_str(object_attr(item, "record_key")) == "markdown:1"
    assert as_str(object_attr(item, "label")) == "Introduction"
    assert as_str(object_attr(document, "source_path")) == "docs/guide.md"
    assert as_str(object_attr(document, "revision_id")) == as_str(object_attr(item, "revision_id"))
    assert all("\r" not in as_str(object_attr(record, "content")) for record in records)
    assert "Canonical metadata." in as_str(object_attr(records[0], "content"))
    assert [
        (
            as_int(object_attr(record, "ordinal")),
            as_str(object_attr(record, "record_key")),
            as_str(object_attr(record, "label")),
        )
        for record in records
    ] == [(0, "markdown:1", "Introduction"), (1, "markdown:2", "Use")]
