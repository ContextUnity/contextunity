"""Public persisted-snapshot diff contracts."""

from __future__ import annotations

import os
import shutil
import sqlite3
from collections.abc import Callable
from dataclasses import replace
from pathlib import Path

import pytest
from support.workspace_mcp_fixtures import (
    PersistedWorktreeSnapshots,
    initialize_persisted_worktree_snapshots,
)

from contextunity.forge.workspace import service
from contextunity.forge.workspace.exceptions import LocalEvidenceUnavailableError
from contextunity.forge.workspace.worktree_contracts import (
    LocalWorkspace,
    SnapshotFingerprint,
    WorktreeDiffResponse,
    WorktreeRequest,
)

pytest_plugins = ("support.workspace_mcp_fixtures",)


def _write_graph(root: Path, value: str) -> None:
    source = root / "services/demo/graph.py"
    source.parent.mkdir(parents=True, exist_ok=True)
    source.write_text(f"def target() -> str:\n    return '{value}'\n", encoding="utf-8")


def _snapshots(
    isolated_git_worktrees: tuple[Path, Path], monkeypatch: pytest.MonkeyPatch
) -> tuple[Path, Path, PersistedWorktreeSnapshots]:
    primary, linked = isolated_git_worktrees
    _write_graph(primary, "base")
    _write_graph(linked, "other")
    return primary, linked, initialize_persisted_worktree_snapshots(primary, linked, monkeypatch)


def _diff(workspace_ids: tuple[str, str]) -> WorktreeDiffResponse:
    response = service.worktree(
        action="diff", workspace_id=workspace_ids[0], other_workspace_id=workspace_ids[1]
    )
    assert isinstance(response, WorktreeDiffResponse)
    return response


def test_public_worktree_diff_rejects_corrupt_persisted_snapshots(
    isolated_git_worktrees: tuple[Path, Path], monkeypatch: pytest.MonkeyPatch
) -> None:
    """Reject missing metadata, symlink, and FIFO snapshot databases via public diff."""
    _primary, _linked, snapshots = _snapshots(isolated_git_worktrees, monkeypatch)
    database = snapshots.other.cache_dir / "code-map.sqlite"
    ids = (snapshots.base_workspace_id, snapshots.other_workspace_id)
    with sqlite3.connect(database) as connection:
        connection.execute("DELETE FROM metadata WHERE key = 'root'")
        connection.commit()
    with pytest.raises(LocalEvidenceUnavailableError):
        _diff(ids)
    from contextunity.forge.workspace.code_map import index_builder

    index_builder.build(snapshots.other.root, database, force=True)
    database.unlink()
    database.symlink_to(snapshots.base.cache_dir / "code-map.sqlite")
    with pytest.raises(LocalEvidenceUnavailableError):
        _diff(ids)
    database.unlink()
    os.mkfifo(database)
    with pytest.raises(LocalEvidenceUnavailableError):
        _diff(ids)


@pytest.mark.parametrize("limit", (True, "1"))
def test_worktree_request_rejects_non_integer_limit(limit: object) -> None:
    from pydantic import ValidationError

    with pytest.raises(ValidationError):
        WorktreeRequest.model_validate(
            {
                "action": "diff",
                "workspace_id": "0" * 24,
                "other_workspace_id": "1" * 24,
                "limit": limit,
            }
        )


