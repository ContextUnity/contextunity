"""Live local-MCP composition proof for linked worktree isolation and purge."""

from __future__ import annotations

import asyncio
import os
import socket
import subprocess
import sys
import time
from collections.abc import AsyncGenerator
from contextlib import asynccontextmanager
from pathlib import Path
from typing import Literal, Protocol, TypeGuard

import pytest
from contextunity.core.narrowing import as_json_dict, as_str, object_attr
from contextunity.core.parsing import json_loads
from contextunity.forge.jobs.repository import ForgeJobRepository
from contextunity.forge.jobs.repository_purge_inventory import workspace_purge_tombstone_name
from contextunity.forge.lab.mcp.tools.docs import DocSearchResponse, DocumentResponse
from contextunity.forge.workspace.contracts import (
    CodeMapPendingResult,
    CodeMapQueryResult,
    CodeMapRefreshRequest,
    CodeMapStaleResult,
    WorkspaceJobStatus,
)
from contextunity.forge.workspace.identity import workspace_from_manifest
from contextunity.forge.workspace.worktree_contracts import (
    WorktreeDiffResponse,
    WorktreeInitResponse,
    WorktreeListResponse,
    WorktreePurgeResponse,
)
from fastmcp.client import Client, PythonStdioTransport
from fastmcp.exceptions import ToolError
from pydantic import BaseModel, ConfigDict, RootModel

pytestmark = [pytest.mark.integration, pytest.mark.forge_mcp]

_GIT_COMMIT_IDENTITY = {
    "GIT_AUTHOR_NAME": "ContextUnity test",
    "GIT_AUTHOR_EMAIL": "tests@example.invalid",
    "GIT_COMMITTER_NAME": "ContextUnity test",
    "GIT_COMMITTER_EMAIL": "tests@example.invalid",
}


class _RootPayload(Protocol):
    root: object


def _is_root_payload(value: object) -> TypeGuard[_RootPayload]:
    return isinstance(value, RootModel)


class _DocJobReceipt(BaseModel):
    model_config = ConfigDict(extra="forbid")

    job_id: str
    status: Literal["queued", "running", "succeeded", "failed", "superseded", "canceled"]
    sequence: int
    revision: str


def _run_git(root: Path, *args: str, environment: dict[str, str] | None = None) -> None:
    subprocess.run(
        ["git", "-C", str(root), *args],
        check=True,
        capture_output=True,
        env=os.environ | (environment or {}),
        text=True,
    )


def _unused_port() -> int:
    with socket.socket() as listener:
        listener.bind(("127.0.0.1", 0))
        return int(listener.getsockname()[1])


def _seed_repository(tmp_path: Path) -> Path:
    primary = tmp_path / "primary"
    source = primary / "packages" / "core" / "marker.py"
    source.parent.mkdir(parents=True)
    source.write_text("def shared_marker() -> str:\n    return 'shared'\n", encoding="utf-8")
    _run_git(primary.parent, "init", "--quiet", str(primary))
    _run_git(primary, "add", ".")
    _run_git(
        primary,
        "commit",
        "--quiet",
        "-m",
        "initial",
        environment=_GIT_COMMIT_IDENTITY,
    )
    return primary


def _seed_linked_worktrees(tmp_path: Path) -> tuple[Path, Path]:
    primary = _seed_repository(tmp_path)
    linked = tmp_path / "linked"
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


@asynccontextmanager
async def _local_mcp(
    *,
    launcher: Path,
    root: Path,
    environment: dict[str, str],
) -> AsyncGenerator[Client[PythonStdioTransport]]:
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


def _mcp_response_data(result: object) -> object:
    """Narrow FastMCP's third-party result to its declared response payload."""
    value = object_attr(result, "data")
    if _is_root_payload(value):
        return object_attr(value, "root")
    return value


def _code_map_query_response(
    result: object,
) -> CodeMapPendingResult | CodeMapQueryResult | CodeMapStaleResult:
    """Validate every declared Code Map query response variant."""
    response = _mcp_response_data(result)
    status = as_str(as_json_dict(response).get("status"))
    if status == "ready":
        return CodeMapQueryResult.model_validate(response, from_attributes=True)
    if status == "pending":
        return CodeMapPendingResult.model_validate(response, from_attributes=True)
    if status == "stale":
        return CodeMapStaleResult.model_validate(response, from_attributes=True)
    pytest.fail(f"local MCP code-map query returned an unknown status: {status}")


