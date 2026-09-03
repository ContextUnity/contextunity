"""Public worktree-list contracts for persisted snapshot reads."""

from __future__ import annotations

import hashlib
import json
import os
import shutil
import sqlite3
import subprocess
from collections.abc import Callable
from pathlib import Path

import pytest
from contextunity.core.types import is_json_dict, is_object_list
from support.workspace_mcp_fixtures import configure_workspace_environment

from contextunity.forge.workspace import service as workspace_public_service
from contextunity.forge.workspace.code_map.index_types import JsonObject, parse_json_object
from contextunity.forge.workspace.exceptions import LocalEvidenceUnavailableError
from contextunity.forge.workspace.worktree_contracts import (
    LocalWorkspace,
    SnapshotFingerprint,
    WorktreeInitResponse,
)

pytest_plugins = ("support.workspace_mcp_fixtures",)


@pytest.fixture(scope="module")
def prepared_snapshot_template(tmp_path_factory: pytest.TempPathFactory) -> tuple[Path, Path]:
    """Build one immutable Git and Code Map image for isolated public-list cases."""
    from contextunity.forge.workspace.code_map import index_builder

    root = tmp_path_factory.mktemp("prepared-snapshot") / "workspace"
    root.mkdir()
    source = root / "services/demo/graph.py"
    source.parent.mkdir(parents=True)
    source.write_text("def target() -> None:\n    pass\n", encoding="utf-8")
    subprocess.run(["git", "-C", str(root), "init", "--quiet"], check=True)
    subprocess.run(
        ["git", "-C", str(root), "config", "user.email", "tests@example.invalid"], check=True
    )
    subprocess.run(
        ["git", "-C", str(root), "config", "user.name", "ContextUnity tests"], check=True
    )
    subprocess.run(["git", "-C", str(root), "add", "."], check=True)
    subprocess.run(["git", "-C", str(root), "commit", "--quiet", "-m", "initial"], check=True)
    database = root.parent / "prepared-code-map.sqlite"
    index_builder.build(root, database, force=True)
    return root, database


def _prepared_snapshot_workspace(
    root: Path,
    monkeypatch: pytest.MonkeyPatch,
    prepared_snapshot_template: tuple[Path, Path],
) -> tuple[LocalWorkspace, Path]:
    """Copy the prepared image into an independent public workspace and cache."""
    template_root, template_database = prepared_snapshot_template
    shutil.copytree(template_root, root)
    configure_workspace_environment(root, monkeypatch)
    workspace = workspace_public_service.current_workspace()
    database = workspace.cache_dir / "code-map.sqlite"
    shutil.copy2(template_database, database)
    with sqlite3.connect(database) as connection:
        connection.execute("UPDATE metadata SET value=? WHERE key='root'", (str(workspace.root),))
        connection.commit()
    return workspace, database


def _bind_list(monkeypatch: pytest.MonkeyPatch, workspace: LocalWorkspace) -> None:
    """Assert the real public setup owns the cache used by list assertions."""
    del monkeypatch
    assert workspace.cache_dir.is_dir()


@pytest.mark.parametrize("table", ("files", "nodes", "edges"))
def test_public_worktree_list_rejects_deleted_persisted_semantic_rows(
    table: str,
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    prepared_snapshot_template: tuple[Path, Path],
) -> None:
    """A clean SQLite image cannot hide a deleted Code Map semantic projection row."""
    workspace, database = _prepared_snapshot_workspace(
        tmp_path / "workspace", monkeypatch, prepared_snapshot_template
    )
    with sqlite3.connect(database) as connection:
        if table == "files":
            connection.execute("DELETE FROM files WHERE path=(SELECT path FROM files LIMIT 1)")
        elif table == "nodes":
            connection.execute(
                "DELETE FROM nodes WHERE node_id=(SELECT node_id FROM nodes LIMIT 1)"
            )
        else:
            connection.execute("DELETE FROM edges WHERE id=(SELECT id FROM edges LIMIT 1)")
        connection.commit()
    _bind_list(monkeypatch, workspace)

    with pytest.raises(LocalEvidenceUnavailableError):
        workspace_public_service.worktree(action="list")


