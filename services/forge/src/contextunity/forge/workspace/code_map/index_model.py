# ruff: noqa: E501
from __future__ import annotations

import hashlib
import json
import os
import sqlite3
from collections.abc import Iterable, Mapping
from dataclasses import dataclass, field
from pathlib import Path, PurePosixPath
from typing import Protocol

from ..exceptions import LocalEvidenceInvalidArgumentError, LocalEvidenceUnavailableError
from ..identity import GitOutputLimitError, run_git
from .index_types import (
    JsonObject,
    JsonValue,
    empty_json_object,
    normalize_json,
    parse_json_object,
)

SOURCE_DIRS = ("packages", "services", "extensions")
LANGUAGES = {
    ".py": "python",
    ".pyi": "python",
    ".proto": "proto",
    ".ts": "typescript",
    ".tsx": "typescript",
    ".js": "javascript",
    ".jsx": "javascript",
    ".vue": "vue",
    ".yaml": "yaml",
    ".yml": "yaml",
    ".toml": "toml",
}
SCHEMA_VERSION = "5"
_IGNORED_DIRECTORY_NAMES = frozenset(
    {".venv", "__pycache__", "coverage", "dist", "node_modules", "vendor", "vendors"}
)
_IGNORED_FILE_NAMES = frozenset(
    {"package-lock.json", "pnpm-lock.yaml", "poetry.lock", "uv.lock", "yarn.lock"}
)
_IGNORED_FILE_SUFFIXES = ("-lock.yaml", "-lock.yml", ".min.js", ".min.ts")
MAX_SOURCE_FILES = 10_000
MAX_SOURCE_BYTES = 512 * 1024 * 1024
MAX_GIT_STATUS_BYTES = 4 * 1024 * 1024
_HASH_CHUNK_BYTES = 1024 * 1024
SCHEMA = """
CREATE TABLE metadata (key TEXT PRIMARY KEY, value TEXT NOT NULL);
CREATE TABLE files (
    path TEXT PRIMARY KEY, digest TEXT NOT NULL, language TEXT NOT NULL,
    is_test INTEGER NOT NULL, generated INTEGER NOT NULL
);
CREATE TABLE nodes (
    id TEXT PRIMARY KEY, kind TEXT NOT NULL, name TEXT NOT NULL, qualname TEXT NOT NULL,
    path TEXT NOT NULL, line INTEGER NOT NULL, is_test INTEGER NOT NULL,
    language TEXT NOT NULL, generated INTEGER NOT NULL, details TEXT NOT NULL
);
CREATE TABLE edges (
    id INTEGER PRIMARY KEY, src TEXT NOT NULL, dst TEXT NOT NULL, kind TEXT NOT NULL,
    path TEXT NOT NULL, line INTEGER NOT NULL, evidence TEXT NOT NULL,
    confidence TEXT NOT NULL,
    occurrence_count INTEGER NOT NULL CHECK(occurrence_count > 0),
    UNIQUE(src, dst, kind, path, line)
);
CREATE TABLE errors (path TEXT NOT NULL, line INTEGER NOT NULL, message TEXT NOT NULL);
CREATE INDEX nodes_name ON nodes(name);
CREATE INDEX nodes_qualname ON nodes(qualname);
CREATE INDEX nodes_kind ON nodes(kind);
CREATE INDEX edges_src ON edges(src);
CREATE INDEX edges_dst ON edges(dst);
CREATE INDEX edges_kind ON edges(kind);
"""


@dataclass(frozen=True)
class SourceInventory:
    """Deterministic source paths plus bounded discovery-quality counters."""

    paths: tuple[Path, ...]
    excluded_files: int
    pruned_directories: int


@dataclass(frozen=True)
class Node:
    id: str
    kind: str
    name: str
    qualname: str
    path: str
    line: int = 1
    is_test: bool = False
    language: str = "unknown"
    generated: bool = False
    details: Mapping[str, JsonValue] = field(default_factory=empty_json_object)


@dataclass(frozen=True)
class Edge:
    src: str
    dst: str
    kind: str
    path: str
    line: int
    evidence: str
    confidence: str = "exact"
    occurrence_count: int = field(default=1, compare=False)


class Facts:
    def __init__(self) -> None:
        self.nodes: dict[str, Node] = {}
        self.edges: dict[Edge, int] = {}
        self.errors: list[tuple[str, int, str]] = []

    def node(self, node: Node) -> None:
        self.nodes.setdefault(node.id, node)

    def edge(self, edge: Edge) -> None:
        if edge.src != edge.dst:
            self.edges[edge] = self.edges.get(edge, 0) + edge.occurrence_count

    def error(self, path: str, line: int, message: str) -> None:
        self.errors.append((path, line, message))


