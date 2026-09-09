# ruff: noqa: E501
from __future__ import annotations

import hashlib
import os
import sqlite3
from collections.abc import Callable, Iterable
from pathlib import Path, PurePosixPath
from typing import Protocol

from ..constants import CODE_MAP_SOURCE_ROOTS
from ..exceptions import LocalEvidenceInvalidArgumentError, LocalEvidenceUnavailableError
from ..identity import GitOutputLimitError, run_git
from .index_inventory import INDEX_VERSION
from .index_model_types import Edge as Edge
from .index_model_types import Facts as Facts
from .index_model_types import Node as Node
from .index_model_types import SourceInventory
from .index_types import (
    JsonObject,
    normalize_json,
    parse_json_object,
)

SOURCE_DIRS = CODE_MAP_SOURCE_ROOTS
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
_IGNORED_DIRECTORY_NAMES = frozenset(
    {".venv", "__pycache__", "coverage", "dist", "node_modules", "vendor", "vendors"}
)
_IGNORED_FILE_NAMES = frozenset(
    {"package-lock.json", "pnpm-lock.yaml", "poetry.lock", "uv.lock", "yarn.lock"}
)
_IGNORED_FILE_SUFFIXES = ("-lock.yaml", "-lock.yml", ".min.js", ".min.ts")
_TEST_FIXTURE_PREFIX = ("tests", "fixtures")
MAX_SOURCE_FILES = 10_000
MAX_SOURCE_BYTES = 512 * 1024 * 1024
MAX_GIT_STATUS_BYTES = 4 * 1024 * 1024
_HASH_CHUNK_BYTES = 1024 * 1024


def _ignored_file(name: str) -> bool:
    """Return whether a filename is excluded by the code-owned discovery policy."""
    lowered = name.lower()
    return lowered in _IGNORED_FILE_NAMES or lowered.endswith(_IGNORED_FILE_SUFFIXES)


def discover_source_files(
    root: Path, *, check: Callable[[], None] | None = None
) -> SourceInventory:
    """Walk source roots once while pruning deterministic noise before descent."""
    roots = [
        root / name
        for name in SOURCE_DIRS
        if (root / name).is_dir() and not (root / name).is_symlink()
    ]
    if not roots:
        raise LocalEvidenceInvalidArgumentError(
            "root must contain packages, services, extensions, or tests"
        )

    def fail_walk(error: OSError) -> None:
        raise LocalEvidenceUnavailableError("Unable to read Code Map source tree") from error

    paths: set[Path] = set()
    excluded_files = 0
    pruned_directories = 0
    for source_root in roots:
        if check is not None:
            check()
        for current, directories, filenames in os.walk(
            source_root,
            topdown=True,
            onerror=fail_walk,
        ):
            if check is not None:
                check()
            current_path = Path(current)
            retained: list[str] = []
            for directory in sorted(directories):
                if check is not None:
                    check()
                candidate = current_path / directory
                if directory.lower() in _IGNORED_DIRECTORY_NAMES or candidate.is_symlink():
                    pruned_directories += 1
                else:
                    retained.append(directory)
            directories[:] = retained

            for filename in sorted(filenames):
                if check is not None:
                    check()
                candidate = current_path / filename
                if _ignored_file(filename):
                    excluded_files += 1
                    continue
                if (
                    is_eligible_relative_source(candidate.relative_to(root).as_posix())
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


def _update_file_hash(
    digest: _Digest,
    path: Path,
    *,
    remaining: int,
    check: Callable[[], None] | None = None,
) -> int:
    consumed = 0
    with path.open("rb") as handle:
        while True:
            if check is not None:
                check()
            chunk = handle.read(min(_HASH_CHUNK_BYTES, remaining - consumed + 1))
            if not chunk:
                break
            consumed += len(chunk)
            if consumed > remaining:
                raise LocalEvidenceUnavailableError(
                    f"Code Map source corpus exceeds {MAX_SOURCE_BYTES} bytes"
                )
            digest.update(chunk)
    return consumed


def corpus_hash(
    root: Path, paths: Iterable[Path], *, check: Callable[[], None] | None = None
) -> str:
    digest = hashlib.sha256()
    consumed = 0
    for index, path in enumerate(paths, 1):
        if check is not None:
            check()
        if index > MAX_SOURCE_FILES:
            raise LocalEvidenceUnavailableError(
                f"Code Map source inventory exceeds {MAX_SOURCE_FILES} files"
            )
        digest.update(path.relative_to(root).as_posix().encode())
        digest.update(b"\0")
        consumed += _update_file_hash(
            digest,
            path,
            remaining=MAX_SOURCE_BYTES - consumed,
            check=check,
        )
        digest.update(b"\0")
    return digest.hexdigest()


def is_eligible_relative_source(relative: str) -> bool:
    path = PurePosixPath(relative)
    return (
        bool(path.parts)
        and path.parts[0] in SOURCE_DIRS
        and not (
            path.parts[:2] == _TEST_FIXTURE_PREFIX
            and (
                path.suffix.lower() not in {".py", ".pyi"} or "documentation_sources" in path.parts
            )
        )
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


def worktree_fingerprint(root: Path, *, check: Callable[[], None] | None = None) -> str | None:
    """Return a bounded Git/worktree fingerprint over the indexed source domain."""
    source_pathspecs = _git_source_pathspecs()
    try:
        if check is not None:
            check()
        head = run_git(
            root,
            "rev-parse",
            "HEAD",
            max_output_bytes=256,
            timeout_seconds=5,
            check=check,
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
            check=check,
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
            check=check,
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
            check=check,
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
        if check is not None:
            check()
        try:
            relative = raw_path.decode("utf-8")
        except UnicodeDecodeError as error:
            raise LocalEvidenceUnavailableError("Code Map Git path is not UTF-8") from error
        if is_eligible_relative_source(relative):
            relative_paths.add(relative)
    if len(relative_paths) > MAX_SOURCE_FILES:
        raise LocalEvidenceUnavailableError(
            f"Code Map changed set exceeds {MAX_SOURCE_FILES} files"
        )
    digest = hashlib.sha256(head)
    consumed = 0
    for relative in sorted(relative_paths):
        if check is not None:
            check()
        digest.update(b"\0" + relative.encode())
        path = root / relative
        if not path.exists():
            continue
        if path.is_symlink() or not path.is_file():
            raise LocalEvidenceUnavailableError("Code Map changed path is not a regular file")
        consumed += _update_file_hash(
            digest, path, remaining=MAX_SOURCE_BYTES - consumed, check=check
        )
    return digest.hexdigest()


def index_version() -> str:
    """Return the immutable persisted Code Map contract version."""
    return INDEX_VERSION


def metadata(connection: sqlite3.Connection, key: str) -> str | None:
    """Read one persisted Code Map metadata value."""
    row = connection.execute("SELECT value FROM metadata WHERE key = ?", (key,)).fetchone()
    return str(row[0]) if row else None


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
