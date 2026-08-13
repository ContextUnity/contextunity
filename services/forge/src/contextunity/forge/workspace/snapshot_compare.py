"""Bounded, deterministic comparison of persisted Code Map snapshots."""

from __future__ import annotations

import os
import sqlite3
from collections.abc import Callable, Set
from pathlib import PurePosixPath

from contextunity.forge.workspace.code_map.index_cache import (
    MAX_EDGES,
    MAX_NODES,
)
from contextunity.forge.workspace.contracts import (
    SnapshotDiffSummary,
    WorktreeDiffResponse,
)
from contextunity.forge.workspace.identity import LocalWorkspace, workspace_instance_is_current
from contextunity.forge.workspace.snapshot_reader import (
    MAX_FILES,
    Snapshot,
    cache_directory_identity_matches,
    database_identity_matches,
    identity,
    manifest_binding_matches,
    open_read_only_database,
    required_metadata,
    unavailable,
)

_SNAPSHOT_FILES_QUERY = "SELECT path, digest FROM files ORDER BY path LIMIT ?"
MAX_SNAPSHOT_IDENTITY_BYTES = 4 * 1024
MAX_SNAPSHOT_DIFF_RESPONSE_BYTES = 64 * 1024


def _check_remaining(check: Callable[[], None] | None) -> None:
    if check is not None:
        check()


def _progress(check: Callable[[], None] | None) -> int:
    try:
        _check_remaining(check)
    except BaseException:
        return 1
    return 0


def _identity_within_bound(value: str) -> bool:
    return len(value.encode("utf-8")) <= MAX_SNAPSHOT_IDENTITY_BYTES


def _read_snapshot_items(
    connection: sqlite3.Connection, *, check: Callable[[], None] | None = None
) -> tuple[dict[str, str], frozenset[str], frozenset[str]]:
    files: dict[str, str] = {}
    for row_count, row in enumerate(
        connection.execute(_SNAPSHOT_FILES_QUERY, (MAX_FILES + 1,)), start=1
    ):
        _check_remaining(check)
        if row_count > MAX_FILES:
            raise unavailable("Persisted Code Map snapshot exceeds its item bound")
        if len(row) != 2:
            raise unavailable("Persisted Code Map snapshot has an invalid file identity")
        path, digest = row
        if not isinstance(path, str) or not isinstance(digest, str):
            raise unavailable("Persisted Code Map snapshot has an invalid file identity")
        relative = PurePosixPath(path)
        if (
            not path
            or "\0" in path
            or len(digest) != 64
            or any(character not in "0123456789abcdef" for character in digest)
            or relative.is_absolute()
            or ".." in relative.parts
            or not _identity_within_bound(path)
            or path in files
        ):
            raise unavailable("Persisted Code Map snapshot has an invalid file identity")
        files[path] = digest
    nodes: set[str] = set()
    for row_count, row in enumerate(
        connection.execute("SELECT id FROM nodes ORDER BY id LIMIT ?", (MAX_NODES + 1,)), start=1
    ):
        _check_remaining(check)
        if row_count > MAX_NODES:
            raise unavailable("Persisted Code Map snapshot exceeds its item bound")
        if (
            len(row) != 1
            or not isinstance(row[0], str)
            or not row[0]
            or "\0" in row[0]
            or not _identity_within_bound(row[0])
            or row[0] in nodes
        ):
            raise unavailable("Persisted Code Map snapshot has an invalid node identity")
        nodes.add(row[0])
    edges: set[str] = set()
    for row_count, row in enumerate(
        connection.execute(
            "SELECT src, dst, kind FROM edge_relations ORDER BY src, dst, kind LIMIT ?",
            (MAX_EDGES + 1,),
        ),
        start=1,
    ):
        _check_remaining(check)
        if row_count > MAX_EDGES:
            raise unavailable("Persisted Code Map snapshot exceeds its item bound")
        edge = (
            "\0".join(row)
            if len(row) == 3 and all(isinstance(value, str) for value in row)
            else ""
        )
        if (
            len(row) != 3
            or not all(isinstance(value, str) and value and "\0" not in value for value in row)
            or not _identity_within_bound(edge)
            or edge in edges
        ):
            raise unavailable("Persisted Code Map snapshot has an invalid edge identity")
        edges.add(edge)
    return files, frozenset(nodes), frozenset(edges)