def _ignored_file(name: str) -> bool:
    """Return whether a filename is excluded by the code-owned discovery policy."""
    lowered = name.lower()
    return lowered in _IGNORED_FILE_NAMES or lowered.endswith(_IGNORED_FILE_SUFFIXES)


def discover_source_files(root: Path) -> SourceInventory:
    """Walk source roots once while pruning deterministic noise before descent."""
    roots = [
        root / name
        for name in SOURCE_DIRS
        if (root / name).is_dir() and not (root / name).is_symlink()
    ]
    if not roots:
        raise LocalEvidenceInvalidArgumentError(
            "root must contain packages, services, or extensions"
        )

    def fail_walk(error: OSError) -> None:
        raise LocalEvidenceUnavailableError("Unable to read Code Map source tree") from error

    paths: set[Path] = set()
    excluded_files = 0
    pruned_directories = 0
    for source_root in roots:
        for current, directories, filenames in os.walk(
            source_root,
            topdown=True,
            onerror=fail_walk,
        ):
            current_path = Path(current)
            retained: list[str] = []
            for directory in sorted(directories):
                candidate = current_path / directory
                if directory.lower() in _IGNORED_DIRECTORY_NAMES or candidate.is_symlink():
                    pruned_directories += 1
                else:
                    retained.append(directory)
            directories[:] = retained

            for filename in sorted(filenames):
                candidate = current_path / filename
                if _ignored_file(filename):
                    excluded_files += 1
                    continue
                if (
                    candidate.suffix.lower() in LANGUAGES
                    and not candidate.is_symlink()
                    and candidate.is_file()
                ):
                    paths.add(candidate)
                    if len(paths) > MAX_SOURCE_FILES:
                        raise LocalEvidenceUnavailableError(
                            f"Code Map source inventory exceeds {MAX_SOURCE_FILES} files"
                        )
    return SourceInventory(
        paths=tuple(sorted(paths)),
        excluded_files=excluded_files,
        pruned_directories=pruned_directories,
    )


class _Digest(Protocol):
    def update(self, data: bytes, /) -> None: ...


def _update_file_hash(digest: _Digest, path: Path, *, remaining: int) -> int:
    consumed = 0
    with path.open("rb") as handle:
        while chunk := handle.read(min(_HASH_CHUNK_BYTES, remaining - consumed + 1)):
            consumed += len(chunk)
            if consumed > remaining:
                raise LocalEvidenceUnavailableError(
                    f"Code Map source corpus exceeds {MAX_SOURCE_BYTES} bytes"
                )
            digest.update(chunk)
    return consumed


def corpus_hash(root: Path, paths: Iterable[Path]) -> str:
    digest = hashlib.sha256()
    consumed = 0
    for index, path in enumerate(paths, 1):
        if index > MAX_SOURCE_FILES:
            raise LocalEvidenceUnavailableError(
                f"Code Map source inventory exceeds {MAX_SOURCE_FILES} files"
            )
        digest.update(path.relative_to(root).as_posix().encode())
        digest.update(b"\0")
        consumed += _update_file_hash(digest, path, remaining=MAX_SOURCE_BYTES - consumed)
        digest.update(b"\0")
    return digest.hexdigest()


def _eligible_relative_source(relative: str) -> bool:
    path = PurePosixPath(relative)
    return (
        bool(path.parts)
        and path.parts[0] in SOURCE_DIRS
        and not any(part.lower() in _IGNORED_DIRECTORY_NAMES for part in path.parts[:-1])
        and not _ignored_file(path.name)
        and path.suffix.lower() in LANGUAGES
    )


def _case_exact_glob(value: str) -> str:
    """Express case-insensitive matching without weakening source-root case semantics."""
    return "".join(f"[{char.lower()}{char.upper()}]" if char.isalpha() else char for char in value)


def _git_source_pathspecs() -> tuple[str, ...]:
    """Return Git pathspecs matching the case semantics of source inventory policy."""
    includes = [
        f":(glob){root}/**/*{_case_exact_glob(suffix)}"
        for root in SOURCE_DIRS
        for suffix in sorted(LANGUAGES)
    ]
    excluded_directories = [
        f":(exclude,glob){root}/**/{_case_exact_glob(directory)}/**"
        for root in SOURCE_DIRS
        for directory in sorted(_IGNORED_DIRECTORY_NAMES)
    ]
    excluded_names = [
        f":(exclude,glob){root}/**/{_case_exact_glob(name)}"
        for root in SOURCE_DIRS
        for name in sorted(_IGNORED_FILE_NAMES)
    ]
    excluded_suffixes = [
        f":(exclude,glob){root}/**/*{_case_exact_glob(suffix)}"
        for root in SOURCE_DIRS
        for suffix in _IGNORED_FILE_SUFFIXES
    ]
    return tuple([*includes, *excluded_directories, *excluded_names, *excluded_suffixes])


