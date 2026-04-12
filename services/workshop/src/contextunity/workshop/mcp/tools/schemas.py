"""Shared schemas for contextunity.workshop tools."""

from typing import Any, NotRequired, TypedDict


class DocItem(TypedDict):
    """A document item."""

    path: str
    content: NotRequired[str]
    title: NotRequired[str]
    metadata: NotRequired[dict[str, Any]]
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
