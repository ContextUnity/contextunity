"""Live local-MCP composition proof for linked worktree isolation and purge."""

from __future__ import annotations

import asyncio
import hashlib
import json
import os
import socket
import sqlite3
import subprocess
import sys
import time
from collections.abc import AsyncGenerator
from contextlib import asynccontextmanager
from dataclasses import asdict, is_dataclass
from pathlib import Path
from typing import Any, cast

import pytest
from fastmcp.client import Client, PythonStdioTransport

from contextunity.forge.workspace.exceptions import LocalEvidenceUnavailableError


def _run_git(root: Path, *args: str) -> None:
    subprocess.run(
        ["git", "-C", str(root), *args],
        check=True,
        capture_output=True,
        text=True,
    )


def _unused_port() -> int:
    with socket.socket() as listener:
        listener.bind(("127.0.0.1", 0))
        return int(listener.getsockname()[1])


def _seed_linked_worktrees(tmp_path: Path) -> tuple[Path, Path]:
    primary = tmp_path / "primary"
    linked = tmp_path / "linked"
    source = primary / "packages" / "core" / "marker.py"
    source.parent.mkdir(parents=True)
    source.write_text("def shared_marker() -> str:\n    return 'shared'\n", encoding="utf-8")
    _run_git(primary.parent, "init", "--quiet", str(primary))
    _run_git(primary, "config", "user.name", "ContextUnity test")
    _run_git(primary, "config", "user.email", "tests@example.invalid")
    _run_git(primary, "add", ".")
    _run_git(primary, "commit", "--quiet", "-m", "initial")
    _run_git(primary, "worktree", "add", "--detach", str(linked), "HEAD")
    (primary / "packages" / "core" / "marker.py").write_text(
        "def primary_marker() -> str:\n    return 'primary'\n", encoding="utf-8"
    )
    (linked / "packages" / "core" / "marker.py").write_text(
        "def linked_marker() -> str:\n    return 'linked'\n", encoding="utf-8"
    )
    for root, marker in ((primary, "primary-live-marker"), (linked, "linked-live-marker")):
        document = root / "docs" / "proof.md"
        document.parent.mkdir()
        document.write_text(f"# Composition proof\n\n{marker}\n", encoding="utf-8")
    return primary, linked


def _launcher_script(tmp_path: Path) -> Path:
    script = tmp_path / "local_mcp.py"
    script.write_text("from contextunity.cli.main import app\n\napp()\n", encoding="utf-8")
    return script


def test_configured_workspace_identity_rejects_symlink_alias(tmp_path: Path) -> None:
    """The production config resolver must not bind an alias to a trusted checkout."""
    from contextunity.core.exceptions import ConfigurationError

    from contextunity.forge.config import ForgeConfig
    from contextunity.forge.workspace.identity import resolve_workspace

    primary, _linked = _seed_linked_worktrees(tmp_path)
    alias = tmp_path / "primary-alias"
    alias.symlink_to(primary, target_is_directory=True)

    with pytest.raises(ConfigurationError, match="canonical.*symlinks"):
        resolve_workspace(
            ForgeConfig(
                monorepo_root=str(alias),
                workspace_root=str(tmp_path),
                local_evidence_cache_root=str(tmp_path / "workspace-cache"),
            ),
            cache_root=tmp_path / "workspace-cache",
        )


@pytest.mark.parametrize("table", ["files", "nodes", "edges"])
def test_snapshot_diff_rejects_deleted_persisted_semantic_rows(tmp_path: Path, table: str) -> None:
    """A clean SQLite image cannot hide a deleted Code Map semantic projection row."""
    from contextunity.forge.config import ForgeConfig
    from contextunity.forge.workspace import snapshot_diff
    from contextunity.forge.workspace.code_map import index_builder
    from contextunity.forge.workspace.identity import resolve_workspace

    primary, _linked = _seed_linked_worktrees(tmp_path)
    workspace = resolve_workspace(
        ForgeConfig(
            monorepo_root=str(primary),
            workspace_root=str(tmp_path),
            local_evidence_cache_root=str(tmp_path / "workspace-cache"),
        ),
        cache_root=tmp_path / "workspace-cache",
    )
    database = workspace.cache_dir / "code-map.sqlite"
    index_builder.build(workspace.root, database, force=True)
    assert snapshot_diff.snapshot_store(workspace)[0] is True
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

    with pytest.raises(LocalEvidenceUnavailableError):
        snapshot_diff.snapshot_store(workspace)