def test_public_worktree_diff_rejects_cache_directory_replacement_after_manifest_read(
    isolated_git_worktrees: tuple[Path, Path], tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    from contextunity.forge.workspace import snapshot_compare

    _primary, _linked, snapshots = _snapshots(isolated_git_worktrees, monkeypatch)
    replacement, displaced = tmp_path / "replacement-cache", tmp_path / "displaced-cache"
    shutil.copytree(snapshots.other.cache_dir, replacement)
    required_metadata = snapshot_compare.required_metadata
    replaced = [False]

    def replace_after_manifest(
        connection: sqlite3.Connection,
        candidate: LocalWorkspace,
        *,
        check: Callable[[], None] | None = None,
    ) -> SnapshotFingerprint:
        result = required_metadata(connection, candidate, check=check)
        if candidate == snapshots.other:
            snapshots.other.cache_dir.replace(displaced)
            replacement.replace(snapshots.other.cache_dir)
            replaced[0] = True
        return result

    monkeypatch.setattr(snapshot_compare, "required_metadata", replace_after_manifest)
    try:
        with pytest.raises(LocalEvidenceUnavailableError, match="cache directory was replaced"):
            _diff((snapshots.base_workspace_id, snapshots.other_workspace_id))
    finally:
        if replaced[0]:
            snapshots.other.cache_dir.replace(replacement)
            displaced.replace(snapshots.other.cache_dir)


def test_public_worktree_diff_rejects_cache_directory_replacement_before_database_read(
    isolated_git_worktrees: tuple[Path, Path], tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """A replaced cache is rejected at the real database-open race seam."""
    from contextunity.forge.workspace import snapshot_compare

    _primary, _linked, snapshots = _snapshots(isolated_git_worktrees, monkeypatch)
    replacement, displaced = tmp_path / "replacement-cache", tmp_path / "displaced-cache"
    shutil.copytree(snapshots.other.cache_dir, replacement)
    required_metadata = snapshot_compare.required_metadata
    replaced = [False]

    def replace_before_database_validation(
        connection: sqlite3.Connection,
        candidate: LocalWorkspace,
        *,
        check: Callable[[], None] | None = None,
    ) -> SnapshotFingerprint:
        result = required_metadata(connection, candidate, check=check)
        if candidate == snapshots.other:
            snapshots.other.cache_dir.replace(displaced)
            replacement.replace(snapshots.other.cache_dir)
            replaced[0] = True
        return result

    monkeypatch.setattr(snapshot_compare, "required_metadata", replace_before_database_validation)
    try:
        with pytest.raises(LocalEvidenceUnavailableError, match="cache directory was replaced"):
            _diff((snapshots.base_workspace_id, snapshots.other_workspace_id))
    finally:
        if replaced[0]:
            snapshots.other.cache_dir.replace(replacement)
            displaced.replace(snapshots.other.cache_dir)


def test_public_worktree_diff_rejects_valid_format_forged_worktree_fingerprint(
    isolated_git_worktrees: tuple[Path, Path], monkeypatch: pytest.MonkeyPatch
) -> None:
    _primary, _linked, snapshots = _snapshots(isolated_git_worktrees, monkeypatch)
    with sqlite3.connect(snapshots.other.cache_dir / "code-map.sqlite") as connection:
        connection.execute(
            "UPDATE metadata SET value=? WHERE key='worktree_fingerprint'", ("f" * 64,)
        )
        connection.commit()
    with pytest.raises(LocalEvidenceUnavailableError, match="snapshot is invalid"):
        _diff((snapshots.base_workspace_id, snapshots.other_workspace_id))


def test_public_worktree_diff_rechecks_base_database_after_other_snapshot_read(
    isolated_git_worktrees: tuple[Path, Path], tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    from contextunity.forge.workspace import snapshot_compare

    _primary, _linked, snapshots = _snapshots(isolated_git_worktrees, monkeypatch)
    database = snapshots.base.cache_dir / "code-map.sqlite"
    replacement = tmp_path / "replacement.sqlite"
    shutil.copy2(database, replacement)
    required_metadata = snapshot_compare.required_metadata

    def replace_base_after_other(
        connection: sqlite3.Connection,
        candidate: LocalWorkspace,
        *,
        check: Callable[[], None] | None = None,
    ) -> SnapshotFingerprint:
        result = required_metadata(connection, candidate, check=check)
        if candidate == snapshots.other:
            replacement.replace(database)
        return result

    monkeypatch.setattr(snapshot_compare, "required_metadata", replace_base_after_other)
    with pytest.raises(LocalEvidenceUnavailableError, match="storage identity changed"):
        _diff((snapshots.base_workspace_id, snapshots.other_workspace_id))


@pytest.mark.parametrize("action", ("list", "diff"))
def test_public_worktree_rejects_payload_blob_mutation(
    action: str, isolated_git_worktrees: tuple[Path, Path], monkeypatch: pytest.MonkeyPatch
) -> None:
    _primary, _linked, snapshots = _snapshots(isolated_git_worktrees, monkeypatch)
    database = snapshots.other.cache_dir / "code-map.sqlite"
    with sqlite3.connect(database) as connection:
        row = connection.execute("SELECT rowid, payload FROM file_extractions LIMIT 1").fetchone()
        assert row is not None
        rowid, payload = row
        assert isinstance(rowid, int) and isinstance(payload, bytes) and payload
        connection.execute(
            "UPDATE file_extractions SET payload=? WHERE rowid=?",
            (bytes([payload[0] ^ 1]) + payload[1:], rowid),
        )
        connection.commit()
    with pytest.raises(LocalEvidenceUnavailableError, match="snapshot is invalid"):
        if action == "list":
            service.worktree(action="list")
        else:
            _diff((snapshots.base_workspace_id, snapshots.other_workspace_id))


def test_public_worktree_diff_rechecks_base_after_other_snapshot_read(
    isolated_git_worktrees: tuple[Path, Path], tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    from contextunity.forge.workspace import snapshot_compare

    primary, _linked, snapshots = _snapshots(isolated_git_worktrees, monkeypatch)
    replacement, displaced = tmp_path / "replacement-root", tmp_path / "displaced-root"
    shutil.copytree(primary, replacement)
    required_metadata = snapshot_compare.required_metadata
    replaced = [False]

    def drift_base_after_other(
        connection: sqlite3.Connection,
        candidate: LocalWorkspace,
        *,
        check: Callable[[], None] | None = None,
    ) -> SnapshotFingerprint:
        result = required_metadata(connection, candidate, check=check)
        if candidate == snapshots.other:
            primary.replace(displaced)
            replacement.replace(primary)
            replaced[0] = True
        return result

    monkeypatch.setattr(snapshot_compare, "required_metadata", drift_base_after_other)
    try:
        with pytest.raises(LocalEvidenceUnavailableError, match="workspace was replaced"):
            _diff((snapshots.base_workspace_id, snapshots.other_workspace_id))
    finally:
        if replaced[0]:
            primary.replace(replacement)
            displaced.replace(primary)


def test_public_worktree_diff_uses_persisted_snapshots_after_source_drift(
    isolated_git_worktrees: tuple[Path, Path], monkeypatch: pytest.MonkeyPatch
) -> None:
    primary, linked, snapshots = _snapshots(isolated_git_worktrees, monkeypatch)
    _write_graph(primary, "base drift")
    _write_graph(linked, "other drift")
    response = _diff((snapshots.base_workspace_id, snapshots.other_workspace_id))
    assert response.base.workspace_id == snapshots.base.workspace_id
    assert response.other.workspace_id == snapshots.other.workspace_id
    assert response.files.changed == ["services/demo/graph.py"]


def test_snapshot_compare_bounds_are_deterministic() -> None:
    """Lower-level compare coverage owns byte budget and ordering, not the public tool claim."""
    from contextunity.forge.workspace.snapshot_compare import (
        MAX_SNAPSHOT_DIFF_RESPONSE_BYTES,
        MAX_SNAPSHOT_IDENTITY_BYTES,
        compare_snapshot_contents,
    )
    from contextunity.forge.workspace.snapshot_reader import ManifestBinding, Snapshot

    root = Path("/tmp")
    base = Snapshot(
        workspace=LocalWorkspace(
            root=root, workspace_root=root, cache_dir=root, workspace_id="0" * 24
        ),
        cache_identity=(0, 0),
        manifest=ManifestBinding(identity=(0, 0), encoded=b""),
        database_identity=(0, 0),
        fingerprint=SnapshotFingerprint(
            workspace_id="0" * 24, corpus_hash="a" * 64, index_version="0" * 12
        ),
        files={},
        nodes=frozenset(),
        edges=frozenset(),
    )
    responses: list[WorktreeDiffResponse] = []
    for order in (range(100), reversed(range(100))):
        other = replace(
            base,
            fingerprint=SnapshotFingerprint(
                workspace_id="1" * 24, corpus_hash="b" * 64, index_version="0" * 12
            ),
            nodes=frozenset(f"node-{index:03d}-{'x' * 1_000}" for index in order),
        )
        responses.append(compare_snapshot_contents(base, other, limit=100))
    response = responses[0]
    assert response.nodes.added_count == 100
    assert response.nodes.added == sorted(response.nodes.added)
    assert response == responses[1]
    assert response.truncated is True
    assert len(response.model_dump_json().encode()) <= MAX_SNAPSHOT_DIFF_RESPONSE_BYTES
    oversized = replace(base, nodes=frozenset({"x" * (MAX_SNAPSHOT_IDENTITY_BYTES + 1)}))
    with pytest.raises(LocalEvidenceUnavailableError, match="identity exceeds"):
        compare_snapshot_contents(base, oversized, limit=1)