def worktree_fingerprint(root: Path) -> str | None:
    """Return a bounded Git/worktree fingerprint over the indexed source domain."""
    source_pathspecs = _git_source_pathspecs()
    try:
        head = run_git(
            root,
            "rev-parse",
            "HEAD",
            max_output_bytes=256,
            timeout_seconds=5,
        ).strip()
        remaining = MAX_GIT_STATUS_BYTES
        changed = run_git(
            root,
            "diff",
            "--name-only",
            "-z",
            "HEAD",
            "--",
            *source_pathspecs,
            max_output_bytes=remaining,
            timeout_seconds=5,
        )
        remaining -= len(changed)
        untracked = run_git(
            root,
            "ls-files",
            "--others",
            "--exclude-standard",
            "-z",
            "--",
            *source_pathspecs,
            max_output_bytes=remaining,
            timeout_seconds=5,
        )
        remaining -= len(untracked)
        ignored = run_git(
            root,
            "ls-files",
            "--others",
            "--ignored",
            "--exclude-standard",
            "-z",
            "--",
            *source_pathspecs,
            max_output_bytes=remaining,
            timeout_seconds=5,
        )
    except LocalEvidenceUnavailableError as error:
        if isinstance(error.__cause__, GitOutputLimitError):
            raise LocalEvidenceUnavailableError(
                "Code Map Git changed set exceeds its byte bound"
            ) from error
        return None
    raw_paths = [
        value
        for value in (*changed.split(b"\0"), *untracked.split(b"\0"), *ignored.split(b"\0"))
        if value
    ]
    relative_paths: set[str] = set()
    for raw_path in raw_paths:
        try:
            relative = raw_path.decode("utf-8")
        except UnicodeDecodeError as error:
            raise LocalEvidenceUnavailableError("Code Map Git path is not UTF-8") from error
        if _eligible_relative_source(relative):
            relative_paths.add(relative)
    if len(relative_paths) > MAX_SOURCE_FILES:
        raise LocalEvidenceUnavailableError(
            f"Code Map changed set exceeds {MAX_SOURCE_FILES} files"
        )
    digest = hashlib.sha256(head)
    consumed = 0
    for relative in sorted(relative_paths):
        digest.update(b"\0" + relative.encode())
        path = root / relative
        if not path.exists():
            continue
        if path.is_symlink() or not path.is_file():
            raise LocalEvidenceUnavailableError("Code Map changed path is not a regular file")
        consumed += _update_file_hash(digest, path, remaining=MAX_SOURCE_BYTES - consumed)
    return digest.hexdigest()


def index_version() -> str:
    digest = hashlib.sha256(SCHEMA_VERSION.encode())
    for path in sorted(Path(__file__).parent.glob("index_*.py")):
        digest.update(path.name.encode())
        digest.update(path.read_bytes())
    return digest.hexdigest()[:12]


def metadata(connection: sqlite3.Connection, key: str) -> str | None:
    row = connection.execute("SELECT value FROM metadata WHERE key = ?", (key,)).fetchone()
    return str(row[0]) if row else None


def insert_facts(connection: sqlite3.Connection, facts: Facts) -> None:
    connection.executemany(
        "INSERT INTO nodes VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
        (
            (
                node.id,
                node.kind,
                node.name,
                node.qualname,
                node.path,
                node.line,
                node.is_test,
                node.language,
                node.generated,
                json.dumps(node.details, sort_keys=True),
            )
            for node in sorted(facts.nodes.values(), key=lambda item: item.id)
        ),
    )
    connection.executemany(
        "INSERT INTO edges(src, dst, kind, path, line, evidence, confidence, occurrence_count) VALUES (?, ?, ?, ?, ?, ?, ?, ?)",
        (
            (
                edge.src,
                edge.dst,
                edge.kind,
                edge.path,
                edge.line,
                edge.evidence,
                edge.confidence,
                occurrence_count,
            )
            for edge, occurrence_count in sorted(
                facts.edges.items(),
                key=lambda item: (
                    item[0].src,
                    item[0].dst,
                    item[0].kind,
                    item[0].path,
                    item[0].line,
                    item[0].evidence,
                    item[0].confidence,
                ),
            )
            if edge.src in facts.nodes and edge.dst in facts.nodes
        ),
    )
    connection.executemany("INSERT INTO errors VALUES (?, ?, ?)", facts.errors)


def row_dict(row: sqlite3.Row) -> JsonObject:
    result: JsonObject = {}
    for key in row.keys():
        raw = row[key]
        result[key] = (
            parse_json_object(raw)
            if key == "details" and isinstance(raw, str)
            else normalize_json(raw)
        )
    return result