def read_snapshot(
    workspace: LocalWorkspace,
    *,
    require_current: bool,
    check: Callable[[], None] | None = None,
) -> Snapshot:
    if require_current and not workspace_instance_is_current(workspace):
        raise unavailable("Active Code Map snapshot workspace was replaced")
    directory, descriptor, connection, manifest = open_read_only_database(workspace)
    connection.set_progress_handler(lambda: _progress(check), 1_000)
    try:
        _check_remaining(check)
        fingerprint = required_metadata(connection, workspace, check=check)
        files, nodes, edges = _read_snapshot_items(connection, check=check)
        _check_remaining(check)
        if require_current and not workspace_instance_is_current(workspace):
            raise unavailable("Active Code Map snapshot workspace was replaced")
        if not cache_directory_identity_matches(workspace, directory):
            raise unavailable("Persisted Code Map cache directory was replaced during read")
        if not manifest_binding_matches(directory, manifest):
            raise unavailable("Persisted Code Map manifest was replaced during read")
        if not database_identity_matches(directory, descriptor):
            raise unavailable("Persisted Code Map snapshot was replaced during read")
        return Snapshot(
            workspace=workspace,
            cache_identity=identity(os.fstat(directory)),
            manifest=manifest,
            database_identity=identity(os.fstat(descriptor)),
            fingerprint=fingerprint,
            files=files,
            nodes=nodes,
            edges=edges,
        )
    except sqlite3.Error as error:
        _check_remaining(check)
        raise unavailable("Persisted Code Map snapshot query failed", error)
    finally:
        connection.set_progress_handler(None, 0)
        connection.close()
        os.close(descriptor)
        os.close(directory)


def _summary(
    added: Set[str],
    removed: Set[str],
    changed: Set[str],
    limit: int,
    *,
    check: Callable[[], None] | None = None,
) -> tuple[SnapshotDiffSummary, tuple[tuple[str, tuple[str, ...]], ...], bool]:
    _check_remaining(check)
    ordered_added, ordered_removed, ordered_changed = (
        tuple(sorted(values)) for values in (added, removed, changed)
    )
    for value in (*ordered_added, *ordered_removed, *ordered_changed):
        if not _identity_within_bound(value):
            raise unavailable("Persisted Code Map snapshot identity exceeds its byte bound")
    return (
        SnapshotDiffSummary(
            added_count=len(ordered_added),
            removed_count=len(ordered_removed),
            changed_count=len(ordered_changed),
            added=[],
            removed=[],
            changed=[],
        ),
        (
            ("added", ordered_added[:limit]),
            ("removed", ordered_removed[:limit]),
            ("changed", ordered_changed[:limit]),
        ),
        any(len(values) > limit for values in (ordered_added, ordered_removed, ordered_changed)),
    )


def _response(
    base: Snapshot,
    other: Snapshot,
    summaries: tuple[SnapshotDiffSummary, ...],
    *,
    truncated: bool,
) -> WorktreeDiffResponse:
    return WorktreeDiffResponse(
        base=base.fingerprint,
        other=other.fingerprint,
        files=summaries[0],
        nodes=summaries[1],
        edges=summaries[2],
        truncated=truncated,
    )


def _append_identity(summary: SnapshotDiffSummary, field: str, value: str) -> SnapshotDiffSummary:
    values = getattr(summary, field)
    return summary.model_copy(update={field: [*values, value]})


def compare_snapshot_contents(
    base: Snapshot,
    other: Snapshot,
    *,
    limit: int,
    check: Callable[[], None] | None = None,
) -> WorktreeDiffResponse:
    if base.fingerprint.index_version != other.fingerprint.index_version:
        raise unavailable("Persisted Code Map snapshots are incompatible")
    base_paths = set(base.files)
    other_paths = set(other.files)
    changed_paths: set[str] = set()
    for path in base_paths & other_paths:
        _check_remaining(check)
        if base.files[path] != other.files[path]:
            changed_paths.add(path)
    files, file_candidates, files_truncated = _summary(
        other_paths - base_paths, base_paths - other_paths, changed_paths, limit, check=check
    )
    nodes, node_candidates, nodes_truncated = _summary(
        other.nodes - base.nodes, base.nodes - other.nodes, set(), limit, check=check
    )
    edges, edge_candidates, edges_truncated = _summary(
        other.edges - base.edges, base.edges - other.edges, set(), limit, check=check
    )
    summaries = (files, nodes, edges)
    response = _response(base, other, summaries, truncated=True)
    budget_exhausted = False
    for index, candidates in enumerate((file_candidates, node_candidates, edge_candidates)):
        for field, values in candidates:
            for value in values:
                _check_remaining(check)
                if budget_exhausted:
                    break
                candidate_summaries = list(summaries)
                candidate_summaries[index] = _append_identity(summaries[index], field, value)
                candidate = _response(base, other, tuple(candidate_summaries), truncated=True)
                if (
                    len(candidate.model_dump_json().encode("utf-8"))
                    > MAX_SNAPSHOT_DIFF_RESPONSE_BYTES
                ):
                    budget_exhausted = True
                    break
                summaries = tuple(candidate_summaries)
                response = candidate
    return response.model_copy(
        update={
            "truncated": files_truncated or nodes_truncated or edges_truncated or budget_exhausted
        }
    )