def test_public_worktree_list_rejects_correlated_inventory_deletion_with_original_corpus_hash(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    prepared_snapshot_template: tuple[Path, Path],
) -> None:
    """Deleting one source's correlated rows cannot forge a complete persisted snapshot."""
    workspace, database = _prepared_snapshot_workspace(
        tmp_path / "workspace", monkeypatch, prepared_snapshot_template
    )
    with sqlite3.connect(database) as connection:
        original_corpus_hash = connection.execute(
            "SELECT value FROM metadata WHERE key='corpus_hash'"
        ).fetchone()
        selected = connection.execute("SELECT path FROM files ORDER BY path LIMIT 1").fetchone()
        assert selected is not None
        path = str(selected[0])
        for table in ("edges", "nodes", "errors", "resolution_coverage"):
            connection.execute(f"DELETE FROM {table}")
        connection.execute("DELETE FROM file_extractions WHERE path=?", (path,))
        connection.execute("DELETE FROM files WHERE path=?", (path,))
        connection.commit()
        assert connection.execute("PRAGMA quick_check").fetchone() == ("ok",)
        assert (
            connection.execute("SELECT value FROM metadata WHERE key='corpus_hash'").fetchone()
            == original_corpus_hash
        )
    _bind_list(monkeypatch, workspace)

    with pytest.raises(LocalEvidenceUnavailableError):
        workspace_public_service.worktree(action="list")


@pytest.mark.parametrize(
    "metadata_key", ("semantic_inventory_digest", "file_extraction_inventory_digest")
)
def test_public_worktree_list_rejects_missing_inventory_commitment(
    metadata_key: str,
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    prepared_snapshot_template: tuple[Path, Path],
) -> None:
    """Snapshots missing either immutable inventory commitment are unavailable, never repaired."""
    workspace, database = _prepared_snapshot_workspace(
        tmp_path / "workspace", monkeypatch, prepared_snapshot_template
    )
    with sqlite3.connect(database) as connection:
        connection.execute("DELETE FROM metadata WHERE key=?", (metadata_key,))
        connection.commit()
    _bind_list(monkeypatch, workspace)

    with pytest.raises(LocalEvidenceUnavailableError):
        workspace_public_service.worktree(action="list")


def test_public_worktree_list_rejects_fifo_manifest_without_blocking(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    prepared_snapshot_template: tuple[Path, Path],
) -> None:
    """A FIFO manifest is rejected rather than opened by the public list endpoint."""
    from contextunity.core.exceptions import ConfigurationError

    workspace, _database = _prepared_snapshot_workspace(
        tmp_path / "workspace", monkeypatch, prepared_snapshot_template
    )
    manifest = workspace.cache_dir / "workspace-manifest.json"
    manifest.unlink()
    os.mkfifo(manifest)

    with pytest.raises(ConfigurationError):
        workspace_public_service.worktree(action="list")


def test_public_worktree_list_rejects_tampered_persisted_snapshot_before_materializing(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    prepared_snapshot_template: tuple[Path, Path],
) -> None:
    workspace, database = _prepared_snapshot_workspace(
        tmp_path / "workspace", monkeypatch, prepared_snapshot_template
    )
    with sqlite3.connect(database) as connection:
        connection.execute(
            "INSERT INTO files(path,digest,language,is_test,generated) VALUES(?,?,?,?,?)",
            ("tampered/extra.py", "a" * 64, "python", 0, 0),
        )
        connection.commit()
    _bind_list(monkeypatch, workspace)

    with pytest.raises(LocalEvidenceUnavailableError):
        workspace_public_service.worktree(action="list")