def test_snapshot_diff_rejects_correlated_inventory_deletion_with_original_corpus_hash(
    tmp_path: Path,
) -> None:
    """Removing every row for one source cannot forge a complete persisted snapshot."""
    from contextunity.forge.config import ForgeConfig
    from contextunity.forge.workspace import snapshot_diff
    from contextunity.forge.workspace.code_map import index_builder
    from contextunity.forge.workspace.identity import resolve_workspace

    primary, _linked = _seed_linked_worktrees(tmp_path)
    workspace = resolve_workspace(
        ForgeConfig(
            monorepo_root=str(primary),
            workspace_root=str(tmp_path),
            local_evidence_cache_root=str(tmp_path / "workspace-cache"),
        ),
        cache_root=tmp_path / "workspace-cache",
    )
    database = workspace.cache_dir / "code-map.sqlite"
    index_builder.build(workspace.root, database, force=True)
    assert snapshot_diff.snapshot_store(workspace)[0] is True
    with sqlite3.connect(database) as connection:
        original_corpus_hash = connection.execute(
            "SELECT value FROM metadata WHERE key='corpus_hash'"
        ).fetchone()
        selected = connection.execute("SELECT path FROM files ORDER BY path LIMIT 1").fetchone()
        assert selected is not None
        path = str(selected[0])
        connection.execute("DELETE FROM edges")
        connection.execute("DELETE FROM nodes")
        connection.execute("DELETE FROM errors")
        connection.execute("DELETE FROM resolution_coverage")
        connection.execute("DELETE FROM file_extractions WHERE path=?", (path,))
        connection.execute("DELETE FROM files WHERE path=?", (path,))
        connection.commit()
        assert connection.execute("PRAGMA quick_check").fetchone() == ("ok",)
        assert (
            connection.execute("SELECT value FROM metadata WHERE key='corpus_hash'").fetchone()
            == original_corpus_hash
        )

    with pytest.raises(LocalEvidenceUnavailableError):
        snapshot_diff.snapshot_store(workspace)


@pytest.mark.parametrize(
    "metadata_key",
    [
        "semantic_inventory_digest",
        "file_extraction_inventory_digest",
    ],
)
def test_snapshot_diff_rejects_missing_inventory_commitment(
    tmp_path: Path, metadata_key: str
) -> None:
    """Legacy snapshots without either immutable commitment are unavailable, never repaired."""
    from contextunity.forge.config import ForgeConfig
    from contextunity.forge.workspace import snapshot_diff
    from contextunity.forge.workspace.code_map import index_builder
    from contextunity.forge.workspace.identity import resolve_workspace

    primary, _linked = _seed_linked_worktrees(tmp_path)
    workspace = resolve_workspace(
        ForgeConfig(
            monorepo_root=str(primary),
            workspace_root=str(tmp_path),
            local_evidence_cache_root=str(tmp_path / "workspace-cache"),
        ),
        cache_root=tmp_path / "workspace-cache",
    )
    database = workspace.cache_dir / "code-map.sqlite"
    index_builder.build(workspace.root, database, force=True)
    with sqlite3.connect(database) as connection:
        connection.execute("DELETE FROM metadata WHERE key=?", (metadata_key,))
        connection.commit()

    with pytest.raises(LocalEvidenceUnavailableError):
        snapshot_diff.snapshot_store(workspace)