async def _wait_for_job(client: Client[PythonStdioTransport], job_id: str) -> WorkspaceJobStatus:
    deadline = time.monotonic() + 30
    while time.monotonic() < deadline:
        result = await client.call_tool("get_workspace_job_status", {"job_id": job_id})
        status = WorkspaceJobStatus.model_validate(_mcp_response_data(result), from_attributes=True)
        if status.state == "succeeded":
            return status
        if status.state in {"failed", "cancelled", "superseded"}:
            pytest.fail(f"local MCP job {job_id} finished as {status.state}: {status.error_code}")
        await asyncio.sleep(0.1)
    pytest.fail(f"timed out waiting for local MCP job {job_id}")


async def _index_and_ingest(client: Client[PythonStdioTransport]) -> None:
    code_map = await client.call_tool("code_map_build", {"force": True})
    code_map_receipt = CodeMapRefreshRequest.model_validate(_mcp_response_data(code_map), from_attributes=True)
    await _wait_for_job(client, code_map_receipt.job_id)

    documentation = await client.call_tool("enqueue_doc_refresh", {"paths": ["docs/proof.md"]})
    documentation_receipt = _DocJobReceipt.model_validate(_mcp_response_data(documentation), from_attributes=True)
    await _wait_for_job(client, documentation_receipt.job_id)


async def _wait_for_lease_count(*, endpoint: str, runtime_base: Path, expected: int) -> None:
    from contextunity.cli.local.mcp_brain_runtime import runtime_state_path

    state_path = runtime_state_path(
        endpoint,
        runtime_dir=runtime_base / f"contextunity-{os.getuid()}",
    )
    deadline = time.monotonic() + 15
    while time.monotonic() < deadline:
        if state_path.is_file():
            state = as_json_dict(json_loads(state_path.read_text(encoding="utf-8")))
            leases = as_json_dict(state.get("leases"))
            if len(leases) == expected:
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

    try:
        async with _local_mcp(launcher=launcher, root=primary, environment=environment) as primary_client:
            async with _local_mcp(launcher=launcher, root=linked, environment=environment) as linked_client:
                await _wait_for_lease_count(endpoint=f"127.0.0.1:{brain_port}", runtime_base=runtime_base, expected=2)
                initialized = await primary_client.call_tool(
                    "worktree", {"action": "init", "path": str(linked.resolve())}
                )
                initialized_response = WorktreeInitResponse.model_validate(
                    _mcp_response_data(initialized), from_attributes=True
                )
                linked_workspace_id = initialized_response.worktree.workspace_id

                await _index_and_ingest(primary_client)
                await _index_and_ingest(linked_client)

                primary_docs = await primary_client.call_tool("get_doc", {"source_path": "docs/proof.md"})
                linked_docs = await linked_client.call_tool("get_doc", {"source_path": "docs/proof.md"})
                primary_document = DocumentResponse.model_validate(
                    _mcp_response_data(primary_docs), from_attributes=True
                )
                linked_document = DocumentResponse.model_validate(_mcp_response_data(linked_docs), from_attributes=True)
                assert any("primary-live-marker" in record.content for record in primary_document.records)
                assert any("linked-live-marker" in record.content for record in linked_document.records)

                listed = await primary_client.call_tool("worktree", {"action": "list"})
                listed_response = WorktreeListResponse.model_validate(_mcp_response_data(listed), from_attributes=True)
                primary_workspace_id = next(
                    item.workspace_id for item in listed_response.worktrees if item.root == str(primary.resolve())
                )
                assert primary_workspace_id != linked_workspace_id

                diff = await primary_client.call_tool(
                    "worktree",
                    {
                        "action": "diff",
                        "workspace_id": primary_workspace_id,
                        "other_workspace_id": linked_workspace_id,
                    },
                )
                diff_response = WorktreeDiffResponse.model_validate(_mcp_response_data(diff), from_attributes=True)
                assert diff_response.base.workspace_id == primary_workspace_id
                assert diff_response.other.workspace_id == linked_workspace_id
                assert diff_response.nodes.added_count > 0
                assert diff_response.nodes.removed_count > 0

            await _wait_for_lease_count(endpoint=f"127.0.0.1:{brain_port}", runtime_base=runtime_base, expected=1)
            _run_git(primary, "worktree", "remove", "--force", str(linked))
            assert not linked.exists()

            purged = await primary_client.call_tool(
                "worktree", {"action": "purge", "workspace_id": linked_workspace_id}
            )
            purged_response = WorktreePurgeResponse.model_validate(_mcp_response_data(purged), from_attributes=True)
            assert purged_response.workspace_id == linked_workspace_id
            assert purged_response.status == "purged"

            survivor_docs = await primary_client.call_tool("get_doc", {"source_path": "docs/proof.md"})
            survivor_search = await primary_client.call_tool("search_docs", {"query": "linked-live-marker"})
            survivor_index = await primary_client.call_tool(
                "code_map_query",
                {"operation": "query", "selector": "primary_marker", "refresh": "never"},
            )
            survivor_document = DocumentResponse.model_validate(_mcp_response_data(survivor_docs), from_attributes=True)
            survivor_results = DocSearchResponse.model_validate(
                _mcp_response_data(survivor_search), from_attributes=True
            )
            survivor_query = _code_map_query_response(survivor_index)
            assert any("primary-live-marker" in record.content for record in survivor_document.records)
            assert all("linked-live-marker" not in item.content_preview for item in survivor_results.items)
            assert survivor_query.result_available is True
            assert not (cache_root / "contextunity" / "workspaces" / linked_workspace_id).exists()
    finally:
        if linked.exists():
            _run_git(primary, "worktree", "remove", "--force", str(linked))


