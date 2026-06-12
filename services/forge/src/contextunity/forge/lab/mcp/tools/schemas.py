"""Shared schemas for contextunity.forge.lab tools."""

from __future__ import annotations

from typing import NotRequired, TypedDict

from contextunity.core.types import JsonDict


class DocItem(TypedDict):
    """A doc item."""

    path: str
    content: NotRequired[str]
    title: NotRequired[str]
    metadata: NotRequired[JsonDict]
    err: NotRequired[str]


class DocStats(TypedDict):
    """Statistics about loaded documentation."""

    total_docs: int
    by_folder: dict[str, int]
    err: NotRequired[str]


class ServiceItem(TypedDict):
    """Information about a ContextUnity service."""

    name: str
    desc: str
    version: NotRequired[str]
    err: NotRequired[str]


class CommandResult(TypedDict):
    """Result of a cmd exec."""

    stdout: str
    exit_code: int
    stderr: NotRequired[str]


class RuffToolResult(CommandResult):
    """Ruff linter MCP tool result."""

    service: str
    error_count: int


class TestToolResult(CommandResult):
    """Pytest MCP tool result."""

    service: str
    summary_line: NotRequired[str]


class ServiceListing(TypedDict):
    """Service dir listing entry."""

    service: str
    path: NotRequired[str]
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
    """Result of an ingestion op."""

    chunks: NotRequired[int]
    err: NotRequired[str]


class StalenessItem(TypedDict):
    """A stale file record."""

    last_ingested: str
    reason: str


class CleanupResult(TypedDict):
    """Result of a cleanup op."""

    cleaned: int
    freed_bytes: NotRequired[int]
    paths: NotRequired[list[str]]
    err: NotRequired[str]