def test_linked_worktree_discovery_ignores_canonical_purge_tombstone(
    tmp_path: Path,
) -> None:
    """List/init/diff discovery does not treat a retained purge tombstone as a cache."""
    from contextunity.forge.config import ForgeConfig
    from contextunity.forge.workspace import identity

    primary, linked = _seed_linked_worktrees(tmp_path)
    cache_root = tmp_path / "workspace-cache"
    workspace = identity.resolve_workspace(
        ForgeConfig(
            monorepo_root=str(primary),
            workspace_root=str(tmp_path),
            local_evidence_cache_root=str(cache_root),
        ),
        cache_root=cache_root,
    )
    tombstone = workspace.cache_dir.parent / (
        f".{workspace.workspace_id}."
        f"{hashlib.sha256(workspace.instance_token.encode()).hexdigest()[:24]}.purging"
    )
    tombstone.mkdir(mode=0o700)

    discovered = identity.discover_workspaces(workspace, cache_root=cache_root)

    assert [(entry.root, entry.state) for entry in discovered] == [
        (linked, "uninitialized"),
        (primary, "active"),
    ]


@asynccontextmanager
async def _local_mcp(
    *,
    launcher: Path,
    root: Path,
    environment: dict[str, str],
) -> AsyncGenerator[Client[Any]]:
    async with Client(
        PythonStdioTransport(
            launcher,
            args=["local", "mcp"],
            python_cmd=sys.executable,
            cwd=str(root),
            env=environment,
            keep_alive=False,
        ),
        timeout=30,
    ) as client:
        yield client


def _payload(result: object) -> dict[str, object]:
    value = getattr(result, "data", None)
    root = getattr(value, "root", None)
    if root is not None:
        value = root
    model_dump = getattr(value, "model_dump", None)
    if callable(model_dump):
        value = model_dump()
    model_dict = getattr(value, "dict", None)
    if callable(model_dict):
        value = model_dict()
    if is_dataclass(value):
        value = asdict(cast(Any, value))
    assert isinstance(value, dict)
    return cast(dict[str, object], value)


async def _wait_for_job(client: Client[Any], job_id: str) -> dict[str, object]:
    deadline = time.monotonic() + 30
    while time.monotonic() < deadline:
        result = await client.call_tool("get_workspace_job_status", {"job_id": job_id})
        payload = _payload(result)
        state = payload.get("state")
        if state == "succeeded":
            return payload
        if state in {"failed", "cancelled", "superseded"}:
            pytest.fail(f"local MCP job {job_id} finished as {state}: {payload.get('error_code')}")
        await asyncio.sleep(0.1)
    pytest.fail(f"timed out waiting for local MCP job {job_id}")


async def _index_and_ingest(client: Client[Any]) -> None:
    code_map = await client.call_tool("code_map_build", {"force": True})
    code_map_payload = _payload(code_map)
    await _wait_for_job(client, str(code_map_payload["job_id"]))

    documentation = await client.call_tool("enqueue_doc_refresh", {"paths": ["docs/proof.md"]})
    documentation_payload = _payload(documentation)
    await _wait_for_job(client, str(documentation_payload["job_id"]))


async def _wait_for_lease_count(*, endpoint: str, runtime_base: Path, expected: int) -> None:
    from contextunity.cli.local.mcp_brain_runtime import runtime_state_path

    state_path = runtime_state_path(
        endpoint,
        runtime_dir=runtime_base / f"contextunity-{os.getuid()}",
    )
    deadline = time.monotonic() + 15
    while time.monotonic() < deadline:
        if state_path.is_file():
            state = json.loads(state_path.read_text(encoding="utf-8"))
            leases = state.get("leases")
            if isinstance(leases, dict):
                lease_records = cast(dict[str, object], leases)
                if len(lease_records) == expected:
                    return
        await asyncio.sleep(0.1)
    pytest.fail(f"managed Brain did not settle at {expected} live leases")


