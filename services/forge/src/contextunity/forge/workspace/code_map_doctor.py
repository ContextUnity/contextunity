"""Bounded metadata-only source diagnostics for Code Map Doctor."""

from __future__ import annotations

import sqlite3
from collections.abc import Callable
from dataclasses import dataclass
from pathlib import PurePosixPath
from typing import Literal

from contextunity.forge.workspace.source_descriptor import SourceFileMetadata, file_digest

from . import code_map_request
from .code_map.index_model import (
    MAX_SOURCE_BYTES,
    MAX_SOURCE_FILES,
    discover_source_files,
    is_eligible_relative_source,
)
from .code_map.index_types import JsonObject, JsonValue
from .code_map_currentness import MAX_CODE_MAP_FILE_BYTES
from .exceptions import LocalEvidenceUnavailableError
from .identity import LocalWorkspace, workspace_instance_is_current
from .snapshot_reader import MAX_FILES, unavailable

_PERSISTED_METADATA_QUERY = (
    "SELECT path, digest, mtime_ns, ctime_ns, size FROM files ORDER BY path LIMIT ?"
)


@dataclass(frozen=True)
class PersistedDoctorFile:
    """One validated source manifest row used only for metadata diagnostics."""

    digest: str
    mtime_ns: int
    ctime_ns: int
    size: int


@dataclass(frozen=True)
class MetadataAudit:
    """Bounded diagnostic candidates, not a source-currentness certificate."""

    paths: tuple[str, ...]


def _check(check: Callable[[], None] | None) -> None:
    if check is not None:
        check()


def read_persisted_metadata(
    connection: sqlite3.Connection, *, check: Callable[[], None] | None = None
) -> dict[str, PersistedDoctorFile]:
    """Read validated descriptor metadata from one compatible SQLite manifest."""
    files: dict[str, PersistedDoctorFile] = {}
    try:
        rows = connection.execute(_PERSISTED_METADATA_QUERY, (MAX_FILES + 1,))
        for count, row in enumerate(rows, 1):
            _check(check)
            if count > MAX_FILES or len(row) != 5:
                raise unavailable("Persisted Code Map snapshot exceeds its item bound")
            path, digest, mtime_ns, ctime_ns, size = row
            relative = PurePosixPath(path) if isinstance(path, str) else PurePosixPath()
            if (
                not isinstance(path, str)
                or not isinstance(digest, str)
                or type(mtime_ns) is not int
                or type(ctime_ns) is not int
                or type(size) is not int
                or not path
                or "\0" in path
                or len(digest) != 64
                or any(character not in "0123456789abcdef" for character in digest)
                or relative.is_absolute()
                or ".." in relative.parts
                or path != relative.as_posix()
                or not is_eligible_relative_source(path)
                or mtime_ns < 0
                or ctime_ns < 0
                or size < 0
                or path in files
            ):
                raise unavailable("Persisted Code Map snapshot has invalid manifest metadata")
            files[path] = PersistedDoctorFile(
                digest=digest,
                mtime_ns=mtime_ns,
                ctime_ns=ctime_ns,
                size=size,
            )
    except sqlite3.Error as error:
        raise unavailable("Persisted Code Map snapshot query failed", error)
    return files


def audit_source_metadata(
    workspace: LocalWorkspace,
    persisted: dict[str, PersistedDoctorFile],
    *,
    check: Callable[[], None] | None = None,
) -> MetadataAudit:
    """Compare one live path inventory without turning metadata equality into freshness proof."""
    if not workspace_instance_is_current(workspace):
        raise LocalEvidenceUnavailableError("Code Map Doctor workspace was replaced during audit")
    inventory = discover_source_files(workspace.root, check=check)
    current = {path.relative_to(workspace.root).as_posix(): path for path in inventory.paths}
    candidates = set(current).symmetric_difference(persisted)
    candidate_bytes = 0
    for relative in sorted(set(current).intersection(persisted)):
        _check(check)
        stored = persisted[relative]
        captured = file_digest(
            workspace.root,
            relative,
            max_file_bytes=MAX_CODE_MAP_FILE_BYTES,
            remaining_total_bytes=MAX_SOURCE_BYTES - candidate_bytes,
            expected_metadata=SourceFileMetadata(
                mtime_ns=stored.mtime_ns,
                ctime_ns=stored.ctime_ns,
                size=stored.size,
            ),
            check=check,
        )
        if captured.digest is None:
            continue
        candidate_bytes += captured.metadata.size
        if captured.digest != stored.digest:
            candidates.add(relative)
    if not workspace_instance_is_current(workspace):
        raise LocalEvidenceUnavailableError("Code Map Doctor workspace was replaced during audit")
    rechecked = discover_source_files(workspace.root, check=check)
    rechecked_paths = {path.relative_to(workspace.root).as_posix() for path in rechecked.paths}
    if set(current) != rechecked_paths:
        raise LocalEvidenceUnavailableError("Code Map Doctor source changed during audit")
    if len(candidates) > MAX_SOURCE_FILES:
        raise LocalEvidenceUnavailableError("Code Map Doctor candidates exceed their item bound")
    return MetadataAudit(paths=tuple(sorted(candidates)))


def changed_source_path_diagnostic(
    connection: sqlite3.Connection,
    workspace: LocalWorkspace,
    *,
    mode: Literal["summary", "candidates", "audit"],
    limit: int,
    check: Callable[[], None] | None = None,
) -> JsonObject:
    """Project one bounded Doctor path hint without claiming source currentness."""
    if mode == "summary":
        return {
            "changed_source_paths_status": "not_checked",
            "changed_source_paths_completeness": "not_checked",
        }
    try:
        if mode == "candidates":
            _check(check)
            selection = code_map_request.collect_changed_set(
                workspace,
                expected=set(),
                include_untracked=True,
                run_git_operation=code_map_request.run_git,
            )
            paths = tuple(
                path for path in selection.selected_paths if is_eligible_relative_source(path)
            )
            _check(check)
            status = "git_hint"
            completeness = "git_routing_hint_only"
        elif mode == "audit":
            persisted = read_persisted_metadata(connection, check=check)
            paths = audit_source_metadata(workspace, persisted, check=check).paths
            status = "metadata_audit"
            completeness = "metadata_candidates_not_currentness_proof"
        else:
            raise LocalEvidenceUnavailableError("Code Map Doctor mode is invalid")
    except LocalEvidenceUnavailableError:
        return {
            "changed_source_paths_status": "unavailable",
            "changed_source_paths_completeness": "unavailable",
        }
    shown: list[JsonValue] = [path for path in paths[:limit]]
    return {
        "changed_source_paths_status": status,
        "changed_source_paths_authority": "diagnostic_candidates_only",
        "changed_source_paths_completeness": completeness,
        "changed_source_paths": shown,
        "changed_source_path_count": len(paths),
        "changed_source_paths_truncated": len(paths) > limit,
    }


__all__ = [
    "MetadataAudit",
    "PersistedDoctorFile",
    "audit_source_metadata",
    "changed_source_path_diagnostic",
    "read_persisted_metadata",
]
