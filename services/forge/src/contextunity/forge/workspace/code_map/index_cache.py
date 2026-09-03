from __future__ import annotations

import hashlib
import json
import math
import os
import sqlite3
import stat
import sys
from collections.abc import Mapping
from contextlib import closing
from pathlib import Path, PurePosixPath
from typing import cast

from .index_model import Edge, Node
from .index_models import FileExtraction, PythonLinkerInput
from .index_types import JsonObject, JsonValue

PAYLOAD_FORMAT = "json-v1"
PAYLOAD_VERSION = "1"
CACHE_SCHEMA_VERSION = "2"
TOOL_VERSION = (
    f"{sys.implementation.name}-"
    f"{sys.version_info.major}.{sys.version_info.minor}.{sys.version_info.micro}"
)
MAX_PAYLOAD_BYTES = 8 * 1024 * 1024
MAX_TOTAL_CACHE_BYTES = 256 * 1024 * 1024
MAX_CACHE_ROWS = 10_000
MAX_DATABASE_BYTES = MAX_TOTAL_CACHE_BYTES + 64 * 1024 * 1024
_CACHE_FIXED_OVERHEAD_BYTES = 64 * 1024
_CACHE_ROW_OVERHEAD_BYTES = 512
MAX_NODES = 50_000
MAX_EDGES = 100_000
MAX_ERRORS = 10_000
MAX_SEARCH_ENTRIES = 50_000
MAX_STRING_BYTES = 8 * 1024 * 1024
MAX_DETAIL_DEPTH = 8
_ROW_SHAPE = (
    ("path", "TEXT", 0, 1),
    ("source_digest", "TEXT", 1, 0),
    ("language", "TEXT", 1, 0),
    ("extraction_version", "TEXT", 1, 0),
    ("schema_version", "TEXT", 1, 0),
    ("tool_version", "TEXT", 1, 0),
    ("payload_format", "TEXT", 1, 0),
    ("payload_version", "TEXT", 1, 0),
    ("payload", "BLOB", 1, 0),
    ("payload_digest", "TEXT", 1, 0),
    ("payload_bytes", "INTEGER", 1, 0),
    ("canonical_digest", "TEXT", 1, 0),
    ("canonical_bytes", "INTEGER", 1, 0),
)
_LOCAL_EDGE_KINDS = frozenset({"defines", "owns", "belongs_to_service", "declares"})


def _admission_bytes(path: str, payload_bytes: int) -> int:
    # Cover the table record, primary-key index, and SQLite page slack deterministically.
    return payload_bytes + _CACHE_ROW_OVERHEAD_BYTES + 2 * len(path.encode("utf-8"))


class CacheCodecError(ValueError):
    pass


def _reject_json_constant(value: str) -> object:
    raise CacheCodecError(f"invalid JSON constant: {value}")


def _text(value: object, field: str, *, maximum: int = MAX_STRING_BYTES) -> str:
    if not isinstance(value, str) or len(value.encode("utf-8")) > maximum:
        raise CacheCodecError(f"invalid {field}")
    return value


def _integer(value: object, field: str, *, minimum: int = 1, maximum: int | None = None) -> int:
    if (
        isinstance(value, bool)
        or not isinstance(value, int)
        or value < minimum
        or (maximum is not None and value > maximum)
    ):
        raise CacheCodecError(f"invalid {field}")
    return value


def _boolean(value: object, field: str) -> bool:
    if not isinstance(value, bool):
        raise CacheCodecError(f"invalid {field}")
    return value


def _object(value: object, field: str, keys: set[str]) -> dict[str, object]:
    if not isinstance(value, dict):
        raise CacheCodecError(f"invalid {field}")
    result = cast(dict[object, object], value)
    if set(result) != keys or not all(isinstance(key, str) for key in result):
        raise CacheCodecError(f"invalid {field}")
    return cast(dict[str, object], result)


def _array(value: object, field: str, maximum: int) -> list[object]:
    if not isinstance(value, list):
        raise CacheCodecError(f"invalid {field}")
    result = cast(list[object], value)
    if len(result) > maximum:
        raise CacheCodecError(f"invalid {field}")
    return result