@pytest.mark.asyncio
async def test_linked_worktrees_share_brain_but_purge_only_orphan_scope(tmp_path: Path) -> None:
    """Run the production CLI, managed Brain, durable workers, and stdio MCP end to end."""
    primary, linked = _seed_linked_worktrees(tmp_path)
    brain_port = _unused_port()
    config = tmp_path / "contextunity.yml"
    runtime_base = tmp_path / "runtime"
    cache_root = tmp_path / "workspace-cache"
    config.write_text(
        "forge:\n"
        f"  mcp_brain_port: {brain_port}\n"
        f"  mcp_runtime_base_dir: {runtime_base}\n"
        f"  mcp_brain_sqlite_path: {tmp_path / 'brain.sqlite3'}\n"
        "  code_map_refresh_quiet_delay_ms: 0\n"
        "  code_map_refresh_max_delay_ms: 0\n"
        "  jobs_idle_poll_ms: 50\n",
        encoding="utf-8",
    )
    environment = os.environ | {
        "CU_CONTEXTUNITY_CONFIG_FILE": str(config),
        "FORGE_WORKSPACE_CACHE_ROOT": str(cache_root),
        "UV_CACHE_DIR": "/tmp/contextunity-uv-cache",
    }
    launcher = _launcher_script(tmp_path)

    async with _local_mcp(
        launcher=launcher, root=primary, environment=environment
    ) as primary_client:
        try:
            async with _local_mcp(
                launcher=launcher, root=linked, environment=environment
            ) as linked_client:
                await _wait_for_lease_count(
                    endpoint=f"127.0.0.1:{brain_port}", runtime_base=runtime_base, expected=2
                )
                initialized = await primary_client.call_tool(
                    "worktree", {"action": "init", "path": str(linked.resolve())}
                )
                initialized_payload = _payload(initialized)
                initialized_worktree = initialized_payload["worktree"]
                assert isinstance(initialized_worktree, dict)
                linked_workspace_id = cast(object, initialized_worktree["workspace_id"])
                assert isinstance(linked_workspace_id, str)

                await _index_and_ingest(primary_client)
                await _index_and_ingest(linked_client)

                primary_docs = await primary_client.call_tool(
                    "get_doc", {"source_path": "docs/proof.md"}
                )
                linked_docs = await linked_client.call_tool(
                    "get_doc", {"source_path": "docs/proof.md"}
                )
                assert "primary-live-marker" in str(_payload(primary_docs))
                assert "linked-live-marker" in str(_payload(linked_docs))

                listed = await primary_client.call_tool("worktree", {"action": "list"})
                listed_payload = _payload(listed)
                worktrees = listed_payload["worktrees"]
                assert isinstance(worktrees, list)
                worktree_records = cast(list[dict[str, object]], worktrees)
                primary_workspace_id = next(
                    item.get("workspace_id")
                    for item in worktree_records
                    if item["root"] == str(primary.resolve())
                )
                assert isinstance(primary_workspace_id, str)
                assert primary_workspace_id != linked_workspace_id

                diff = await primary_client.call_tool(
                    "worktree",
                    {
                        "action": "diff",
                        "workspace_id": primary_workspace_id,
                        "other_workspace_id": linked_workspace_id,
                    },
                )
                diff_payload = _payload(diff)
                base = diff_payload["base"]
                other = diff_payload["other"]
                nodes = diff_payload["nodes"]
                assert isinstance(base, dict)
                assert isinstance(other, dict)
                assert isinstance(nodes, dict)
                assert base["workspace_id"] == primary_workspace_id
                assert other["workspace_id"] == linked_workspace_id
                assert nodes["added_count"] > 0
                assert nodes["removed_count"] > 0

            await _wait_for_lease_count(
                endpoint=f"127.0.0.1:{brain_port}", runtime_base=runtime_base, expected=1
            )
            _run_git(primary, "worktree", "remove", "--force", str(linked))
            assert not linked.exists()

            purged = await primary_client.call_tool(
                "worktree", {"action": "purge", "workspace_id": linked_workspace_id}
            )
            purged_payload = _payload(purged)
            assert purged_payload["workspace_id"] == linked_workspace_id
            assert purged_payload["status"] == "purged"

            survivor_docs = await primary_client.call_tool(
                "get_doc", {"source_path": "docs/proof.md"}
            )
            survivor_search = await primary_client.call_tool(
                "search_docs", {"query": "linked-live-marker"}
            )
            survivor_index = await primary_client.call_tool(
                "code_map_query",
                {"operation": "query", "selector": "primary_marker", "refresh": "never"},
            )
            assert "primary-live-marker" in str(_payload(survivor_docs))
            assert "linked-live-marker" not in str(_payload(survivor_search))
            assert _payload(survivor_index)["result_available"] is True
            assert not (cache_root / "contextunity" / "workspaces" / linked_workspace_id).exists()
        finally:
            if linked.exists():
                _run_git(primary, "worktree", "remove", "--force", str(linked))
