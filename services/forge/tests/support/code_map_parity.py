"""Shared Code Map parity fixtures and SQLite helpers."""

from __future__ import annotations

import sqlite3
import textwrap
from collections.abc import Callable, Generator
from contextlib import contextmanager
from pathlib import Path
from typing import TypeGuard

import pytest
from contextunity.core.types import is_json_dict, is_object_list

from contextunity.forge.workspace.code_map import index_queries
from contextunity.forge.workspace.code_map.index_models import FileExtraction
from contextunity.forge.workspace.code_map.index_types import (
    JsonObject,
    JsonValue,
    normalize_json,
    parse_json_object,
)

__all__ = [
    "_connection",
    "_count_extractions",
    "_projection",
    "_query",
    "_write",
    "is_json_list",
    "is_json_object",
    "json_list",
    "json_object",
    "payload_object",
]


def _write(root: Path, relative: str, content: str) -> None:
    path = root / relative
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(textwrap.dedent(content), encoding="utf-8")


def _json_object(value: object, field: str) -> JsonObject:
    if not is_json_object(value):
        raise AssertionError(f"{field} must be a JSON object")
    return value


def _json_list(value: object, field: str) -> list[JsonValue]:
    if not is_json_list(value):
        raise AssertionError(f"{field} must be a JSON list")
    return value


def json_object(value: object, field: str) -> JsonObject:
    return _json_object(value, field)


def json_list(value: object, field: str) -> list[JsonValue]:
    return _json_list(value, field)


def is_json_object(value: object) -> TypeGuard[JsonObject]:
    if not is_json_dict(value):
        return False
    try:
        normalize_json(value)
    except TypeError:
        return False
    return True


def is_json_list(value: object) -> TypeGuard[list[JsonValue]]:
    if not is_object_list(value):
        return False
    try:
        normalize_json(value)
    except TypeError:
        return False
    return True


def payload_object(raw: object) -> JsonObject:
    if isinstance(raw, bytes):
        return parse_json_object(raw.decode("utf-8"))
    if isinstance(raw, str):
        return parse_json_object(raw)
    raise AssertionError("file extraction payload must be text")


@contextmanager
def _connection(database: str | Path) -> Generator[sqlite3.Connection, None, None]:
    connection = sqlite3.connect(database)
    try:
        with connection:
            yield connection
    finally:
        connection.close()


def _query(database: Path, term: str, *, with_rationale: bool = False) -> JsonObject:
    with _connection(database) as connection:
        return index_queries.query(connection, term, with_rationale)


def _count_extractions(
    monkeypatch: pytest.MonkeyPatch,
) -> tuple[list[str], Callable[[], None]]:
    from contextunity.forge.workspace.code_map import index_extract

    extracted: list[str] = []
    original = index_extract.extract_file

    def counted(path: Path, root: Path, source_digest: str, source_lines: int) -> FileExtraction:
        extracted.append(path.relative_to(root).as_posix())
        return original(path, root, source_digest, source_lines)

    monkeypatch.setattr(index_extract, "extract_file", counted)
    return extracted, extracted.clear


def _projection(database: Path) -> dict[str, list[sqlite3.Row]]:
    statements = {
        "files": "SELECT * FROM files ORDER BY path",
        "nodes": "SELECT * FROM nodes ORDER BY node_id",
        "edges": "SELECT * FROM edges ORDER BY id",
        "errors": "SELECT * FROM errors ORDER BY path, line, message",
        "resolution_coverage": (
            "SELECT * FROM resolution_coverage ORDER BY path, line, expression"
        ),
    }
    with _connection(database) as connection:
        return {name: list(connection.execute(sql)) for name, sql in statements.items()}


@pytest.fixture
def sample_repo(tmp_path: Path) -> tuple[Path, Path]:
    files = {
        "packages/core/protos/demo.proto": """
            service DemoService {
              rpc Ping (PingRequest) returns (PingReply);
              rpc Missing (PingRequest) returns (PingReply);
            }
        """,
        "services/demo/handler.py": """
            class DemoHandlersMixin:
                def Ping(self, request, context):
                    permission = "brain:read"
                    return permission
        """,
        "packages/sdk/client.py": """
            def do_ping(stub, request):
                return stub.Ping(request)
        """,
        "services/demo/config.py": """
            import os

            def load_config():
                return os.getenv("FEATURE_GATE", "off")
        """,
        "services/demo/tests/test_handler.py": """
            def test_ping(stub, request):
                assert stub.Ping(request)
        """,
    }
    for relative, content in files.items():
        _write(tmp_path, relative, content)
    return tmp_path, tmp_path / ".cache" / "code-map.sqlite"


@pytest.fixture
def full_repo(tmp_path: Path) -> tuple[Path, Path]:
    files = {
        "packages/core/protos/demo.proto": """
            package demo;
            service DemoService {
              rpc Ping (demo.PingRequest) returns (demo.PingReply);
            }
        """,
        "packages/core/protos/common.proto": """
            package demo;
            message PingRequest {}
            message PingReply {}
        """,
        "packages/sdk/pyproject.toml": """
            [project]
            name = "contextunity-sdk"
            version = "1.0.0"
        """,
        "packages/sdk/src/contextunity/sdk/helpers.py": """
            def normalize(value):
                return value
        """,
        "packages/sdk/src/contextunity/sdk/client.py": """
            from contextunity.sdk.helpers import normalize

            def do_ping(stub, request):
                return stub.Ping(normalize(request))
        """,
        "services/demo/src/contextunity/demo/handler.py": """
            import os

            class DemoHandlersMixin:
                def Ping(self, request, context):
                    enabled = os.environ["STRICT_GATE"]
                    permission = "brain:read"
                    return enabled, permission
        """,
        "services/demo/tests/test_handler.py": """
            from contextunity.sdk.client import do_ping

            def test_ping(stub, request):
                assert do_ping(stub, request)
        """,
        "extensions/rag/ui/api.ts": """
            export function fetchPing() { return 1 }
        """,
        "extensions/rag/ui/page.ts": """
            import { fetchPing } from './api'
            export const loadPage = () => fetchPing()
        """,
        "extensions/rag/contextunity.project.yaml": """
            memory:
              limit: 10
        """,
    }
    for relative, content in files.items():
        _write(tmp_path, relative, content)
    cache_dir = tmp_path / ".cache"
    cache_dir.mkdir(mode=0o700)
    return tmp_path, cache_dir / "code-map.sqlite"