def _json_value(
    value: object, *, depth: int = 0, maximum_depth: int = MAX_DETAIL_DEPTH
) -> JsonValue:
    if depth > maximum_depth:
        raise CacheCodecError("details nesting is too deep")
    if value is None or isinstance(value, bool):
        return value
    if isinstance(value, int) and not isinstance(value, bool):
        return value
    if isinstance(value, float):
        if not math.isfinite(value):
            raise CacheCodecError("non-finite JSON number")
        return value
    if isinstance(value, str):
        return _text(value, "details string", maximum=64 * 1024)
    if isinstance(value, list):
        items = cast(list[object], value)
        if len(items) > 10_000:
            raise CacheCodecError("details list is too large")
        return [_json_value(item, depth=depth + 1, maximum_depth=maximum_depth) for item in items]
    if isinstance(value, dict):
        items = cast(dict[object, object], value)
        if len(items) > 10_000 or not all(isinstance(key, str) for key in items):
            raise CacheCodecError("invalid details object")
        return {
            _text(key, "details key", maximum=1024): _json_value(
                item, depth=depth + 1, maximum_depth=maximum_depth
            )
            for key, item in items.items()
        }
    raise CacheCodecError("unsupported details value")


def _node_payload(node: Node) -> JsonObject:
    return {
        "id": node.id,
        "kind": node.kind,
        "name": node.name,
        "qualname": node.qualname,
        "path": node.path,
        "line": node.line,
        "end_line": node.end_line,
        "is_test": node.is_test,
        "language": node.language,
        "generated": node.generated,
        "details": dict(node.details),
    }


def _edge_payload(edge: Edge) -> JsonObject:
    return {
        "src": edge.src,
        "dst": edge.dst,
        "kind": edge.kind,
        "path": edge.path,
        "line": edge.line,
        "evidence": edge.evidence,
        "confidence": edge.confidence,
    }


def encode(extraction: FileExtraction) -> tuple[bytes, str, int]:
    payload: JsonObject = {
        "format": PAYLOAD_FORMAT,
        "path": extraction.path,
        "source_digest": extraction.source_digest,
        "language": extraction.language,
        "source_lines": extraction.source_lines,
        "is_test": extraction.is_test,
        "generated": extraction.generated,
        "nodes": [_node_payload(node) for node in extraction.nodes],
        "edges": [_edge_payload(edge) for edge in extraction.edges],
        "errors": [list(error) for error in extraction.errors],
        "search_content": [list(item) for item in extraction.search_content],
        "python_ir": extraction.python_ir.to_json() if extraction.python_ir is not None else None,
        "typescript_imports": [list(item) for item in extraction.typescript_imports],
        "component_name": extraction.component_name,
    }
    raw = json.dumps(
        payload,
        sort_keys=True,
        separators=(",", ":"),
        ensure_ascii=False,
        allow_nan=False,
    )
    encoded = raw.encode("utf-8")
    if len(encoded) > MAX_PAYLOAD_BYTES:
        raise CacheCodecError("cache payload exceeds per-file bound")
    return encoded, hashlib.sha256(encoded).hexdigest(), len(encoded)