@pytest.mark.asyncio
async def test_stdio_purge_recovers_terminal_tombstone_after_interrupted_rename(
    tmp_path: Path,
) -> None:
    """A second public stdio purge cleans a durable terminal tombstone after interruption."""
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

    try:
        async with _local_mcp(
            launcher=launcher,
            root=primary,
            environment=environment,
        ) as interrupted_client:
            initialized = await interrupted_client.call_tool(
                "worktree", {"action": "init", "path": str(linked.resolve())}
            )
            initialized_response = WorktreeInitResponse.model_validate(
                _mcp_response_data(initialized), from_attributes=True
            )
            linked_workspace_id = initialized_response.worktree.workspace_id
            async with _local_mcp(launcher=launcher, root=linked, environment=environment) as linked_client:
                code_map = await linked_client.call_tool("code_map_build", {"force": True})
                receipt = CodeMapRefreshRequest.model_validate(_mcp_response_data(code_map), from_attributes=True)
                await _wait_for_job(linked_client, receipt.job_id)

            cache_parent = cache_root / "contextunity" / "workspaces"
            orphan = workspace_from_manifest(cache_root, linked_workspace_id)
            repository = ForgeJobRepository(orphan.cache_dir / "forge-jobs.sqlite3")
            admitted = repository.admit_workspace_purge(
                workspace_id=linked_workspace_id,
                instance_token=orphan.instance_token,
                revision="interrupted-finalization",
            )
            claim = repository.claim(workspace_id=linked_workspace_id, owner="test-interruption")
            assert claim is not None
            digest = claim["payload"].get("inventory_digest")
            assert isinstance(digest, str)
            repository.bind_plan(claim, plan_digest=digest, items_total=0)
            repository.complete(claim, result_code="workspace_purged")
            _run_git(primary, "worktree", "remove", "--force", str(linked))
            tombstone = cache_parent / workspace_purge_tombstone_name(
                workspace_id=linked_workspace_id,
                instance_token=orphan.instance_token,
            )
            orphan.cache_dir.rename(tombstone)

        cache_dir = cache_parent / linked_workspace_id
        tombstones = tuple(cache_parent.glob(f".{linked_workspace_id}.*.purging"))
        assert not cache_dir.exists()
        assert len(tombstones) == 1

        async with _local_mcp(launcher=launcher, root=primary, environment=environment) as recovery_client:
            recovered = await recovery_client.call_tool(
                "worktree", {"action": "purge", "workspace_id": linked_workspace_id}
            )
        recovered_response = WorktreePurgeResponse.model_validate(_mcp_response_data(recovered), from_attributes=True)

        assert recovered_response.workspace_id == linked_workspace_id
        assert recovered_response.status == "purged"
        assert recovered_response.job_id == admitted["job_id"]
        assert not cache_dir.exists()
        assert not tuple(cache_parent.glob(f".{linked_workspace_id}.*.purging"))
        async with _local_mcp(launcher=launcher, root=primary, environment=environment) as verification_client:
            with pytest.raises(ToolError, match="initialized"):
                await verification_client.call_tool(
                    "worktree", {"action": "purge", "workspace_id": linked_workspace_id}
                )
    finally:
        if linked.exists():
            _run_git(primary, "worktree", "remove", "--force", str(linked))