@pytest.mark.parametrize(
    "mutation",
    (
        "wrong_files_columns",
        "forged_edge_relations_table",
        "forged_edge_relations_view",
        "forged_nodes_name_index",
    ),
)
def test_public_worktree_list_rejects_forged_canonical_relation_layout(
    mutation: str,
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    prepared_snapshot_template: tuple[Path, Path],
) -> None:
    workspace, database = _prepared_snapshot_workspace(
        tmp_path / "workspace", monkeypatch, prepared_snapshot_template
    )
    with sqlite3.connect(database) as connection:
        if mutation == "wrong_files_columns":
            connection.execute("DROP TABLE files")
            connection.execute("CREATE TABLE files(path TEXT PRIMARY KEY, digest TEXT NOT NULL)")
        elif mutation == "forged_edge_relations_table":
            connection.execute("DROP VIEW edge_relations")
            connection.execute(
                "CREATE TABLE edge_relations(id INTEGER, src TEXT, dst TEXT, kind TEXT, path TEXT, "
                "line INTEGER, evidence TEXT, confidence TEXT, occurrence_count INTEGER)"
            )
        elif mutation == "forged_edge_relations_view":
            connection.execute("DROP VIEW edge_relations")
            connection.execute(
                "CREATE VIEW edge_relations AS SELECT edges.id, src.id AS src, dst.id AS dst, "
                "edges.kind, edges.path, edges.line, edges.evidence, edges.confidence, "
                "edges.occurrence_count FROM edges JOIN nodes AS src ON src.node_id = "
                "edges.src_node_id JOIN nodes AS dst ON dst.node_id = edges.dst_node_id WHERE 1 = 0"
            )
        else:
            connection.execute("DROP INDEX nodes_name")
            connection.execute("CREATE INDEX nodes_name ON nodes(qualname)")
        connection.commit()
    _bind_list(monkeypatch, workspace)

    with pytest.raises(LocalEvidenceUnavailableError):
        workspace_public_service.worktree(action="list")


def test_public_worktree_list_rejects_atomic_manifest_replacement(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    prepared_snapshot_template: tuple[Path, Path],
) -> None:
    from contextunity.forge.workspace import snapshot_compare

    workspace, _database = _prepared_snapshot_workspace(
        tmp_path / "workspace", monkeypatch, prepared_snapshot_template
    )
    manifest_path = workspace.cache_dir / "workspace-manifest.json"
    replacement, displaced = tmp_path / "replacement-manifest", tmp_path / "displaced-manifest"
    shutil.copy2(manifest_path, replacement)
    required_metadata = snapshot_compare.required_metadata
    replaced = [False]

    def replace_after_manifest_capture(
        connection: sqlite3.Connection,
        candidate: LocalWorkspace,
        *,
        check: Callable[[], None] | None = None,
    ) -> SnapshotFingerprint:
        result = required_metadata(connection, candidate, check=check)
        manifest_path.replace(displaced)
        replacement.replace(manifest_path)
        replaced[0] = True
        return result

    _bind_list(monkeypatch, workspace)
    monkeypatch.setattr(snapshot_compare, "required_metadata", replace_after_manifest_capture)
    try:
        with pytest.raises(LocalEvidenceUnavailableError, match="manifest was replaced"):
            workspace_public_service.worktree(action="list")
    finally:
        if replaced[0]:
            manifest_path.replace(replacement)
            displaced.replace(manifest_path)


def test_public_worktree_list_rejects_valid_format_forged_corpus_hash(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    prepared_snapshot_template: tuple[Path, Path],
) -> None:
    workspace, database = _prepared_snapshot_workspace(
        tmp_path / "workspace", monkeypatch, prepared_snapshot_template
    )
    with sqlite3.connect(database) as connection:
        connection.execute("UPDATE metadata SET value=? WHERE key='corpus_hash'", ("0" * 64,))
        connection.commit()
    _bind_list(monkeypatch, workspace)

    with pytest.raises(LocalEvidenceUnavailableError, match="snapshot is invalid"):
        workspace_public_service.worktree(action="list")