def decode(
    payload: bytes,
    path: str,
    source_digest: str,
    language: str,
    source_lines: int | None = None,
    is_test: bool | None = None,
    generated: bool | None = None,
) -> FileExtraction:
    if len(payload) > MAX_PAYLOAD_BYTES:
        raise CacheCodecError("cache payload exceeds per-file bound")
    try:
        raw = payload.decode("utf-8")
        parsed: object = json.loads(
            raw,
            parse_constant=_reject_json_constant,
        )
    except (json.JSONDecodeError, RecursionError, UnicodeError) as error:
        raise CacheCodecError("invalid cache JSON") from error
    obj = _object(
        parsed,
        "payload",
        {
            "format",
            "path",
            "source_digest",
            "language",
            "source_lines",
            "is_test",
            "generated",
            "nodes",
            "edges",
            "errors",
            "search_content",
            "python_ir",
            "typescript_imports",
            "component_name",
        },
    )
    if (
        _text(obj["format"], "format", maximum=32) != PAYLOAD_FORMAT
        or _text(obj["path"], "path", maximum=4096) != path
        or _text(obj["source_digest"], "source_digest", maximum=64) != source_digest
        or _text(obj["language"], "language", maximum=32) != language
    ):
        raise CacheCodecError("cache identity mismatch")
    canonical_path = PurePosixPath(path)
    if (
        canonical_path.as_posix() != path
        or path.startswith(("/", "../"))
        or ".." in canonical_path.parts
    ):
        raise CacheCodecError("cache path is not canonical")
    payload_lines = _integer(obj["source_lines"], "source_lines")
    payload_is_test = _boolean(obj["is_test"], "is_test")
    payload_generated = _boolean(obj["generated"], "generated")
    if (
        (source_lines is not None and payload_lines != source_lines)
        or (is_test is not None and payload_is_test != is_test)
        or (generated is not None and payload_generated != generated)
    ):
        raise CacheCodecError("cache classification mismatch")
    nodes: list[Node] = []
    node_ids: set[str] = set()
    for raw_node in _array(obj["nodes"], "nodes", MAX_NODES):
        item = _object(
            raw_node,
            "node",
            {
                "id",
                "kind",
                "name",
                "qualname",
                "path",
                "line",
                "end_line",
                "is_test",
                "language",
                "generated",
                "details",
            },
        )
        node_path = _text(item["path"], "node.path", maximum=4096)
        if node_path != path:
            raise CacheCodecError("node escapes owning path")
        node_id = _text(item["id"], "node.id", maximum=4096)
        kind = _text(item["kind"], "node.kind", maximum=128)
        node_language = _text(item["language"], "node.language", maximum=32)
        if node_language != language:
            raise CacheCodecError("node language does not match cache row")
        prefix = {
            ("class", "python"): "class:",
            ("function", "python"): "py:",
            ("function", "typescript"): "ts:",
            ("function", "javascript"): "ts:",
            ("function", "vue"): "ts:",
            ("test", "python"): "py:",
            ("rpc", "proto"): "rpc:",
            ("service", "proto"): "proto-service:",
            ("message", "proto"): "proto-message:",
            ("declaration", "yaml"): "declaration:",
        }.get((kind, node_language))
        if prefix is None or not node_id.startswith(f"{prefix}{path}:"):
            raise CacheCodecError("node id is not owned by the cache path")
        if node_id in node_ids:
            raise CacheCodecError("duplicate local node id")
        node_ids.add(node_id)
        line = _integer(item["line"], "node.line")
        end_line_raw = item["end_line"]
        end_line = None if end_line_raw is None else _integer(end_line_raw, "node.end_line")
        if end_line is not None and end_line < line:
            raise CacheCodecError("invalid node source range")
        if line > payload_lines or (end_line is not None and end_line > payload_lines):
            raise CacheCodecError("node source range exceeds file")
        details = _json_value(item["details"])
        if not isinstance(details, dict):
            raise CacheCodecError("node details must be an object")
        node_is_test = _boolean(item["is_test"], "node.is_test")
        node_generated = _boolean(item["generated"], "node.generated")
        if node_is_test != payload_is_test or node_generated != payload_generated:
            raise CacheCodecError("node classification mismatch")
        nodes.append(
            Node(
                node_id,
                kind,
                _text(item["name"], "node.name", maximum=4096),
                _text(item["qualname"], "node.qualname", maximum=8192),
                node_path,
                line,
                node_is_test,
                node_language,
                node_generated,
                details=details,
                end_line=end_line,
            )
        )
    edges: list[Edge] = []
    for raw_edge in _array(obj["edges"], "edges", MAX_EDGES):
        item = _object(
            raw_edge,
            "edge",
            {"src", "dst", "kind", "path", "line", "evidence", "confidence"},
        )
        if _text(item["path"], "edge.path", maximum=4096) != path:
            raise CacheCodecError("edge escapes owning path")
        src = _text(item["src"], "edge.src", maximum=4096)
        dst = _text(item["dst"], "edge.dst", maximum=4096)
        kind = _text(item["kind"], "edge.kind", maximum=128)
        local_anchors = {
            f"module:{path}",
            f"component:{'/'.join(PurePosixPath(path).parts[:2])}",
        }
        if (
            kind not in _LOCAL_EDGE_KINDS
            or src not in node_ids | local_anchors
            or dst not in node_ids | local_anchors
        ):
            raise CacheCodecError("cache edge is not file-local")
        edges.append(
            Edge(
                src,
                dst,
                kind,
                path,
                _integer(item["line"], "edge.line", maximum=payload_lines),
                _text(item["evidence"], "edge.evidence", maximum=64 * 1024),
                _text(item["confidence"], "edge.confidence", maximum=32),
            )
        )
    errors: list[tuple[str, int, str]] = []
    for raw_error in _array(obj["errors"], "errors", MAX_ERRORS):
        item = _array(raw_error, "error", 3)
        if len(item) != 3 or _text(item[0], "error.path", maximum=4096) != path:
            raise CacheCodecError("invalid local error")
        errors.append(
            (
                path,
                _integer(item[1], "error.line", maximum=payload_lines),
                _text(item[2], "error.message", maximum=64 * 1024),
            )
        )
    search: list[tuple[str, str]] = []
    for raw_search in _array(obj["search_content"], "search_content", MAX_SEARCH_ENTRIES):
        item = _array(raw_search, "search entry", 2)
        if len(item) != 2:
            raise CacheCodecError("invalid search entry")
        node_id = _text(item[0], "search node", maximum=4096)
        if node_id not in node_ids:
            raise CacheCodecError("search entry references non-local node")
        search.append((node_id, _text(item[1], "search content", maximum=64 * 1024)))
    component_name_raw = obj["component_name"]
    component_name = (
        None
        if component_name_raw is None
        else _text(component_name_raw, "component_name", maximum=4096)
    )
    python_ir_raw = obj["python_ir"]
    python_ir: PythonLinkerInput | None = None
    if python_ir_raw is not None:
        if language != "python":
            raise CacheCodecError("Python linker IR does not match cache row language")
        normalized_ir = _json_value(python_ir_raw, maximum_depth=128)
        if not isinstance(normalized_ir, dict):
            raise CacheCodecError("Python linker IR must be an object")
        try:
            python_ir = PythonLinkerInput.from_json(normalized_ir, payload_lines)
        except ValueError as error:
            raise CacheCodecError("invalid Python linker input") from error
    typescript_imports: list[tuple[int, str]] = []
    if obj["typescript_imports"] and language not in {"typescript", "javascript", "vue"}:
        raise CacheCodecError("TypeScript linker IR does not match cache row language")
    for raw_import in _array(obj["typescript_imports"], "typescript_imports", MAX_EDGES):
        item = _array(raw_import, "typescript import", 2)
        if len(item) != 2:
            raise CacheCodecError("invalid TypeScript linker IR")
        typescript_imports.append(
            (
                _integer(item[0], "typescript import line", maximum=payload_lines),
                _text(item[1], "typescript import specifier", maximum=4096),
            )
        )
    canonical = json.dumps(
        parsed,
        sort_keys=True,
        separators=(",", ":"),
        ensure_ascii=False,
        allow_nan=False,
    )
    if canonical != raw:
        raise CacheCodecError("cache JSON is not canonical")
    return FileExtraction(
        path,
        source_digest,
        language,
        payload_lines,
        payload_is_test,
        payload_generated,
        tuple(nodes),
        tuple(edges),
        tuple(errors),
        tuple(search),
        python_ir,
        tuple(typescript_imports),
        component_name,
    )


