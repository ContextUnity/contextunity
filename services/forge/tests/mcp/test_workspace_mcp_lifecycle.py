"""Behavioral tests for stdio worktree lifecycle responses."""

from __future__ import annotations

import os
import sys
from pathlib import Path

import pytest
from contextunity.core.narrowing import as_str, object_attr
from contextunity.core.types import is_object_list
from fastmcp.client import Client, PythonStdioTransport
from pydantic import TypeAdapter
from support.canonical_git import CanonicalGit
from support.workspace_mcp_fixtures import (
    build_code_map_for_test,
    create_linked_worktree,
    workspace_config,
)

pytest_plugins = ("support.workspace_mcp_fixtures",)


@pytest.mark.asyncio
async def test_stdio_worktree_initializes_linked_snapshot_and_diffs_persisted_maps(
    workspace: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """The public stdio union carries one real linked-worktree lifecycle end to end."""
    from contextunity.forge.workspace import identity
    from contextunity.forge.workspace import service as tools
    from contextunity.forge.workspace.code_map import index_builder
    from contextunity.forge.workspace.worktree_contracts import (
        WorktreeDiffResponse,
        WorktreeInitResponse,
        WorktreeListResponse,
        WorktreeResponse,
    )

    source = workspace / "packages" / "core" / "example.py"
    source.parent.mkdir(parents=True)
    source.write_text(
        "def base_target() -> None:\n    pass\n\ndef caller() -> None:\n    base_target()\n",
        encoding="utf-8",
    )
    git = CanonicalGit.at(workspace)
    git.seed_isolated_cli()
    git.restore_real_run_git(monkeypatch)
    monkeypatch.setattr(tools, "get_config", lambda: workspace_config(workspace))
    base = tools.current_workspace()
    database = build_code_map_for_test(tools)
    linked = workspace.parent / "linked"
    create_linked_worktree(workspace, linked)
    linked_source = linked / "packages" / "core" / "example.py"
    linked_source.write_text(
        "def linked_target() -> None:\n    pass\n\ndef caller() -> None:\n    linked_target()\n",
        encoding="utf-8",
    )
    runtime_dir = workspace.parent / "runtime"
    helper = Path(__file__).parents[1] / "support" / "workspace_stdio_server.py"
    environment = dict(os.environ)
    environment.update(
        {
            "MONOREPO_ROOT": str(workspace),
            "FORGE_WORKSPACE_ROOT": str(workspace.parent),
            "FORGE_WORKSPACE_CACHE_ROOT": str(workspace.parent / ".cache"),
            "CU_FORGE_MCP_RUNTIME_DIR": str(runtime_dir),
            "CU_FORGE_MCP_CAPACITY_GLOBAL": "2",
            "CU_FORGE_MCP_CAPACITY_HEAVY": "1",
            "CU_FORGE_MCP_CAPACITY_LONG_POLL": "1",
            "CU_TEST_CODE_MAP_DATABASE": str(database),
        }
    )
    responses: TypeAdapter[WorktreeResponse] = TypeAdapter(WorktreeResponse)

    def worktree_entry(value: object) -> dict[str, object]:
        code_map = object_attr(value, "code_map")
        return {
            "workspace_id": object_attr(value, "workspace_id"),
            "root": object_attr(value, "root"),
            "state": object_attr(value, "state"),
            "jobs_store_present": object_attr(value, "jobs_store_present"),
            "code_map": {
                "present": object_attr(code_map, "present"),
                "corpus_hash": object_attr(code_map, "corpus_hash"),
                "index_version": object_attr(code_map, "index_version"),
            },
        }

    def fingerprint(value: object) -> dict[str, object]:
        return {
            "workspace_id": object_attr(value, "workspace_id"),
            "corpus_hash": object_attr(value, "corpus_hash"),
            "index_version": object_attr(value, "index_version"),
        }

    def summary(value: object) -> dict[str, object]:
        return {
            "added_count": object_attr(value, "added_count"),
            "removed_count": object_attr(value, "removed_count"),
            "changed_count": object_attr(value, "changed_count"),
            "added": object_attr(value, "added"),
            "removed": object_attr(value, "removed"),
            "changed": object_attr(value, "changed"),
        }

    def parse(response: object) -> WorktreeResponse:
        envelope = object_attr(response, "data")
        action = as_str(object_attr(envelope, "action"))
        payload: dict[str, object] = {"action": action}
        if action == "list":
            worktrees = object_attr(envelope, "worktrees")
            if not is_object_list(worktrees):
                pytest.fail("public stdio list response did not contain a worktree list")
            payload["worktrees"] = [worktree_entry(worktree) for worktree in worktrees]
        elif action == "init":
            payload["worktree"] = worktree_entry(object_attr(envelope, "worktree"))
        elif action == "purge":
            payload["workspace_id"] = object_attr(envelope, "workspace_id")
            payload["job_id"] = object_attr(envelope, "job_id")
            payload["status"] = object_attr(envelope, "status")
        elif action == "diff":
            payload["base"] = fingerprint(object_attr(envelope, "base"))
            payload["other"] = fingerprint(object_attr(envelope, "other"))
            for field in ("files", "nodes", "edges"):
                payload[field] = summary(object_attr(envelope, field))
            payload["truncated"] = object_attr(envelope, "truncated")
        return responses.validate_python(payload)

    async with Client(
        PythonStdioTransport(
            helper,
            python_cmd=sys.executable,
            env=environment,
            cwd=str(Path(__file__).parents[4]),
        ),
        timeout=10,
    ) as client:
        listed = parse(await client.call_tool("worktree", {"action": "list"}))
        assert isinstance(listed, WorktreeListResponse)
        initial_by_root = {entry.root: entry for entry in listed.worktrees}
        assert {(entry.root, entry.state) for entry in listed.worktrees} == {
            (str(linked), "uninitialized"),
            (str(workspace), "active"),
        }
        assert initial_by_root[str(workspace)].workspace_id == base.workspace_id
        assert initial_by_root[str(linked)].workspace_id != base.workspace_id
        assert not initial_by_root[str(linked)].code_map.present

        initialized = parse(
            await client.call_tool("worktree", {"action": "init", "path": str(linked)})
        )
        assert isinstance(initialized, WorktreeInitResponse)
        assert initialized.worktree.root == str(linked)
        assert initialized.worktree.state == "active"
        assert initialized.worktree.workspace_id == initial_by_root[str(linked)].workspace_id

        listed_active = parse(await client.call_tool("worktree", {"action": "list"}))
        assert isinstance(listed_active, WorktreeListResponse)
        active_by_root = {entry.root: entry for entry in listed_active.worktrees}
        assert {(entry.root, entry.state) for entry in listed_active.worktrees} == {
            (str(linked), "active"),
            (str(workspace), "active"),
        }
        assert active_by_root[str(workspace)].workspace_id == base.workspace_id
        assert active_by_root[str(linked)].workspace_id == initialized.worktree.workspace_id

        other = identity.resolve_workspace_root(linked, cache_root=workspace.parent / ".cache")
        index_builder.build(base.root, base.cache_dir / "code-map.sqlite", force=False)
        index_builder.build(other.root, other.cache_dir / "code-map.sqlite", force=False)

        diff = parse(
            await client.call_tool(
                "worktree",
                {
                    "action": "diff",
                    "workspace_id": base.workspace_id,
                    "other_workspace_id": other.workspace_id,
                    "limit": 1,
                },
            )
        )

    assert isinstance(diff, WorktreeDiffResponse)
    assert diff.base.workspace_id == base.workspace_id
    assert diff.other.workspace_id == initialized.worktree.workspace_id
    assert diff.base.corpus_hash != diff.other.corpus_hash
    assert diff.files.changed_count == 1
    assert diff.files.changed == ["packages/core/example.py"]
    assert diff.nodes.added_count == diff.nodes.removed_count == 1
    assert diff.edges.added_count == diff.edges.removed_count == 2
    assert diff.truncated is True
    assert all(
        len(changes) <= 1
        for summary in (diff.files, diff.nodes, diff.edges)
        for changes in (summary.added, summary.removed, summary.changed)
    )