def test_public_worktree_list_rejects_orphan_database_replacement_before_return(
    isolated_git_worktrees: tuple[Path, Path], tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    from support.workspace_mcp_fixtures import initialize_persisted_worktree_snapshots

    from contextunity.forge.workspace import snapshot_compare

    primary, linked = isolated_git_worktrees
    for root in (primary, linked):
        source = root / "services/demo/graph.py"
        source.parent.mkdir(parents=True, exist_ok=True)
        source.write_text("def target() -> None:\n    pass\n", encoding="utf-8")
    snapshots = initialize_persisted_worktree_snapshots(primary, linked, monkeypatch)
    database = snapshots.other.cache_dir / "code-map.sqlite"
    replacement = tmp_path / "replacement.sqlite"
    shutil.copy2(database, replacement)
    required_metadata = snapshot_compare.required_metadata

    def replace_after_read(
        connection: sqlite3.Connection,
        candidate: LocalWorkspace,
        *,
        check: Callable[[], None] | None = None,
    ) -> SnapshotFingerprint:
        result = required_metadata(connection, candidate, check=check)
        if candidate.workspace_id == snapshots.other.workspace_id:
            replacement.replace(database)
        return result

    subprocess.run(
        ["git", "-C", str(primary), "worktree", "remove", "--force", str(linked)], check=True
    )
    monkeypatch.setattr(snapshot_compare, "required_metadata", replace_after_read)

    with pytest.raises(LocalEvidenceUnavailableError, match="snapshot was replaced during read"):
        workspace_public_service.worktree(action="list")


def test_public_worktree_list_rejects_node_search_projection_deletion(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    prepared_snapshot_template: tuple[Path, Path],
) -> None:
    workspace, database = _prepared_snapshot_workspace(
        tmp_path / "workspace", monkeypatch, prepared_snapshot_template
    )
    with sqlite3.connect(database) as connection:
        connection.execute("INSERT INTO node_search(node_search) VALUES('delete-all')")
        connection.commit()
    _bind_list(monkeypatch, workspace)

    with pytest.raises(LocalEvidenceUnavailableError, match="snapshot is invalid"):
        workspace_public_service.worktree(action="list")


@pytest.mark.parametrize("mutation", ("payload_identity", "classification", "payload_version"))
def test_public_worktree_list_rejects_correlated_malformed_payload_metadata(
    mutation: str,
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    prepared_snapshot_template: tuple[Path, Path],
) -> None:
    """Commitment recomputation cannot admit a malformed extraction row."""
    from contextunity.forge.workspace.code_map import index_inventory

    workspace, database = _prepared_snapshot_workspace(
        tmp_path / "workspace", monkeypatch, prepared_snapshot_template
    )
    with sqlite3.connect(database) as connection:
        metadata = dict(connection.execute("SELECT key, value FROM metadata"))
        row = connection.execute(
            "SELECT path, payload FROM file_extractions ORDER BY path LIMIT 1"
        ).fetchone()
        assert row is not None
        path, payload = str(row[0]), bytes(row[1])
        parsed = parse_json_object(payload.decode(encoding="utf-8"))
        if mutation == "payload_identity":
            parsed["path"] = "services/demo/forged.py"
        elif mutation == "classification":
            parsed["is_test"] = True
            nodes = parsed["nodes"]
            assert is_object_list(nodes)
            for node in nodes:
                assert is_json_dict(node)
                node["is_test"] = True
        else:
            connection.execute(
                "UPDATE file_extractions SET payload_version = 'forged' WHERE path = ?", (path,)
            )
        mutated = json.dumps(
            parsed, sort_keys=True, separators=(",", ":"), ensure_ascii=False
        ).encode()
        digest = hashlib.sha256(mutated).hexdigest()
        connection.execute(
            "UPDATE file_extractions SET payload = ?, payload_bytes = ?, payload_digest = ?, "
            "canonical_bytes = ?, canonical_digest = ? WHERE path = ?",
            (mutated, len(mutated), digest, len(mutated), digest, path),
        )
        forged = hashlib.sha256()
        counts: dict[str, int] = {}
        for name, statement in (
            ("files", "SELECT path, digest, language, is_test, generated FROM files ORDER BY path"),
            (
                "file_extractions",
                "SELECT path, source_digest, language, extraction_version, schema_version, "
                "tool_version, payload_format, payload_version, payload_digest, payload_bytes, "
                "canonical_digest, canonical_bytes FROM file_extractions ORDER BY path",
            ),
        ):
            forged.update(name.encode() + b"\0")
            count = 0
            for item in connection.execute(statement):
                count += 1
                forged.update(json.dumps(tuple(item), separators=(",", ":")).encode() + b"\0")
            counts[name] = count
        forged_inventory: JsonObject = {"counts": counts, "digest": forged.hexdigest()}
        commitment = index_inventory.publication_commitment(
            str(metadata["corpus_hash"]),
            str(metadata["worktree_fingerprint"]),
            index_inventory.persisted_semantic_inventory(connection),
            forged_inventory,
            index_inventory.search_projection_inventory(connection),
        )
        connection.executemany(
            "UPDATE metadata SET value = ? WHERE key = ?",
            (
                (
                    str(forged_inventory["digest"]),
                    index_inventory.FILE_EXTRACTION_INVENTORY_DIGEST_METADATA_KEY,
                ),
                (
                    json.dumps(counts, sort_keys=True, separators=(",", ":")),
                    index_inventory.FILE_EXTRACTION_INVENTORY_COUNTS_METADATA_KEY,
                ),
                (commitment, index_inventory.PUBLICATION_COMMITMENT_METADATA_KEY),
            ),
        )
        connection.commit()
        assert connection.execute("PRAGMA quick_check").fetchone() == ("ok",)
    _bind_list(monkeypatch, workspace)

    with pytest.raises(LocalEvidenceUnavailableError, match="snapshot is invalid"):
        workspace_public_service.worktree(action="list")


@pytest.mark.parametrize(
    "statement",
    (
        "DELETE FROM node_search_data",
        "DELETE FROM node_search_idx",
        "UPDATE node_search_config SET v='4' WHERE k='version'",
    ),
)
def test_public_worktree_list_rejects_fts_shadow_projection_mutation(
    statement: str,
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    prepared_snapshot_template: tuple[Path, Path],
) -> None:
    workspace, database = _prepared_snapshot_workspace(
        tmp_path / "workspace", monkeypatch, prepared_snapshot_template
    )
    with sqlite3.connect(database) as connection:
        connection.execute(statement)
        connection.commit()
    _bind_list(monkeypatch, workspace)

    with pytest.raises(LocalEvidenceUnavailableError, match="snapshot is invalid"):
        workspace_public_service.worktree(action="list")


@pytest.mark.parametrize(
    "statement", ("CREATE TABLE unexpected_snapshot_object(value TEXT)", "DROP TABLE node_search")
)
def test_public_worktree_list_rejects_unknown_or_missing_snapshot_schema_object(
    statement: str,
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    prepared_snapshot_template: tuple[Path, Path],
) -> None:
    workspace, database = _prepared_snapshot_workspace(
        tmp_path / "workspace", monkeypatch, prepared_snapshot_template
    )
    with sqlite3.connect(database) as connection:
        connection.execute(statement)
        connection.commit()
    _bind_list(monkeypatch, workspace)

    with pytest.raises(LocalEvidenceUnavailableError, match="snapshot is invalid"):
        workspace_public_service.worktree(action="list")


def test_public_worktree_projects_jobs_store_without_a_code_map_snapshot(
    isolated_git_worktrees: tuple[Path, Path],
) -> None:
    from contextunity.forge.workspace import service
    from contextunity.forge.workspace.worktree_contracts import WorktreeListResponse

    _primary, _linked = isolated_git_worktrees
    workspace = service.current_workspace()
    (workspace.cache_dir / "forge-jobs.sqlite3").write_bytes(b"jobs")

    response = service.worktree(action="list")
    assert isinstance(response, WorktreeListResponse)
    entry = next(item for item in response.worktrees if item.workspace_id == workspace.workspace_id)
    assert entry.jobs_store_present is True
    assert entry.code_map.present is False


def test_public_worktree_list_reads_reforged_fts_commitment_without_reconstruction(
    isolated_git_worktrees: tuple[Path, Path],
) -> None:
    from contextunity.forge.workspace import service
    from contextunity.forge.workspace.code_map import index_builder
    from contextunity.forge.workspace.worktree_contracts import WorktreeListResponse

    primary, _linked = isolated_git_worktrees
    source = primary / "services/demo/graph.py"
    source.parent.mkdir(parents=True, exist_ok=True)
    source.write_text("def target() -> None:\n    pass\n", encoding="utf-8")
    workspace = service.current_workspace()
    database = workspace.cache_dir / "code-map.sqlite"
    index_builder.build(workspace.root, database, force=True)
    with sqlite3.connect(database) as connection:
        connection.execute("INSERT INTO node_search(node_search) VALUES('delete-all')")
        values = dict(connection.execute("SELECT key, value FROM metadata"))
        search = index_builder.search_projection_inventory(connection)
        commitment = index_builder.publication_commitment(
            str(values["corpus_hash"]),
            str(values["worktree_fingerprint"]),
            index_builder.persisted_semantic_inventory(connection),
            index_builder.file_extraction_inventory(connection),
            search,
        )
        connection.executemany(
            "UPDATE metadata SET value=? WHERE key=?",
            (
                (str(search["digest"]), index_builder.SEARCH_PROJECTION_DIGEST_METADATA_KEY),
                (str(search["count"]), index_builder.SEARCH_PROJECTION_COUNT_METADATA_KEY),
                (commitment, index_builder.PUBLICATION_COMMITMENT_METADATA_KEY),
            ),
        )
        connection.commit()
        assert index_builder.persisted_inventory_metadata_valid(connection)
    response = service.worktree(action="list")
    assert isinstance(response, WorktreeListResponse)
    assert next(
        item for item in response.worktrees if item.workspace_id == workspace.workspace_id
    ).code_map.present


def test_public_worktree_list_projects_persisted_snapshot_after_source_drift(
    isolated_git_worktrees: tuple[Path, Path], monkeypatch: pytest.MonkeyPatch
) -> None:
    from contextunity.forge.workspace import service
    from contextunity.forge.workspace.code_map import index_builder
    from contextunity.forge.workspace.worktree_contracts import WorktreeListResponse

    primary, linked = isolated_git_worktrees
    for root, value in ((primary, "base"), (linked, "other")):
        source = root / "services/demo/graph.py"
        source.parent.mkdir(parents=True, exist_ok=True)
        source.write_text(f"def target() -> str:\n    return '{value}'\n", encoding="utf-8")
    base_initialized = service.worktree(action="init")
    other_initialized = service.worktree(action="init", path=str(linked))
    assert isinstance(base_initialized, WorktreeInitResponse)
    assert isinstance(other_initialized, WorktreeInitResponse)
    for root in (primary, linked):
        workspace = service.current_workspace()
        index_builder.build(workspace.root, workspace.cache_dir / "code-map.sqlite", force=True)
        if root == primary:
            from support.workspace_mcp_fixtures import configure_workspace_environment

            configure_workspace_environment(linked, monkeypatch)
    from support.workspace_mcp_fixtures import configure_workspace_environment

    configure_workspace_environment(primary, monkeypatch)
    for root, value in ((primary, "base drift"), (linked, "other drift")):
        (root / "services/demo/graph.py").write_text(
            f"def target() -> str:\n    return '{value}'\n", encoding="utf-8"
        )
    active = service.worktree(action="list")
    assert isinstance(active, WorktreeListResponse)
    active_entries = {item.workspace_id: item for item in active.worktrees}
    assert all(item.code_map.present for item in active_entries.values())
    subprocess.run(
        ["git", "-C", str(primary), "worktree", "remove", "--force", str(linked)], check=True
    )
    orphaned = service.worktree(action="list")
    assert isinstance(orphaned, WorktreeListResponse)
    orphaned_entries = {item.workspace_id: item for item in orphaned.worktrees}
    assert orphaned_entries[base_initialized.worktree.workspace_id].state == "active"
    assert orphaned_entries[other_initialized.worktree.workspace_id].state == "orphaned"
    assert (
        orphaned_entries[base_initialized.worktree.workspace_id].code_map
        == active_entries[base_initialized.worktree.workspace_id].code_map
    )
    assert (
        orphaned_entries[other_initialized.worktree.workspace_id].code_map
        == active_entries[other_initialized.worktree.workspace_id].code_map
    )


def test_public_worktree_list_rejects_active_instance_drift_but_keeps_orphan_readable(
    isolated_git_worktrees: tuple[Path, Path], monkeypatch: pytest.MonkeyPatch
) -> None:
    from support.workspace_mcp_fixtures import initialize_persisted_worktree_snapshots

    from contextunity.forge.workspace.worktree_contracts import WorktreeListResponse

    primary, linked = isolated_git_worktrees
    for root in (primary, linked):
        source = root / "services/demo/graph.py"
        source.parent.mkdir(parents=True, exist_ok=True)
        source.write_text("def target() -> None:\n    pass\n", encoding="utf-8")
    snapshots = initialize_persisted_worktree_snapshots(primary, linked, monkeypatch)
    subprocess.run(
        ["git", "-C", str(primary), "worktree", "remove", "--force", str(linked)], check=True
    )
    from contextunity.forge.workspace import service

    response = service.worktree(action="list")
    assert isinstance(response, WorktreeListResponse)
    orphan = next(
        item for item in response.worktrees if item.workspace_id == snapshots.other_workspace_id
    )
    assert orphan.state == "orphaned"
    assert orphan.code_map.present is True


def test_public_worktree_list_rejects_active_instance_drift_after_descriptor_read(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    prepared_snapshot_template: tuple[Path, Path],
) -> None:
    from contextunity.forge.workspace import snapshot_compare

    workspace, _database = _prepared_snapshot_workspace(
        tmp_path / "workspace", monkeypatch, prepared_snapshot_template
    )
    replacement, displaced = tmp_path / "replacement-root", tmp_path / "displaced-root"
    shutil.copytree(workspace.root, replacement)
    required_metadata = snapshot_compare.required_metadata
    replaced = [False]

    def drift_after_descriptor_read(
        connection: sqlite3.Connection,
        candidate: LocalWorkspace,
        *,
        check: Callable[[], None] | None = None,
    ) -> SnapshotFingerprint:
        result = required_metadata(connection, candidate, check=check)
        workspace.root.replace(displaced)
        replacement.replace(workspace.root)
        replaced[0] = True
        return result

    monkeypatch.setattr(snapshot_compare, "required_metadata", drift_after_descriptor_read)
    _bind_list(monkeypatch, workspace)
    try:
        with pytest.raises(LocalEvidenceUnavailableError, match="workspace was replaced"):
            workspace_public_service.worktree(action="list")
    finally:
        if replaced[0]:
            workspace.root.replace(replacement)
            displaced.replace(workspace.root)


def test_public_worktree_list_rejects_atomic_database_replacement_after_descriptor_read(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    prepared_snapshot_template: tuple[Path, Path],
) -> None:
    from contextunity.forge.workspace import snapshot_compare

    workspace, database = _prepared_snapshot_workspace(
        tmp_path / "workspace", monkeypatch, prepared_snapshot_template
    )
    replacement = database.with_name("replacement.sqlite")
    with sqlite3.connect(replacement) as connection:
        connection.execute("CREATE TABLE replacement(value TEXT)")
    required_metadata = snapshot_compare.required_metadata

    def replace_after_descriptor_read(
        connection: sqlite3.Connection,
        candidate: LocalWorkspace,
        *,
        check: Callable[[], None] | None = None,
    ) -> SnapshotFingerprint:
        result = required_metadata(connection, candidate, check=check)
        replacement.replace(database)
        return result

    monkeypatch.setattr(snapshot_compare, "required_metadata", replace_after_descriptor_read)
    _bind_list(monkeypatch, workspace)
    with pytest.raises(LocalEvidenceUnavailableError, match="was replaced during read"):
        workspace_public_service.worktree(action="list")