def load(
    database: Path,
    *,
    root: Path,
    candidates: Mapping[str, tuple[str, str, int, bool, bool]],
    extraction_version: str,
) -> dict[str, FileExtraction]:
    """Read independently validated rows; any database defect becomes zero reuse."""
    accepted: dict[str, FileExtraction] = {}
    total = _CACHE_FIXED_OVERHEAD_BYTES
    descriptor = -1
    try:
        for suffix in ("-wal", "-shm", "-journal"):
            if os.path.lexists(f"{database}{suffix}"):
                return {}
        descriptor = os.open(
            database,
            os.O_RDONLY | os.O_CLOEXEC | getattr(os, "O_NOFOLLOW", 0),
        )
        opened = os.fstat(descriptor)
        if not stat.S_ISREG(opened.st_mode) or opened.st_size > MAX_DATABASE_BYTES:
            return {}
        uri = f"file:/proc/self/fd/{descriptor}?mode=ro&immutable=1"
        with closing(sqlite3.connect(uri, uri=True)) as connection, connection:
            if connection.execute("PRAGMA quick_check").fetchone() != ("ok",):
                return {}
            stored = dict(
                connection.execute(
                    "SELECT key, value FROM metadata WHERE key IN ('root', 'cache_schema_version')"
                )
            )
            if stored != {"root": str(root), "cache_schema_version": CACHE_SCHEMA_VERSION}:
                return {}
            shape = tuple(
                (row[1], row[2], row[3], row[5])
                for row in connection.execute("PRAGMA table_info(file_extractions)")
            )
            if shape != _ROW_SHAPE:
                return {}
            select_candidate = (
                "SELECT path, source_digest, language, extraction_version, schema_version, "
                "tool_version, payload_format, payload_version, payload, payload_digest, "
                "payload_bytes, canonical_digest, canonical_bytes "
                "FROM file_extractions WHERE path = ?"
            )
            for candidate_path, expected in sorted(candidates.items()):
                row = connection.execute(select_candidate, (candidate_path,)).fetchone()
                if row is None:
                    continue
                try:
                    (
                        path,
                        digest,
                        language,
                        version,
                        schema,
                        tool,
                        payload_format,
                        payload_version,
                        payload,
                        payload_digest,
                        payload_bytes,
                        canonical_digest,
                        canonical_bytes,
                    ) = row
                    if (
                        path != candidate_path
                        or expected[:2] != (digest, language)
                        or version != extraction_version
                        or schema != CACHE_SCHEMA_VERSION
                        or tool != TOOL_VERSION
                        or payload_format != PAYLOAD_FORMAT
                        or payload_version != PAYLOAD_VERSION
                        or not isinstance(payload, bytes)
                        or not isinstance(payload_bytes, int)
                        or payload_bytes != len(payload)
                        or payload_bytes > MAX_PAYLOAD_BYTES
                        or hashlib.sha256(payload).hexdigest() != payload_digest
                        or canonical_digest != payload_digest
                        or canonical_bytes != payload_bytes
                    ):
                        continue
                    decoded = decode(
                        payload,
                        path,
                        digest,
                        language,
                        expected[2],
                        expected[3],
                        expected[4],
                    )
                    total += _admission_bytes(path, payload_bytes)
                    if len(accepted) >= MAX_CACHE_ROWS or total > MAX_TOTAL_CACHE_BYTES:
                        return {}
                    accepted[path] = decoded
                except (
                    CacheCodecError,
                    RecursionError,
                    TypeError,
                    ValueError,
                    UnicodeError,
                ):
                    continue
    except (sqlite3.Error, OSError, ValueError):
        return {}
    finally:
        if descriptor >= 0:
            os.close(descriptor)
    return accepted


