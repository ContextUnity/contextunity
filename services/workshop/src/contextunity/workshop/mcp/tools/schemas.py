"""Shared schemas for contextunity.workshop tools."""

from typing import NotRequired, TypedDict

from contextunity.core.types import JsonDict


class DocItem(TypedDict):
    """A document item."""

    path: str
    content: NotRequired[str]
    title: NotRequired[str]
    metadata: NotRequired[JsonDict]
    error: NotRequired[str]


class DocStats(TypedDict):
    """Statistics about loaded documentation."""

    total_docs: int
    by_folder: dict[str, int]
    error: NotRequired[str]


class ServiceItem(TypedDict):
    """Information about a ContextUnity service."""

    name: str
    description: str
    version: NotRequired[str]
    path: str
    error: NotRequired[str]


class CommandResult(TypedDict):
    """Result of a command execution."""

    stdout: str
    stderr: str
    exit_code: int
    error: NotRequired[str]


class RuffToolResult(CommandResult):
    """Ruff linter MCP tool result."""

    service: str
    error_count: int


class TestToolResult(CommandResult):
    """Pytest MCP tool result."""

    service: str
    summary_line: NotRequired[str]


class ServiceListing(TypedDict):
    """Service directory listing entry."""

    service: str
    path: str
    has_fulldoc: bool
    has_tests: bool
    has_mcp: bool
    has_pyproject: bool


class ServiceStructureResult(TypedDict):
    """Directory tree for a service."""

    service: str
    tree: str
    key_files: dict[str, str]


class ServiceFulldocResult(TypedDict):
    """Fulldoc read result."""

    service: str
    source_path: NotRequired[str]
    content: NotRequired[str]
    line_count: NotRequired[int]
    error: NotRequired[str]


class IngestionResult(TypedDict):
    """Result of an ingestion operation."""

    path: str
    status: str
    chunks: NotRequired[int]
    error: NotRequired[str]


class StalenessItem(TypedDict):
    """A stale file record."""

    path: str
    last_ingested: str
    reason: str


class CleanupResult(TypedDict):
    """Result of a cleanup operation."""

    cleaned: int
    freed_bytes: NotRequired[int]
    paths: NotRequired[list[str]]
    error: NotRequired[str]