def rows(
    extractions: tuple[FileExtraction, ...], extraction_version: str
) -> list[tuple[object, ...]]:
    encoded: list[tuple[int, str, tuple[object, ...]]] = []
    total = _CACHE_FIXED_OVERHEAD_BYTES
    for extraction in extractions:
        try:
            payload, payload_digest, payload_bytes = encode(extraction)
        except (CacheCodecError, RecursionError, TypeError, ValueError, UnicodeError):
            continue
        encoded.append(
            (
                payload_bytes,
                extraction.path,
                (
                    extraction.path,
                    extraction.source_digest,
                    extraction.language,
                    extraction_version,
                    CACHE_SCHEMA_VERSION,
                    TOOL_VERSION,
                    PAYLOAD_FORMAT,
                    PAYLOAD_VERSION,
                    payload,
                    payload_digest,
                    payload_bytes,
                    payload_digest,
                    payload_bytes,
                ),
            )
        )
    result: list[tuple[object, ...]] = []
    for payload_bytes, path, row in sorted(encoded):
        admitted_bytes = _admission_bytes(path, payload_bytes)
        if len(result) >= MAX_CACHE_ROWS or total + admitted_bytes > MAX_TOTAL_CACHE_BYTES:
            continue
        total += admitted_bytes
        result.append(row)
    return sorted(result, key=lambda row: cast(str, row[0]))
