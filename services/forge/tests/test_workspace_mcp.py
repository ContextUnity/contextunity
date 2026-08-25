"""Behavioral tests for stdio-only local checkout evidence MCP tools."""

from __future__ import annotations

import asyncio
import hashlib
import json
import os
import shutil
import signal
import sqlite3
import subprocess
import sys
import threading
import time
from collections.abc import Callable
from contextlib import AsyncExitStack
from io import BytesIO
from pathlib import Path
from types import SimpleNamespace
from typing import Literal, Protocol, cast
from uuid import uuid4

import pytest
from fastmcp.client import Client, PythonStdioTransport
from fastmcp.exceptions import ToolError
from mcp import McpError
from support.canonical_git import CanonicalGit

from contextunity.forge.jobs.repository import ForgeJobRepository
from contextunity.forge.jobs.runtime import open_job_repository
from contextunity.forge.jobs.workspace_purge_execution import AdmittedOrphanWorkspace
from contextunity.forge.workspace import (
    ast_search,
    checkpoint_admission,
    code_map_response,
    code_map_service,
    runtime,
    worktree_service,
)
from contextunity.forge.workspace import (
    code_map_query as code_map_query_owner,
)
from contextunity.forge.workspace.contracts import (
    CheckpointCodeMap,
    CheckpointJob,
    SessionCheckpointReceipt,
)
from contextunity.forge.workspace.exceptions import (
    LocalEvidenceInvalidArgumentError,
    LocalEvidenceInvariantError,
    LocalEvidenceUnavailableError,
)
from contextunity.forge.workspace.identity import LocalWorkspace


class _WorkspaceTools(Protocol):
    def current_workspace(self) -> LocalWorkspace: ...


def _run_git(root: Path, *args: str) -> None:
    CanonicalGit.at(root).setup(*args)


def _config(root: Path) -> SimpleNamespace:
    return SimpleNamespace(
        monorepo_path=lambda: root,
        workspace_path=lambda: root.parent,
        local_evidence_cache_root=str(root.parent / ".cache"),
        workspace_cache_root=str(root.parent / ".cache"),
    )


def _configure_workspace_owners(root: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    """Bind the facade and canonical owners to one isolated test workspace."""
    from contextunity.forge.workspace import service

    config = _config(root)
    monkeypatch.setattr(service, "get_config", lambda: config)
    monkeypatch.setattr(runtime, "get_config", lambda: config)
    monkeypatch.setattr(worktree_service, "get_config", lambda: config)


def _same_common_dir_git(roots: tuple[Path, ...], common_dir: Path) -> Callable[..., bytes]:
    """Return the fixed Git answers needed to exercise portable sibling discovery."""
    canonical_roots = tuple(root.resolve() for root in roots)

    def run(path: Path, *args: str, **_kwargs: object) -> bytes:
        root = Path(path).resolve()
        if args == ("worktree", "list", "--porcelain", "-z"):
            if root not in {*canonical_roots, common_dir.resolve()}:
                raise LocalEvidenceUnavailableError("foreign discovery root")
            return b"".join(
                b"worktree " + str(item).encode() + b"\0HEAD " + b"0" * 40 + b"\0\0"
                for item in canonical_roots
            )
        if root not in canonical_roots:
            raise LocalEvidenceUnavailableError("foreign worktree root")
        if args == ("rev-parse", "--show-toplevel"):
            return f"{root}\n".encode()
        if args == ("rev-parse", "--git-common-dir"):
            return f"{common_dir}\n".encode()
        if args == ("rev-parse", "HEAD"):
            return b"0" * 40 + b"\n"
        if args[:3] == ("diff", "--name-only", "-z") or args[:2] == (
            "ls-files",
            "--others",
        ):
            return b""
        raise AssertionError(f"unexpected fixed Git argv: {args}")

    return run


def _build_code_map_for_test(tools: _WorkspaceTools) -> Path:
    from contextunity.forge.workspace.code_map import index_builder

    workspace = tools.current_workspace()
    database = workspace.cache_dir / "code-map.sqlite"
    index_builder.build(workspace.root, database, force=False)
    return database


def _create_purge_inventory(workspace: LocalWorkspace) -> None:
    """Model the initialized jobs inventory required before orphan cleanup."""
    from contextunity.forge.jobs.repository import ForgeJobRepository

    ForgeJobRepository(workspace.cache_dir / "forge-jobs.sqlite3")


def _completed_orphan_purge_target(
    workspace: Path, monkeypatch: pytest.MonkeyPatch
) -> tuple[LocalWorkspace, AdmittedOrphanWorkspace, str]:
    from contextunity.forge.workspace import identity
    from contextunity.forge.workspace import service as tools

    sibling = workspace.parent / "orphan"
    sibling.mkdir()
    monkeypatch.setattr(
        identity,
        "run_git",
        _same_common_dir_git((workspace, sibling), workspace / ".git"),
    )
    monkeypatch.setattr(tools, "get_config", lambda: _config(workspace))
    _ = tools.current_workspace()
    orphan = identity.resolve_workspace_root(sibling, cache_root=workspace.parent / ".cache")
    sibling.rmdir()
    monkeypatch.setattr(
        identity,
        "run_git",
        _same_common_dir_git((workspace,), workspace / ".git"),
    )
    assert orphan.common_dir_identity is not None
    repository = ForgeJobRepository(orphan.cache_dir / "forge-jobs.sqlite3")
    queued = repository.admit_workspace_purge(
        workspace_id=orphan.workspace_id,
        instance_token=orphan.instance_token,
        revision="orphan-identity",
    )
    claim = repository.claim(workspace_id=orphan.workspace_id, owner="worker-1")
    assert claim is not None
    digest = claim["payload"].get("inventory_digest")
    assert isinstance(digest, str)
    repository.bind_plan(claim, plan_digest=digest, items_total=0)
    repository.complete(claim, result_code="workspace_purged")
    return (
        orphan,
        {
            "workspace_id": orphan.workspace_id,
            "root": str(orphan.root),
            "common_dir": str(orphan.common_dir),
            "common_dir_device": orphan.common_dir_identity.device,
            "common_dir_inode": orphan.common_dir_identity.inode,
            "cache_dir": str(orphan.cache_dir),
            "instance_token": orphan.instance_token,
        },
        queued["job_id"],
    )


@pytest.mark.asyncio
async def test_stdio_code_map_timeout_releases_admission_without_reconnect(
    workspace: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """One timed-out read returns typed MCP data and leaves its stdio channel usable."""
    from contextunity.forge.workspace import service as tools

    source = workspace / "packages" / "core" / "example.py"
    source.parent.mkdir(parents=True)
    source.write_text("def example() -> str:\n    return 'ok'\n", encoding="utf-8")
    CanonicalGit.at(workspace).seed_isolated_cli()
    CanonicalGit.at(workspace).restore_real_run_git(monkeypatch)
    monkeypatch.setattr(tools, "get_config", lambda: _config(workspace))
    database = _build_code_map_for_test(tools)
    runtime_dir = workspace.parent / "runtime"
    helper = Path(__file__).parent / "support" / "workspace_stdio_server.py"
    environment = dict(os.environ)
    environment.update(
        {
            "MONOREPO_ROOT": str(workspace),
            "FORGE_WORKSPACE_ROOT": str(workspace.parent),
            "FORGE_WORKSPACE_CACHE_ROOT": str(workspace.parent / ".cache"),
            "CU_FORGE_MCP_RUNTIME_DIR": str(runtime_dir),
            "CU_FORGE_MCP_CAPACITY_GLOBAL": "1",
            "CU_FORGE_MCP_CAPACITY_HEAVY": "1",
            "CU_FORGE_MCP_CAPACITY_LONG_POLL": "1",
            "CU_TEST_CODE_MAP_DATABASE": str(database),
            "CU_TEST_CODE_MAP_TIMEOUT_SECONDS": "0.5",
        }
    )

    async with Client(
        PythonStdioTransport(
            helper,
            python_cmd=sys.executable,
            env=environment,
            cwd=str(Path(__file__).parents[3]),
        ),
        timeout=5,
    ) as client:
        initial = await client.call_tool(
            "code_map_inspect", {"selector": "function:example", "refresh": "never"}
        )
        session = client.session
        assert initial.data["result"]["symbol"]["name"] == "example"

        with pytest.raises(ToolError, match="FORGE_LOCAL_EVIDENCE_QUERY_TIMEOUT"):
            await client.call_tool(
                "code_map_explain",
                {
                    "selector": "function:example",
                    "depth": 1,
                    "profile": "runtime",
                    "refresh": "never",
                },
            )

        follow_up = await client.call_tool(
            "code_map_inspect", {"selector": "function:example", "refresh": "never"}
        )
        assert client.session is session
        assert follow_up.data["result"]["symbol"]["name"] == "example"


@pytest.mark.asyncio
async def test_stdio_protocol_cancellation_completes_owned_sqlite_worker_without_peer_leaks(
    workspace: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Cancel one registered SQLite request and observe its owned worker complete cleanly."""
    from contextunity.forge.mcp.capacity import (
        CapacitySettings,
        ForgeMcpCapacityError,
        McpCapacityAdmission,
    )
    from contextunity.forge.workspace import service as tools

    source = workspace / "packages" / "core" / "example.py"
    source.parent.mkdir(parents=True)
    source.write_text("def example() -> str:\n    return 'ok'\n", encoding="utf-8")
    CanonicalGit.at(workspace).seed_isolated_cli()
    CanonicalGit.at(workspace).restore_real_run_git(monkeypatch)
    monkeypatch.setattr(tools, "get_config", lambda: _config(workspace))
    database = _build_code_map_for_test(tools)
    queued = tools.code_map_build(force=True)
    subscription = tools.subscribe_workspace_job(queued.job_id, "cancellation-peer")
    initial_events = await tools.read_workspace_job_events(subscription.subscription_id)
    assert initial_events.events
    tools.acknowledge_workspace_job_events(subscription.subscription_id, initial_events.next_cursor)
    runtime_dir = workspace.parent / "runtime"
    ready_path = workspace.parent / "cancel-ready"
    interrupted_path = workspace.parent / "cancel-interrupted"
    release_path = workspace.parent / "cancel-release"
    completed_path = workspace.parent / "cancel-completed"
    helper = Path(__file__).parent / "support" / "workspace_stdio_server.py"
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
            "CU_TEST_CODE_MAP_CANCEL_READY_PATH": str(ready_path),
            "CU_TEST_CODE_MAP_CANCEL_INTERRUPTED_PATH": str(interrupted_path),
            "CU_TEST_CODE_MAP_CANCEL_RELEASE_PATH": str(release_path),
            "CU_TEST_CODE_MAP_CANCEL_COMPLETED_PATH": str(completed_path),
        }
    )

    async def wait_for(path: Path) -> None:
        deadline = time.monotonic() + 5
        while not path.exists():
            if time.monotonic() >= deadline:
                pytest.fail(f"stdio harness did not create {path.name}")
            await asyncio.sleep(0.01)

    async def wait_for_peer_admission(peer: asyncio.Task[object]) -> None:
        deadline = time.monotonic() + 5
        while True:
            assert not peer.done(), "unrelated long-poll ended before cancellation"
            try:
                lease = McpCapacityAdmission(
                    CapacitySettings(runtime_dir, global_limit=2, heavy_limit=1, long_poll_limit=1)
                ).acquire("code_map_inspect")
            except ForgeMcpCapacityError:
                return
            else:
                lease.release()
            if time.monotonic() >= deadline:
                pytest.fail("unrelated long-poll did not acquire its registered admission")
            await asyncio.sleep(0.01)

    async with Client(
        PythonStdioTransport(
            helper,
            python_cmd=sys.executable,
            env=environment,
            cwd=str(Path(__file__).parents[3]),
        ),
        timeout=10,
    ) as client:
        explain = asyncio.create_task(
            client.call_tool(
                "code_map_explain",
                {
                    "selector": "function:example",
                    "depth": 1,
                    "profile": "runtime",
                    "refresh": "never",
                },
                timeout=2,
            )
        )
        await wait_for(ready_path)
        request_id = int(ready_path.read_text(encoding="utf-8"))
        session_id = client.transport.get_session_id()
        unrelated = asyncio.create_task(
            client.call_tool(
                "read_workspace_job_events",
                {"subscription_id": subscription.subscription_id, "wait_ms": 2_000},
            )
        )
        await wait_for_peer_admission(unrelated)
        await client.cancel(request_id, "protocol-cancellation-regression")
        with pytest.raises(McpError, match="Request cancelled"):
            await explain
        assert not unrelated.done()

        await wait_for(interrupted_path)

        release_path.write_text("release", encoding="utf-8")
        await wait_for(completed_path)
        deadline = time.monotonic() + 5
        while True:
            try:
                lease = McpCapacityAdmission(
                    CapacitySettings(runtime_dir, global_limit=2, heavy_limit=1, long_poll_limit=1)
                ).acquire("code_map_inspect")
            except ForgeMcpCapacityError:
                if time.monotonic() >= deadline:
                    raise
                await asyncio.sleep(0.01)
            else:
                lease.release()
                break
        follow_up = await client.call_tool(
            "code_map_inspect", {"selector": "function:example", "refresh": "never"}
        )
        assert client.transport.get_session_id() == session_id
        assert follow_up.data["result"]["symbol"]["name"] == "example"
        assert not unrelated.done()
        unrelated_result = await asyncio.wait_for(unrelated, timeout=5)
        assert unrelated_result.data.subscription_id == subscription.subscription_id
        assert unrelated_result.data.events == []


@pytest.mark.asyncio
@pytest.mark.parametrize(
    ("tool_name", "arguments", "cancel_preflight"),
    [
        (
            "ast_grep_search",
            {
                "pattern": "def $NAME($$$ARGS): $$$BODY",
                "language": "python",
                "paths": ["packages"],
            },
            False,
        ),
        (
            "code_map_prove_removal",
            {
                "baseline_revision": "0" * 40,
                "corpus_paths": ["services"],
                "forbidden": [
                    {
                        "kind": "symbol",
                        "value": "example.module.example",
                        "replacement": "replacement.module.example",
                    }
                ],
            },
            False,
        ),
        (
            "code_map_inspect",
            {"selector": "function:example", "refresh": "never"},
            True,
        ),
    ],
)
async def test_stdio_heavy_workspace_cancellation_holds_capacity_until_cleanup(
    workspace: Path,
    monkeypatch: pytest.MonkeyPatch,
    tool_name: str,
    arguments: dict[str, object],
    cancel_preflight: bool,
) -> None:
    """Each heavy synchronous workspace tool keeps its class lease through cancellation cleanup."""
    from contextunity.forge.mcp.capacity import (
        CapacitySettings,
        ForgeMcpCapacityError,
        McpCapacityAdmission,
    )
    from contextunity.forge.workspace import service as tools

    source = workspace / "packages" / "core" / "example.py"
    source.parent.mkdir(parents=True)
    source.write_text("def example() -> str:\n    return 'ok'\n", encoding="utf-8")
    CanonicalGit.at(workspace).seed_isolated_cli()
    CanonicalGit.at(workspace).restore_real_run_git(monkeypatch)
    monkeypatch.setattr(tools, "get_config", lambda: _config(workspace))
    database = _build_code_map_for_test(tools)
    runtime_dir = workspace.parent / "runtime"
    ready_path = workspace.parent / f"{tool_name}-ready"
    interrupted_path = workspace.parent / f"{tool_name}-interrupted"
    release_path = workspace.parent / f"{tool_name}-release"
    completed_path = workspace.parent / f"{tool_name}-completed"
    helper = Path(__file__).parent / "support" / "workspace_stdio_server.py"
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
            "CU_TEST_HEAVY_CANCEL_TOOL": tool_name,
            "CU_TEST_HEAVY_CANCEL_READY_PATH": str(ready_path),
            "CU_TEST_HEAVY_CANCEL_INTERRUPTED_PATH": str(interrupted_path),
            "CU_TEST_HEAVY_CANCEL_RELEASE_PATH": str(release_path),
            "CU_TEST_HEAVY_CANCEL_COMPLETED_PATH": str(completed_path),
        }
    )
    if cancel_preflight:
        environment["CU_TEST_PREFLIGHT_GIT_CANCEL"] = "1"

    async def wait_for(path: Path) -> None:
        deadline = time.monotonic() + 5
        while not path.exists():
            if time.monotonic() >= deadline:
                pytest.fail(f"stdio harness did not create {path.name}")
            await asyncio.sleep(0.01)

    async with Client(
        PythonStdioTransport(
            helper,
            python_cmd=sys.executable,
            env=environment,
            cwd=str(Path(__file__).parents[3]),
        ),
        timeout=10,
    ) as client:
        running = asyncio.create_task(
            client.call_tool(tool_name, arguments, timeout=10 if cancel_preflight else 2)
        )
        deadline = time.monotonic() + 5
        while True:
            try:
                request_id = int(ready_path.read_text(encoding="utf-8").strip())
            except (FileNotFoundError, ValueError):
                pass
            else:
                break
            if time.monotonic() >= deadline:
                pytest.fail("stdio harness did not write a valid request id")
            await asyncio.sleep(0.01)
        session_id = client.transport.get_session_id()
        await client.cancel(request_id, "heavy-workspace-cancellation-regression")
        await wait_for(interrupted_path)
        if cancel_preflight:
            lease = McpCapacityAdmission(
                CapacitySettings(runtime_dir, global_limit=2, heavy_limit=1, long_poll_limit=1)
            ).acquire(tool_name)
            lease.release()
        else:
            with pytest.raises(ToolError, match="FORGE_MCP_CAPACITY"):
                await client.call_tool(tool_name, arguments)

            release_path.write_text("release", encoding="utf-8")
            await wait_for(completed_path)
            deadline = time.monotonic() + 5
            while True:
                try:
                    lease = McpCapacityAdmission(
                        CapacitySettings(
                            runtime_dir, global_limit=2, heavy_limit=1, long_poll_limit=1
                        )
                    ).acquire(tool_name)
                except ForgeMcpCapacityError:
                    if time.monotonic() >= deadline:
                        raise
                    await asyncio.sleep(0.01)
                else:
                    lease.release()
                    break
        follow_up = await client.call_tool(
            "code_map_inspect", {"selector": "function:example", "refresh": "never"}
        )
        assert client.transport.get_session_id() == session_id
        assert follow_up.data["result"]["symbol"]["name"] == "example"
        with pytest.raises(McpError, match="Request cancelled"):
            await running


def _enqueue_documentation_durably(calls: list[dict[str, object]]) -> Callable[..., object]:
    enqueue = checkpoint_admission.enqueue_doc_refresh

    def enqueue_and_record(
        *,
        service: str | None = None,
        force: bool = False,
        paths: list[str] | None = None,
        deleted_source_paths: list[str] | None = None,
        workspace: LocalWorkspace | None = None,
    ) -> object:
        recorded: dict[str, object] = {
            "paths": paths,
            "deleted_source_paths": deleted_source_paths,
            "workspace": workspace,
        }
        if service is not None:
            recorded["service"] = service
        if force:
            recorded["force"] = force
        calls.append(recorded)
        return enqueue(
            service=service,
            force=force,
            paths=paths,
            deleted_source_paths=deleted_source_paths,
            workspace=workspace,
        )

    return enqueue_and_record


def _assert_accepted_documentation_receipt(
    tools: _WorkspaceTools,
    receipt: SessionCheckpointReceipt,
) -> None:
    from contextunity.forge.jobs.contracts import DOCS_REFRESH_KIND

    documentation = receipt.documentation
    jobs = [job for job in receipt.jobs if job.kind == DOCS_REFRESH_KIND]
    workspace = tools.current_workspace()
    repository = open_job_repository(workspace)
    assert documentation.job_ids == [job.job_id for job in jobs]
    assert all(job.subscription_id for job in jobs)
    for job in jobs:
        durable = repository.status(workspace_id=workspace.workspace_id, job_id=job.job_id)
        assert durable is not None
        assert durable["kind"] == DOCS_REFRESH_KIND
        assert durable["state"] == job.state


@pytest.fixture
def workspace(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    root = tmp_path / "contextunity"
    root.mkdir()
    CanonicalGit.bind(root, monkeypatch)
    _configure_workspace_owners(root, monkeypatch)
    return root


def test_code_map_build_enqueues_durable_work_without_direct_publication(
    workspace: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    from contextunity.forge.workspace import service as tools

    source = workspace / "packages" / "core" / "example.py"
    source.parent.mkdir(parents=True)
    source.write_text("def example() -> str:\n    return 'ok'\n", encoding="utf-8")
    monkeypatch.setattr(tools, "get_config", lambda: _config(workspace))
    monkeypatch.setattr(
        code_map_query_owner.index_builder,
        "build",
        lambda *_args, **_kwargs: (_ for _ in ()).throw(AssertionError("direct build")),
    )

    request = tools.code_map_build(force=False)
    status = tools.get_workspace_job_status(request.job_id)

    assert request.state == "queued"
    assert request.workspace_id == status.workspace_id
    assert request.revision == status.revision
    assert request.subscription_tool == "subscribe_workspace_job"
    assert status.state == "queued"
    assert "database_path" not in request.model_dump()
    assert not (workspace / "docs" / "generated" / "code-map.sqlite").exists()


def test_code_map_query_truncates_to_serialized_byte_budget(
    workspace: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    from contextunity.forge.workspace import service as tools

    source = workspace / "packages" / "core" / "example.py"
    source.parent.mkdir(parents=True)
    source.write_text("def example() -> str:\n    return 'ok'\n", encoding="utf-8")
    monkeypatch.setattr(tools, "get_config", lambda: _config(workspace))
    _build_code_map_for_test(tools)
    oversized = {
        "nodes": [
            {"id": f"node-{index}", "details": {"text": "x" * 10_000}} for index in range(80)
        ],
        "edges": [],
        "truncated": False,
    }
    monkeypatch.setattr(
        code_map_query_owner.index_queries,
        "query",
        lambda *_args, **_kwargs: oversized,
    )

    result = tools.code_map_query(operation="query", selector="example", limit=100)
    encoded = result.model_dump_json().encode()

    assert len(encoded) <= code_map_response._MAX_OUTPUT_BYTES + 2048
    assert result.result["truncated"] is False
    assert result.result["response_truncated"] is True
    assert result.result["byte_limit"] == code_map_response._MAX_OUTPUT_BYTES
    assert result.result["item_limit"] == 100
    assert result.result["omitted_by_group"]
    assert result.result["continuation_hint"]


def test_code_map_query_impact_profile_is_wired_and_bounded(
    workspace: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    from contextunity.forge.workspace import service as tools

    source = workspace / "packages" / "core" / "example.py"
    source.parent.mkdir(parents=True)
    source.write_text(
        (
            "def target() -> None:\n    pass\n\n"
            "def caller() -> None:\n    target()\n\n"
            "def second_caller() -> None:\n    target()\n"
        ),
        encoding="utf-8",
    )
    monkeypatch.setattr(tools, "get_config", lambda: _config(workspace))
    _build_code_map_for_test(tools)

    result = tools.code_map_query(
        operation="impact",
        selector="function:target",
        depth=1,
        view="summary",
        profile="release",
        limit=1,
        refresh="never",
    )

    analysis = result.result["analysis"]
    assert analysis["profile"] == "release"
    assert analysis["risk_level"] == "high"
    assert all(len(value) <= 1 for value in analysis.values() if isinstance(value, list))
    assert len(result.result["levels"]) == 2
    assert result.result["truncated"] is True
    assert result.result["response_truncated"] is False


def test_code_map_impact_reports_boundary_evidence_truncation(
    workspace: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    from contextunity.forge.workspace import service as tools
    from contextunity.forge.workspace.code_map import index_query_relations

    source = workspace / "packages" / "core" / "example.py"
    source.parent.mkdir(parents=True)
    source.write_text("def target() -> None:\n    pass\n", encoding="utf-8")
    monkeypatch.setattr(tools, "get_config", lambda: _config(workspace))
    _build_code_map_for_test(tools)
    monkeypatch.setattr(
        index_query_relations,
        "outgoing_impact_boundary_edges",
        lambda *_args, **_kwargs: ([], True),
    )

    result = tools.code_map_query(
        operation="impact",
        selector="function:target",
        depth=1,
        view="summary",
        profile="release",
        limit=100,
        refresh="never",
    )

    assert result.result["truncated"] is True


def test_code_map_query_explain_diff_impact_and_ranked_path_share_existing_contracts(
    workspace: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    from contextunity.forge.workspace import service as tools

    source = workspace / "packages" / "core" / "example.py"
    source.parent.mkdir(parents=True)
    source.write_text(
        "def target() -> None:\n    pass\n\ndef caller() -> None:\n    target()\n",
        encoding="utf-8",
    )
    CanonicalGit.at(workspace).seed_isolated_cli()
    source.write_text(
        "def target() -> None:\n    pass\n\ndef caller() -> None:\n    target()\n\n# changed\n",
        encoding="utf-8",
    )
    monkeypatch.setattr(tools, "get_config", lambda: _config(workspace))
    _build_code_map_for_test(tools)

    explanation = tools.code_map_query(
        operation="explain",
        selector="function:target",
        depth=1,
        profile="runtime",
        refresh="never",
    ).result
    ranked_path = tools.code_map_query(
        operation="path",
        selector="function:caller",
        selector_to="function:target",
        profile="runtime",
        refresh="never",
    ).result
    diff = tools.code_map_query(
        operation="diff-impact",
        depth=1,
        profile="release",
        refresh="never",
    ).result

    assert explanation["composed_from"] == ["impact", "neighbors", "slice"]
    assert explanation["heuristics_used"] is False
    assert ranked_path["ranking"]["profile"] == "runtime"
    assert ranked_path["ranking"]["heuristics_used"] is False
    assert diff["changed_path_count"] == 1
    assert diff["changes"][0]["path"] == "packages/core/example.py"
    assert diff["heuristics_used"] is False


def test_code_map_mcp_explain_propagates_profile_without_exposing_neighbors_profile(
    workspace: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    from contextunity.forge.workspace import service as tools
    from contextunity.forge.workspace.code_map import index_query_traversal
    from contextunity.forge.workspace.code_map.index_types import JsonObject

    source = workspace / "packages" / "core" / "example.py"
    source.parent.mkdir(parents=True)
    source.write_text(
        "def target() -> None:\n    pass\n\ndef caller() -> None:\n    target()\n",
        encoding="utf-8",
    )
    monkeypatch.setattr(tools, "get_config", lambda: _config(workspace))
    _build_code_map_for_test(tools)
    original_neighbors = index_query_traversal.neighbors
    seen_profiles: list[str | None] = []

    def capture_neighbors(
        connection: sqlite3.Connection,
        selector: str,
        direction: str = "both",
        depth: int = 1,
        limit: int = 500,
        profile: str = "release",
    ) -> JsonObject:
        seen_profiles.append(profile)
        return original_neighbors(connection, selector, direction, depth, limit, profile)

    monkeypatch.setattr(index_query_traversal, "neighbors", capture_neighbors)
    result = tools.code_map_query(
        operation="explain",
        selector="function:target",
        profile="contract",
        refresh="never",
    )

    assert result.result["impact"]["analysis"]["profile"] == "contract"
    assert seen_profiles == ["contract", "contract"]
    with pytest.raises(LocalEvidenceInvalidArgumentError, match="profile is only valid"):
        tools.code_map_query(
            operation="neighbors",
            selector="function:target",
            profile="contract",
            refresh="never",
        )


def test_auto_refresh_is_durable_and_returns_before_build(
    workspace: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    from contextunity.forge.jobs.registry import ForgeJobRegistry
    from contextunity.forge.jobs.runner import run_forge_job_once
    from contextunity.forge.jobs.runtime import open_job_repository
    from contextunity.forge.workspace import code_map_currentness
    from contextunity.forge.workspace import service as tools
    from contextunity.forge.workspace.code_map.refresh_job import register_code_map_refresh_job
    from contextunity.forge.workspace.code_map_request import QueryDeadline

    source = workspace / "packages" / "core" / "example.py"
    source.parent.mkdir(parents=True)
    source.write_text("def example() -> str:\n    return 'ok'\n", encoding="utf-8")
    monkeypatch.setattr(tools, "get_config", lambda: _config(workspace))
    index_current_with_deadline = code_map_currentness.index_current_with_deadline
    currentness_checks = 0

    def capture_currentness(
        local_workspace: LocalWorkspace,
        database: Path,
        deadline: QueryDeadline,
        *,
        current: Callable[[LocalWorkspace, Path], bool] | None = None,
    ) -> bool:
        nonlocal currentness_checks
        currentness_checks += 1
        return index_current_with_deadline(
            local_workspace,
            database,
            deadline,
            current=current,
        )

    monkeypatch.setattr(code_map_currentness, "index_current_with_deadline", capture_currentness)

    started = time.monotonic()
    pending = tools.code_map_query(operation="query", selector="example", refresh="auto")
    assert time.monotonic() - started < 2.0
    assert pending.status == "pending"
    assert pending.index_state == "missing"
    assert pending.result_available is False
    assert currentness_checks == 1

    local_workspace = tools.current_workspace()
    repository = open_job_repository(local_workspace)
    job_id = pending.job_id
    assert (
        repository.status(workspace_id=local_workspace.workspace_id, job_id=job_id)["state"]
        == "queued"
    )
    registry = ForgeJobRegistry()
    register_code_map_refresh_job(registry, repository, local_workspace)
    assert asyncio.run(
        run_forge_job_once(
            repository,
            local_workspace.workspace_id,
            registry,
            owner="test-worker",
        )
    )
    assert (
        repository.status(workspace_id=local_workspace.workspace_id, job_id=job_id)["state"]
        == "succeeded"
    )
    status = tools.get_workspace_job_status(job_id)
    assert status.state == "succeeded"
    assert status.items_total == 0
    assert status.items_completed == 0
    assert status.items_failed == 0
    subscription = tools.subscribe_workspace_job(job_id, "test-session")
    events = asyncio.run(
        tools.read_workspace_job_events(subscription.subscription_id, wait_ms=20_000)
    )
    assert [event.state for event in events.events] == ["queued", "running", "succeeded"]
    tools.acknowledge_workspace_job_events(subscription.subscription_id, events.next_cursor)
    empty = asyncio.run(tools.read_workspace_job_events(subscription.subscription_id))
    assert empty.events == []
    assert empty.next_cursor == events.next_cursor

    result = tools.code_map_query(operation="query", selector="example", refresh="never")
    assert result.result["nodes"]


def test_forced_code_map_refreshes_have_unique_durable_identity(
    workspace: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    from contextunity.forge.workspace import service as tools
    from contextunity.forge.workspace.code_map import refresh_job

    source = workspace / "packages" / "core" / "example.py"
    source.parent.mkdir(parents=True)
    source.write_text("def example() -> str:\n    return 'ok'\n", encoding="utf-8")
    monkeypatch.setattr(tools, "get_config", lambda: _config(workspace))
    local_workspace = tools.current_workspace()

    first = refresh_job.enqueue_code_map_refresh(local_workspace, force=True)
    second = refresh_job.enqueue_code_map_refresh(local_workspace, force=True)

    assert first["job_id"] != second["job_id"]
    assert first["revision"] != second["revision"]
    assert ":force:" in first["revision"]
    assert first["deduplicated"] is False
    assert second["deduplicated"] is False


@pytest.mark.skipif(os.name != "posix", reason="requires a POSIX killable worker process")
def test_code_map_publication_keeps_prior_database_recoverable_when_worker_is_killed(
    workspace: Path,
) -> None:
    from contextunity.forge.workspace.code_map import index_builder

    source = workspace / "packages" / "core" / "example.py"
    source.parent.mkdir(parents=True)
    source.write_text("def example() -> str:\n    return 'old'\n", encoding="utf-8")
    cache = workspace / ".cache"
    target = cache / "code-map.sqlite"
    old_result = index_builder.build(workspace, target, force=True)
    old_bytes = target.read_bytes()

    source.write_text("def example() -> str:\n    return 'new'\n", encoding="utf-8")
    worker = subprocess.Popen(
        [
            sys.executable,
            "-c",
            """
import asyncio
import os
import signal
import sys
from pathlib import Path

from contextunity.forge.jobs.contracts import CODE_MAP_REFRESH_KIND
from contextunity.forge.jobs.registry import ForgeJobRegistry
from contextunity.forge.jobs.repository import ForgeJobRepository
from contextunity.forge.jobs.runner import run_forge_job_once
from contextunity.forge.workspace.code_map.refresh_job import (
    desired_code_map_revision,
    register_code_map_refresh_job,
)
from contextunity.forge.workspace.identity import LocalWorkspace

root = Path(sys.argv[1])
cache = Path(sys.argv[2])
target = cache / "code-map.sqlite"
workspace = LocalWorkspace(root, root.parent, cache, "workspace-publication-kill")
repository = ForgeJobRepository(cache / "jobs.sqlite3")
repository.enqueue(
    workspace_id=workspace.workspace_id,
    kind=CODE_MAP_REFRESH_KIND,
    resource_key="code-map",
    revision=desired_code_map_revision(root),
    payload={},
)
original_replace = Path.replace

def kill_before_staged_publish(path, destination):
    if path.parent == cache and path.name.startswith(".code-map.") and Path(destination) == target:
        os.kill(os.getpid(), signal.SIGKILL)
    return original_replace(path, destination)

Path.replace = kill_before_staged_publish
registry = ForgeJobRegistry()
register_code_map_refresh_job(registry, repository, workspace)
asyncio.run(
    run_forge_job_once(
        repository,
        workspace.workspace_id,
        registry,
        owner="worker-publication-kill",
    )
)
""",
            str(workspace),
            str(cache),
        ],
        cwd=workspace,
    )
    try:
        worker.wait(timeout=15)
    except subprocess.TimeoutExpired:
        worker.kill()
        worker.wait()
        pytest.fail("Code Map worker did not reach the publication boundary")

    assert worker.returncode == -signal.SIGKILL
    assert target.read_bytes() == old_bytes
    assert list(cache.glob(".code-map.*.sqlite"))
    with sqlite3.connect(target) as connection:
        assert connection.execute("PRAGMA integrity_check").fetchone() == ("ok",)
        assert connection.execute(
            "SELECT value FROM metadata WHERE key = 'corpus_hash'"
        ).fetchone() == (old_result["corpus_hash"],)


@pytest.mark.asyncio
async def test_stdio_code_map_reads_complete_on_prior_snapshot_during_worker_publication(
    workspace: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Real stdio reads keep one complete generation while the worker publishes another."""
    from contextunity.forge.config import ForgeConfig
    from contextunity.forge.jobs.contracts import CODE_MAP_REFRESH_KIND
    from contextunity.forge.jobs.registry import ForgeJobRegistry
    from contextunity.forge.jobs.repository import ForgeJobRepository
    from contextunity.forge.jobs.runner import run_forge_job_once
    from contextunity.forge.workspace.code_map import index_builder
    from contextunity.forge.workspace.code_map.index_schema import SCHEMA_VERSION
    from contextunity.forge.workspace.code_map.refresh_job import (
        desired_code_map_revision,
        register_code_map_refresh_job,
    )
    from contextunity.forge.workspace.identity import resolve_workspace

    source = workspace / "services" / "demo" / "api.py"
    source.parent.mkdir(parents=True)
    source.write_text(
        "def helper() -> str:\n    return 'old'\n\n"
        "def old_api() -> str:\n    return helper()\n\n"
        "def caller() -> str:\n    return old_api()\n",
        encoding="utf-8",
    )
    git = CanonicalGit.at(workspace)
    git.seed_isolated_cli()
    git.restore_real_run_git(monkeypatch)
    cache_root = workspace.parent / "cache"
    runtime_dir = workspace.parent / "runtime"
    selector_ready_dir = workspace.parent / "selector-ready"
    local_workspace = resolve_workspace(
        ForgeConfig(
            monorepo_root=str(workspace),
            workspace_root=str(workspace.parent),
            local_evidence_cache_root=str(cache_root),
            mcp_runtime_dir=str(runtime_dir),
        ),
        cache_root=cache_root,
    )
    target = local_workspace.cache_dir / "code-map.sqlite"
    old_result = index_builder.build(workspace, target, force=True)
    old_hash = old_result["corpus_hash"]

    source.write_text(
        "def helper() -> str:\n    return 'new'\n\n"
        "def old_api() -> str:\n    return helper()\n\n"
        "def caller() -> str:\n    return old_api()\n\n"
        "def new_api() -> str:\n    return old_api()\n",
        encoding="utf-8",
    )
    repository = ForgeJobRepository(local_workspace.cache_dir / "jobs.sqlite3")
    queued = repository.enqueue(
        workspace_id=local_workspace.workspace_id,
        kind=CODE_MAP_REFRESH_KIND,
        resource_key="code-map",
        revision=desired_code_map_revision(workspace),
        payload={},
    )
    registry = ForgeJobRegistry()
    register_code_map_refresh_job(registry, repository, local_workspace)
    publication_ready = threading.Event()
    publication_release = threading.Event()
    worker_error: list[BaseException] = []
    original_replace = Path.replace

    def pause_only_at_staged_publication(path: Path, destination: Path) -> Path:
        if (
            path.parent == local_workspace.cache_dir
            and path.name.startswith(".code-map.")
            and Path(destination) == target
        ):
            publication_ready.set()
            if not publication_release.wait(timeout=10):
                raise TimeoutError("test did not release Code Map publication")
        return original_replace(path, destination)

    monkeypatch.setattr(Path, "replace", pause_only_at_staged_publication)

    def run_worker() -> None:
        try:
            assert asyncio.run(
                run_forge_job_once(
                    repository,
                    local_workspace.workspace_id,
                    registry,
                    owner="stdio-publication-regression",
                )
            )
        except BaseException as error:  # pragma: no cover - asserted after cleanup
            worker_error.append(error)

    worker = threading.Thread(target=run_worker, daemon=True)
    worker.start()
    environment = dict(os.environ)
    environment.update(
        {
            "MONOREPO_ROOT": str(workspace),
            "FORGE_WORKSPACE_ROOT": str(workspace.parent),
            "FORGE_WORKSPACE_CACHE_ROOT": str(cache_root),
            "CU_FORGE_MCP_RUNTIME_DIR": str(runtime_dir),
            "CU_FORGE_MCP_CAPACITY_GLOBAL": "12",
            "CU_FORGE_MCP_CAPACITY_HEAVY": "2",
            "CU_FORGE_MCP_CAPACITY_LONG_POLL": "4",
            "CU_TEST_CODE_MAP_DATABASE": str(target),
            "CU_TEST_SELECTOR_READY_DIR": str(selector_ready_dir),
            "CU_TEST_SELECTOR_CALLS": "10",
            "CU_TEST_SELECTOR_TIMEOUT": "10",
        }
    )
    helper = Path(__file__).parent / "support" / "workspace_stdio_server.py"

    try:
        assert await asyncio.to_thread(publication_ready.wait, 10), "worker did not validate stage"
        async with AsyncExitStack() as stack:
            clients = [
                await stack.enter_async_context(
                    Client(
                        PythonStdioTransport(
                            helper,
                            python_cmd=sys.executable,
                            env=environment,
                            cwd=str(Path(__file__).parents[3]),
                        ),
                        timeout=10,
                    )
                )
                for _ in range(3)
            ]
            calls = [
                (
                    "code_map_query",
                    {
                        "operation": "neighbors",
                        "selector": "function:old_api",
                        "depth": 2,
                        "refresh": "never",
                    },
                ),
                (
                    "code_map_impact",
                    {
                        "selector": "function:old_api",
                        "depth": 2,
                        "view": "summary",
                        "profile": "runtime",
                        "refresh": "never",
                    },
                ),
                (
                    "code_map_explain",
                    {
                        "selector": "function:old_api",
                        "depth": 2,
                        "profile": "contract",
                        "refresh": "never",
                    },
                ),
            ] * 3 + [
                (
                    "code_map_query",
                    {
                        "operation": "neighbors",
                        "selector": "function:old_api",
                        "depth": 2,
                        "refresh": "never",
                    },
                )
            ]

            async def call(index: int, name: str, arguments: dict[str, object]) -> object:
                return await clients[index % len(clients)].call_tool(name, arguments)

            results = await asyncio.wait_for(
                asyncio.gather(
                    *(call(index, name, arguments) for index, (name, arguments) in enumerate(calls))
                ),
                timeout=10,
            )
            assert len(results) == 10
            payloads = [result.data for result in results]
            assert all(isinstance(payload, dict) for payload in payloads)
            assert len(list(selector_ready_dir.iterdir())) == 10
            assert {payload["index_fingerprint"] for payload in payloads} == {old_hash}
            assert all(payload["result_available"] is True for payload in payloads)
            assert {payload["index_state"] for payload in payloads} == {"stale"}
            assert all(payload["status"] == "stale" for payload in payloads)
            assert all(
                payload["result"]["resolution"]["status"] == "resolved" for payload in payloads
            )
            assert all(
                "old_api" in str(payload["result"]["resolution"]["candidates"])
                for payload in payloads
            )
            evidence_field = {
                "neighbors": "nodes",
                "impact": "levels",
                "explain": "ownership",
            }
            assert all(
                payload["result"].get(evidence_field[payload["operation"]]) for payload in payloads
            )
            assert all("new_api" not in str(payload["result"]) for payload in payloads)
    finally:
        publication_release.set()
        await asyncio.to_thread(worker.join, 10)

    assert not worker.is_alive(), "worker did not terminate after publication release"
    assert not worker_error
    status = repository.status(workspace_id=local_workspace.workspace_id, job_id=queued["job_id"])
    assert status is not None and status["state"] == "succeeded"
    with sqlite3.connect(target) as connection:
        assert connection.execute("PRAGMA quick_check").fetchone() == ("ok",)
        schema = connection.execute(
            "SELECT value FROM metadata WHERE key = 'schema_version'"
        ).fetchone()
        assert schema == (SCHEMA_VERSION,)
        tables = {
            row[0]
            for row in connection.execute(
                "SELECT name FROM sqlite_master WHERE type IN ('table', 'view')"
            )
        }
        assert {
            "metadata",
            "files",
            "file_extractions",
            "nodes",
            "edges",
            "edge_relations",
        } <= tables

    async with Client(
        PythonStdioTransport(
            helper,
            python_cmd=sys.executable,
            env=environment,
            cwd=str(Path(__file__).parents[3]),
        ),
        timeout=10,
    ) as client:
        current = await client.call_tool(
            "code_map_query",
            {"operation": "query", "selector": "new_api", "refresh": "never"},
        )
    payload = current.data
    assert payload["status"] == "ready"
    assert payload["index_state"] == "current"
    assert payload["result_available"] is True
    assert payload["index_fingerprint"] != old_hash
    assert payload["result"].get("nodes")
    assert "new_api" in str(payload["result"])


def test_forced_query_enqueues_instead_of_building_on_request_path(
    workspace: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    from contextunity.forge.workspace import service as tools

    source = workspace / "packages" / "core" / "example.py"
    source.parent.mkdir(parents=True)
    source.write_text("def example() -> str:\n    return 'ok'\n", encoding="utf-8")
    monkeypatch.setattr(tools, "get_config", lambda: _config(workspace))
    monkeypatch.setattr(
        code_map_query_owner.index_builder,
        "build",
        lambda *_args, **_kwargs: (_ for _ in ()).throw(AssertionError("direct build")),
    )

    pending = tools.code_map_query(operation="doctor", refresh="force")

    assert pending.status == "pending"
    assert pending.job_id
    assert ":force:" in pending.revision


@pytest.mark.asyncio
async def test_parallel_auto_refresh_requests_share_one_durable_job(
    workspace: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    from contextunity.forge.workspace import service as tools

    (workspace / "packages").mkdir()
    monkeypatch.setattr(tools, "get_config", lambda: _config(workspace))
    local_workspace = tools.current_workspace()
    monkeypatch.setattr(code_map_service, "_workspace", lambda: local_workspace)
    pending_results = await asyncio.gather(
        *[
            asyncio.to_thread(tools.code_map_query, operation="doctor", refresh="auto")
            for _ in range(32)
        ]
    )
    job_ids: set[str] = set()
    for pending in pending_results:
        assert pending.status in {"pending", "stale"}
        job_id = getattr(pending, "job_id", None)
        if job_id:
            job_ids.add(job_id)

    assert len(job_ids) == 1


def test_stale_code_map_reads_return_evidence_while_refresh_runs_out_of_band(
    workspace: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    from contextunity.forge.workspace import service as tools

    source = workspace / "packages" / "core" / "example.py"
    source.parent.mkdir(parents=True)
    source.write_text("def example() -> str:\n    return 'old'\n", encoding="utf-8")
    monkeypatch.setattr(tools, "get_config", lambda: _config(workspace))
    _build_code_map_for_test(tools)
    source.write_text("def example() -> str:\n    return 'new'\n", encoding="utf-8")

    stale = tools.code_map_query(operation="query", selector="example", refresh="never")
    pending = tools.code_map_query(operation="query", selector="example", refresh="auto")
    stale_inspect = tools.code_map_query(
        operation="inspect", selector="function:example", refresh="never"
    )
    pending_inspect = tools.code_map_query(
        operation="inspect", selector="function:example", refresh="auto"
    )

    assert stale.status == "stale"
    assert stale.index_state == "stale"
    assert stale.result_available is True
    assert stale.result["nodes"]
    assert pending.status == "pending"
    assert pending.index_state == "stale"
    assert pending.result_available is True
    assert pending.result["nodes"]
    assert pending.job_id
    assert stale_inspect.status == "stale"
    assert stale_inspect.result_available is True
    assert stale_inspect.result["source"] is None
    assert stale_inspect.result["source_status"] == "digest_mismatch"
    assert stale_inspect.result["relationships_status"] == "stale"
    assert pending_inspect.status == "pending"
    assert pending_inspect.result_available is True
    assert pending_inspect.result["source"] is None
    assert pending_inspect.result["source_status"] == "digest_mismatch"
    assert pending_inspect.job_id == pending.job_id


@pytest.mark.parametrize(("refresh", "expected_status"), [("never", "stale"), ("auto", "pending")])
def test_inspect_digest_race_updates_outer_freshness_and_refresh_receipt(
    workspace: Path,
    monkeypatch: pytest.MonkeyPatch,
    refresh: str,
    expected_status: str,
) -> None:
    from contextunity.forge.workspace import code_map_currentness
    from contextunity.forge.workspace import service as tools

    source = workspace / "packages/core/example.py"
    source.parent.mkdir(parents=True)
    source.write_text("def example() -> str:\n    return 'old'\n", encoding="utf-8")
    monkeypatch.setattr(tools, "get_config", lambda: _config(workspace))
    _build_code_map_for_test(tools)
    real_current = code_map_currentness.index_current

    def mutate_after_freshness_check(local_workspace: object, database: Path) -> bool:
        current = real_current(local_workspace, database)
        assert current is True
        source.write_text("def example() -> str:\n    return 'new'\n", encoding="utf-8")
        return current

    monkeypatch.setattr(code_map_currentness, "index_current", mutate_after_freshness_check)
    result = tools.code_map_query(
        operation="inspect",
        selector="function:example",
        refresh=refresh,
    )

    assert result.status == expected_status
    assert result.index_state == "stale"
    assert result.result_available is True
    assert result.result["source"] is None
    assert result.result["source_status"] == "digest_mismatch"
    if refresh == "auto":
        assert result.job_id


@pytest.mark.parametrize(
    ("refresh", "expected_status"),
    [("never", "stale"), ("auto", "pending")],
)
def test_inspect_source_capture_race_preserves_safe_result_without_unverified_bytes(
    workspace: Path,
    monkeypatch: pytest.MonkeyPatch,
    refresh: str,
    expected_status: str,
) -> None:
    import builtins

    from contextunity.forge.workspace import service as tools

    source = workspace / "packages/core/example.py"
    source.parent.mkdir(parents=True)
    source.write_text("def example() -> str:\n    return 'old'\n", encoding="utf-8")
    monkeypatch.setattr(tools, "get_config", lambda: _config(workspace))
    _build_code_map_for_test(tools)
    real_open = Path.open

    class MutatingReader:
        def __init__(self, handle: object) -> None:
            self.handle = handle

        def __enter__(self) -> MutatingReader:
            self.handle.__enter__()
            return self

        def __exit__(self, *args: object) -> object:
            return self.handle.__exit__(*args)

        def fileno(self) -> int:
            return self.handle.fileno()

        def read(self, size: int = -1) -> bytes:
            data = self.handle.read(size)
            with builtins.open(source, "w", encoding="utf-8") as replacement:
                replacement.write("def example() -> str:\n    return 'new'\n")
            return data

    def racing_open(path: Path, mode: str = "r", *args: object, **kwargs: object) -> object:
        handle = real_open(path, mode, *args, **kwargs)
        if path == source and mode == "rb":
            return MutatingReader(handle)
        return handle

    monkeypatch.setattr(Path, "open", racing_open)
    result = tools.code_map_query(
        operation="inspect",
        selector="function:example",
        refresh=refresh,
    )

    assert result.status == expected_status
    assert result.index_state == "stale"
    assert result.result["source"] is None
    assert result.result["source_status"] == "source_changed"
    if refresh == "auto":
        assert result.job_id


def test_refresh_enqueue_failure_never_blocks_a_stale_read(
    workspace: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    from contextunity.forge.mcp.write_contract import McpWriteContractUnavailableError
    from contextunity.forge.workspace import service as tools

    source = workspace / "packages" / "core" / "example.py"
    source.parent.mkdir(parents=True)
    source.write_text("def example() -> str:\n    return 'old'\n", encoding="utf-8")
    monkeypatch.setattr(tools, "get_config", lambda: _config(workspace))
    _build_code_map_for_test(tools)
    source.write_text("def example() -> str:\n    return 'new'\n", encoding="utf-8")

    def reject_refresh(*_args: object, **_kwargs: object) -> None:
        raise McpWriteContractUnavailableError()

    monkeypatch.setattr(code_map_service, "_enqueue_code_map_refresh", reject_refresh)

    result = tools.code_map_query(operation="query", selector="example", refresh="auto")

    assert result.status == "stale"
    assert result.result_available is True
    assert result.result["nodes"]
    assert result.refresh_warning_code == "MCP_WRITE_CONTRACT_UNAVAILABLE"


def test_workspace_identity_changes_when_repository_is_replaced_at_same_path(
    workspace: Path,
) -> None:
    from contextunity.forge.workspace.identity import resolve_workspace

    first = resolve_workspace(_config(workspace), cache_root=workspace.parent / ".cache")
    legacy_id = hashlib.sha256(
        f"{workspace.resolve()}\0{(workspace / '.git').resolve()}".encode()
    ).hexdigest()[:24]
    assert first.workspace_id == legacy_id
    shutil.rmtree(workspace / ".git")
    (workspace / ".git").mkdir()

    second = resolve_workspace(_config(workspace), cache_root=workspace.parent / ".cache")

    assert second.workspace_id != first.workspace_id
    assert second.cache_dir != first.cache_dir


def test_source_snapshot_is_descriptor_bound_bounded_and_ephemeral(tmp_path: Path) -> None:
    from contextunity.forge.workspace.source_snapshot import source_snapshot

    root = tmp_path / "repo"
    cache = tmp_path / "cache"
    source = root / "packages" / "core" / "example.py"
    source.parent.mkdir(parents=True)
    source.write_text("ok", encoding="utf-8")

    with source_snapshot(
        root,
        ["packages/core/example.py"],
        cache_dir=cache,
        max_files=1,
        max_file_bytes=2,
        max_total_bytes=2,
    ) as snapshot:
        copied = snapshot.root / "packages" / "core" / "example.py"
        assert copied.read_text(encoding="utf-8") == "ok"
        snapshot_root = snapshot.root
    assert not snapshot_root.exists()

    source.write_text("too large", encoding="utf-8")
    with pytest.raises(LocalEvidenceUnavailableError, match="byte bound"):
        with source_snapshot(
            root,
            ["packages/core/example.py"],
            cache_dir=cache,
            max_files=1,
            max_file_bytes=2,
            max_total_bytes=2,
        ):
            pass

    source.unlink()
    outside = tmp_path / "outside.py"
    outside.write_text("ok", encoding="utf-8")
    source.symlink_to(outside)
    with pytest.raises(LocalEvidenceInvalidArgumentError, match="symlink|regular"):
        with source_snapshot(
            root,
            ["packages/core/example.py"],
            cache_dir=cache,
            max_files=1,
            max_file_bytes=2,
            max_total_bytes=2,
        ):
            pass


@pytest.mark.parametrize(
    ("operation", "kwargs"),
    [
        ("doctor", {"selector": "ignored"}),
        ("doctor", {"depth": 2}),
        ("doctor", {"depth": 3}),
        ("doctor", {"with_rationale": False}),
        ("doctor", {"profile": "runtime"}),
        ("unwired", {"direction": "out"}),
        ("unwired", {"direction": "both"}),
        ("query", {"selector": "example", "direction": "out"}),
        ("slice", {"selector": "file:packages/core/example.py", "view": "full"}),
        ("slice", {"selector": "file:packages/core/example.py", "view": "summary"}),
        ("path", {"selector": "a", "selector_to": "b", "direction": "in"}),
        ("neighbors", {"selector": "a", "view": "paths-only"}),
        ("impact", {"selector": "a", "direction": "out"}),
        ("analyze", {"selector": "ignored", "analysis_sql": "SELECT id FROM nodes"}),
        ("overview", {"query_text": "ignored"}),
        ("overview", {"cursor": "ignored"}),
    ],
)
def test_code_map_query_rejects_irrelevant_parameters(
    workspace: Path,
    monkeypatch: pytest.MonkeyPatch,
    operation: str,
    kwargs: dict[str, object],
) -> None:
    from contextunity.forge.workspace import service as tools

    monkeypatch.setattr(tools, "get_config", lambda: _config(workspace))

    with pytest.raises(
        LocalEvidenceInvalidArgumentError,
        match="only valid|does not accept|not valid",
    ):
        tools.code_map_query(operation=operation, refresh="never", **kwargs)  # type: ignore[arg-type]


def test_workspace_rejects_symlinked_cache_root(
    workspace: Path,
    tmp_path: Path,
) -> None:
    from contextunity.core.exceptions import ConfigurationError

    from contextunity.forge.workspace.identity import resolve_workspace

    target = tmp_path / "cache-target"
    target.mkdir()
    cache_link = tmp_path / "cache-link"
    cache_link.symlink_to(target, target_is_directory=True)

    with pytest.raises(ConfigurationError, match="symlink"):
        resolve_workspace(_config(workspace), cache_root=cache_link)


def test_large_ignored_non_source_paths_do_not_exhaust_git_fingerprint_bound(
    workspace: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    from contextunity.forge.workspace.code_map import index_builder, index_model

    source = workspace / "packages" / "core" / "live.py"
    source.parent.mkdir(parents=True)
    source.write_text("VALUE = 1\n", encoding="utf-8")
    (workspace / ".gitignore").write_text("**/node_modules/\n", encoding="utf-8")
    _run_git(workspace, "add", ".gitignore", "packages/core/live.py")
    _run_git(workspace, "commit", "-m", "tracked source")
    ignored = workspace / "packages" / "core" / "node_modules" / ("dependency_" + "x" * 96 + ".py")
    ignored.parent.mkdir(parents=True)
    ignored.write_text("VALUE = 2\n", encoding="utf-8")
    monkeypatch.setattr(index_model, "MAX_GIT_STATUS_BYTES", 64)

    database = workspace / ".cache" / "code-map.sqlite"
    result = index_builder.build(workspace, database)

    assert result["status"] == "rebuilt"
    assert index_builder.is_current(workspace, database)


def test_code_map_git_prefilter_matches_case_insensitive_source_policy(workspace: Path) -> None:
    from contextunity.forge.workspace.code_map.index_model import worktree_fingerprint

    before = worktree_fingerprint(workspace)
    assert before is not None

    excluded = workspace / "packages" / "NODE_MODULES" / "ignored.py"
    excluded.parent.mkdir(parents=True)
    excluded.write_text("VALUE = 1\n", encoding="utf-8")
    assert worktree_fingerprint(workspace) == before

    source = workspace / "packages" / "ROOT.PY"
    source.write_text("VALUE = 1\n", encoding="utf-8")
    changed = worktree_fingerprint(workspace)
    assert changed is not None
    assert changed != before


def test_git_reads_disable_repository_fsmonitor_helper(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    from contextunity.forge.workspace import workspace_git

    captured: list[tuple[list[str], dict[str, str]]] = []

    def fake_popen(command: object, **kwargs: object) -> SimpleNamespace:
        env = kwargs.get("env")
        assert isinstance(env, dict)
        captured.append((list(command), env))
        return SimpleNamespace()

    monkeypatch.setattr(workspace_git.subprocess, "Popen", fake_popen)
    monkeypatch.setattr(workspace_git, "_read_bounded_process", lambda *_args, **_kwargs: b"")

    workspace_git.run_git(tmp_path, "status", "--porcelain=v1", "-z")

    command, env = captured[0]
    assert "core.fsmonitor=false" in command
    assert "core.untrackedCache=false" in command
    assert f"core.hooksPath={os.devnull}" in command
    assert "GIT_DIR" not in env
    assert env.get("GIT_OPTIONAL_LOCKS") == "0"


def test_checkpoint_git_status_is_rejected_during_bounded_capture(
    workspace: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    from contextunity.forge.workspace import code_map_request
    from contextunity.forge.workspace import service as tools

    for index in range(8):
        path = workspace / "docs" / f"very-long-untracked-document-{index}.md"
        path.parent.mkdir(exist_ok=True)
        path.write_text("# bounded\n", encoding="utf-8")
    monkeypatch.setattr(tools, "get_config", lambda: _config(workspace))
    monkeypatch.setattr(code_map_request, "_MAX_CHANGED_SET_GIT_BYTES", 64)

    with pytest.raises(LocalEvidenceUnavailableError, match="bounded readable"):
        tools.session_checkpoint(refresh_code_map="skip", refresh_docs="skip")


def test_code_map_git_capture_rejects_eligible_output_over_budget(
    workspace: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    from contextunity.forge.workspace.code_map import index_model

    source = workspace / "packages" / ("eligible_" + "x" * 96 + ".py")
    source.parent.mkdir()
    source.write_text("VALUE = 1\n", encoding="utf-8")
    monkeypatch.setattr(index_model, "MAX_GIT_STATUS_BYTES", 32)

    with pytest.raises(LocalEvidenceUnavailableError, match="changed set exceeds"):
        index_model.worktree_fingerprint(workspace)


def test_ignored_eligible_source_mutation_invalidates_code_map(workspace: Path) -> None:
    from contextunity.forge.workspace.code_map import index_builder

    source = workspace / "services" / "ignored.py"
    source.parent.mkdir()
    (workspace / ".gitignore").write_text("services/ignored.py\n", encoding="utf-8")
    source.write_text("VALUE = 1\n", encoding="utf-8")
    database = workspace / ".cache" / "code-map.sqlite"
    index_builder.build(workspace, database)
    assert index_builder.is_current(workspace, database)

    source.write_text("VALUE = 2\n", encoding="utf-8")

    assert not index_builder.is_current(workspace, database)


def test_git_freshness_check_does_not_rediscover_or_rehash_full_corpus(
    workspace: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    from contextunity.forge.workspace.code_map import index_builder

    source = workspace / "packages" / "core" / "example.py"
    source.parent.mkdir(parents=True)
    source.write_text("def example(): return True\n", encoding="utf-8")
    database = workspace / ".cache" / "code-map.sqlite"
    index_builder.build(workspace, database)

    monkeypatch.setattr(
        index_builder,
        "discover_source_files",
        lambda _root: pytest.fail("Git freshness check must not scan the complete corpus"),
    )
    monkeypatch.setattr(
        index_builder,
        "corpus_hash",
        lambda _root, _paths: pytest.fail("Git freshness check must not hash the corpus"),
    )

    assert index_builder.is_current(workspace, database) is True


def test_code_map_never_opens_legacy_architecture_cache(
    workspace: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    from contextunity.forge.workspace import service as tools

    source = workspace / "packages" / "core" / "example.py"
    source.parent.mkdir(parents=True)
    source.write_text("def example() -> str:\n    return 'ok'\n", encoding="utf-8")
    monkeypatch.setattr(tools, "get_config", lambda: _config(workspace))
    local_workspace = tools.current_workspace()
    legacy = local_workspace.cache_dir / "architecture-index.sqlite"
    legacy.parent.mkdir(parents=True, exist_ok=True)
    legacy.write_bytes(b"not a sqlite database")

    database = _build_code_map_for_test(tools)

    assert database.name == "code-map.sqlite"
    assert database.is_file()
    assert legacy.read_bytes() == b"not a sqlite database"


def test_code_map_query_rejects_malformed_backend_result_with_canonical_name(
    workspace: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    from contextunity.forge.workspace import service as tools
    from contextunity.forge.workspace.exceptions import LocalEvidenceInvariantError

    source = workspace / "packages" / "core" / "example.py"
    source.parent.mkdir(parents=True)
    source.write_text("def example() -> str:\n    return 'ok'\n", encoding="utf-8")
    monkeypatch.setattr(tools, "get_config", lambda: _config(workspace))
    _build_code_map_for_test(tools)
    monkeypatch.setattr(code_map_query_owner.index_queries, "query", lambda *_args, **_kwargs: [])

    with pytest.raises(LocalEvidenceInvariantError, match="Code Map returned a non-JSON result"):
        tools.code_map_query(operation="query", selector="example")


def test_code_map_query_rejects_operation_result_that_exceeds_its_contract(
    workspace: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    from contextunity.forge.workspace import service as tools

    source = workspace / "packages" / "core" / "example.py"
    source.parent.mkdir(parents=True)
    source.write_text("def example() -> str:\n    return 'ok'\n", encoding="utf-8")
    monkeypatch.setattr(tools, "get_config", lambda: _config(workspace))
    _build_code_map_for_test(tools)
    monkeypatch.setattr(
        code_map_query_owner.index_queries,
        "query",
        lambda *_args, **_kwargs: {"nodes": [{}] * 3, "edges": []},
    )

    with pytest.raises(LocalEvidenceInvariantError, match="exceeded"):
        tools.code_map_query(operation="query", selector="example", limit=2)


def test_code_map_query_returns_missing_diagnostic_when_refresh_is_never(
    workspace: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    from contextunity.forge.workspace import service as tools

    (workspace / "packages").mkdir()
    monkeypatch.setattr(tools, "get_config", lambda: _config(workspace))

    result = tools.code_map_query(operation="doctor", refresh="never")

    assert result.status == "stale"
    assert result.index_state == "missing"
    assert result.result_available is False
    assert result.result == {
        "status": "stale",
        "database_state": "missing",
        "refresh_required": True,
    }


@pytest.mark.asyncio
async def test_missing_code_map_is_exposed_as_structured_mcp_read_result(
    workspace: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    from contextunity.forge.mcp import server
    from contextunity.forge.workspace import service as tools

    (workspace / "packages").mkdir()
    monkeypatch.setattr(tools, "get_config", lambda: _config(workspace))
    monkeypatch.setattr(
        server, "_get_forge_config", lambda: SimpleNamespace(workspace_tools_enabled=True)
    )
    local_server = server.create_local_mcp()

    result = await local_server.call_tool(
        "code_map_query",
        {"operation": "doctor", "refresh": "never"},
    )

    assert result.structured_content is not None
    payload = result.structured_content["result"]
    assert isinstance(payload, dict)
    assert payload["status"] == "stale"
    assert payload["index_state"] == "missing"
    assert payload["result_available"] is False


@pytest.mark.asyncio
@pytest.mark.parametrize("error_type", [RuntimeError, TypeError, ValueError])
async def test_unexpected_mcp_error_details_remain_masked(
    workspace: Path,
    monkeypatch: pytest.MonkeyPatch,
    error_type: type[Exception],
) -> None:
    from fastmcp.exceptions import ToolError

    from contextunity.forge.mcp import server
    from contextunity.forge.workspace import service as tools

    source = workspace / "packages" / "core" / "example.py"
    source.parent.mkdir(parents=True)
    source.write_text("def example() -> str:\n    return 'ok'\n", encoding="utf-8")
    monkeypatch.setattr(tools, "get_config", lambda: _config(workspace))
    _build_code_map_for_test(tools)
    monkeypatch.setattr(
        code_map_query_owner.index_queries,
        "doctor",
        lambda *_args, **_kwargs: (_ for _ in ()).throw(error_type("secret detail")),
    )
    monkeypatch.setattr(
        server, "_get_forge_config", lambda: SimpleNamespace(workspace_tools_enabled=True)
    )
    local_server = server.create_local_mcp()

    with pytest.raises(ToolError) as captured:
        await local_server.call_tool(
            "code_map_query",
            {"operation": "doctor", "refresh": "never"},
        )

    assert str(captured.value) == "Error calling tool 'code_map_query'"
    assert "secret detail" not in str(captured.value)


@pytest.mark.asyncio
async def test_workspace_config_gate_removes_checkout_tools(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    from contextunity.forge.mcp import server

    monkeypatch.setattr(
        server, "_get_forge_config", lambda: SimpleNamespace(workspace_tools_enabled=False)
    )
    disabled_server = server.create_local_mcp()

    names = {tool.name for tool in await disabled_server.list_tools()}
    assert "code_map_build" not in names
    assert "ast_grep_search" not in names
    assert "session_checkpoint" not in names
    assert "get_workspace_job_status" not in names
    assert "subscribe_workspace_job" not in names
    assert "read_workspace_job_events" not in names
    assert "acknowledge_workspace_job_events" not in names


@pytest.mark.asyncio
async def test_checkout_tools_are_registered_only_on_local_stdio_server() -> None:
    from contextunity.forge.mcp import server

    remote_names = {tool.name for tool in await server.mcp.list_tools()}
    local_names = {tool.name for tool in await server.local_mcp.list_tools()}

    expected_local = {
        "code_map_build",
        "code_map_explain",
        "code_map_inspect",
        "code_map_impact",
        "code_map_overview",
        "code_map_analyze",
        "search_docs",
        "get_doc",
        "code_map_query",
        "ast_grep_search",
        "session_checkpoint",
        "get_workspace_job_status",
        "subscribe_workspace_job",
        "read_workspace_job_events",
        "acknowledge_workspace_job_events",
        "worktree",
    }
    assert not (remote_names & expected_local)
    assert expected_local <= local_names
    assert "worktree" not in remote_names
    assert "worktree" in local_names
    assert {"traverse_cell_graph"} <= remote_names
    assert {"traverse_cell_graph"} <= local_names
    mutation_tools = {"create_cell_edges", "revise_cell_edges"}
    assert mutation_tools.isdisjoint(remote_names)
    assert mutation_tools.isdisjoint(local_names)
    assert {"architecture_build", "architecture_query"}.isdisjoint(local_names)


def test_doc_job_mcp_status_sanitizes_persisted_worker_error(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    from contextunity.forge.lab.mcp.tools import doc_job_tools

    def status(_job_id: str) -> dict[str, object]:
        return {
            "job_id": "00000000-0000-0000-0000-000000000001",
            "status": "failed",
            "files_total": 1,
            "files_completed": 0,
            "files_failed": 1,
            "error": "secret=/tmp/private/token",
        }

    monkeypatch.setattr(doc_job_tools, "read_doc_job_status", status)

    status = doc_job_tools.get_doc_job_status("00000000-0000-0000-0000-000000000001")

    assert status.error_code == "FORGE_DOC_JOB_FAILED"
    assert status.error == "Documentation job failed; inspect local worker logs"
    assert "secret" not in status.model_dump_json()
    assert status.failure_reason == "unknown_failure"


def test_doc_job_mcp_status_exposes_allowlisted_failure_reason(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    from contextunity.forge.lab.mcp.tools import doc_job_tools

    monkeypatch.setattr(
        doc_job_tools,
        "read_doc_job_status",
        lambda _job_id: {
            "job_id": "00000000-0000-0000-0000-000000000001",
            "status": "failed",
            "files_total": 1,
            "files_completed": 0,
            "files_failed": 1,
            "error": "source_revision_changed",
        },
    )

    status = doc_job_tools.get_doc_job_status("00000000-0000-0000-0000-000000000001")

    assert status.failure_reason == "source_revision_changed"
    assert status.error_code == "FORGE_DOC_JOB_FAILED"


def test_doc_job_mcp_status_projects_only_successor_metadata(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    from contextunity.forge.lab.mcp.tools import doc_job_tools

    monkeypatch.setattr(
        doc_job_tools,
        "read_doc_job_status",
        lambda _job_id: {
            "job_id": "00000000-0000-0000-0000-000000000001",
            "status": "superseded",
            "files_total": 1,
            "files_completed": 0,
            "files_failed": 0,
            "error": None,
            "successor_job_id": "00000000-0000-0000-0000-000000000002",
            "successor_state": "queued",
        },
    )

    status = doc_job_tools.get_doc_job_status("00000000-0000-0000-0000-000000000001")

    assert status.status == "superseded"
    assert status.successor_job_id == "00000000-0000-0000-0000-000000000002"
    assert status.successor_state == "queued"
    assert "content" not in status.model_dump()


def test_doc_job_mcp_status_does_not_report_recovery_as_failure(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    from contextunity.forge.lab.mcp.tools import doc_job_tools

    monkeypatch.setattr(
        doc_job_tools,
        "read_doc_job_status",
        lambda _job_id: {
            "job_id": "00000000-0000-0000-0000-000000000001",
            "status": "queued",
            "files_total": 1,
            "files_completed": 0,
            "files_failed": 0,
            "error": "lease_recovered",
        },
    )

    status = doc_job_tools.get_doc_job_status("00000000-0000-0000-0000-000000000001")

    assert status.error_code is None
    assert status.error is None
    assert status.failure_reason is None


@pytest.mark.asyncio
async def test_contextunity_tool_metadata_is_concise_and_actionable() -> None:
    from contextunity.forge.mcp import server

    tools = {tool.name: tool for tool in await server.local_mcp.list_tools()}
    expected_read_only = {
        "get_doc_job_status",
        "ast_grep_search",
        "search_docs",
        "get_doc",
    }
    expected_mutating = {
        "enqueue_doc_refresh",
        "enqueue_doc_delete",
        "enqueue_doc_rename",
        "code_map_build",
        "code_map_explain",
        "code_map_inspect",
        "code_map_impact",
        "code_map_overview",
        "code_map_analyze",
        "code_map_query",
        "session_checkpoint",
        "worktree",
    }
    expected_destructive = {
        "enqueue_doc_refresh",
        "enqueue_doc_delete",
        "enqueue_doc_rename",
        "session_checkpoint",
        "worktree",
    }
    expected_idempotent = expected_read_only

    for name in expected_read_only | expected_mutating:
        tool = tools[name]
        assert tool.title
        assert tool.description and 80 <= len(tool.description) <= 520
        assert tool.annotations is not None
        annotations = tool.annotations.model_dump(by_alias=True, exclude_none=True)
        assert annotations["title"] == tool.title
        assert annotations["readOnlyHint"] is (name in expected_read_only)
        assert annotations["destructiveHint"] is (name in expected_destructive)
        assert annotations["idempotentHint"] is (name in expected_idempotent)
        assert annotations["openWorldHint"] is False
        assert all(
            property_schema.get("description")
            for property_schema in tool.parameters["properties"].values()
        )

    checkpoint = tools["session_checkpoint"]
    assert "reports other changed paths as unowned" in checkpoint.description
    expected_paths = checkpoint.parameters["properties"]["expected_paths"]
    assert "Up to 256" in expected_paths["description"]
    assert "$X" in tools["ast_grep_search"].description
    assert "return bounded job metadata immediately" in tools["code_map_build"].description
    assert "not architecture authority" in tools["code_map_query"].description
    assert "operation-specific parameters" in tools["code_map_explain"].description
    assert "digest-verified bounded source" in tools["code_map_inspect"].description
    assert "reverse impact" in tools["code_map_impact"].description
    assert "graph hotspots" in tools["code_map_overview"].description
    assert "sandboxed read-only" in tools["code_map_analyze"].description
    assert "does not run" in tools["enqueue_doc_refresh"].description
    wait_schema = tools["read_workspace_job_events"].parameters["properties"]["wait_ms"]
    from contextunity.forge.workspace.constants import MAX_EVENT_WAIT_MS

    assert wait_schema["maximum"] == MAX_EVENT_WAIT_MS


def test_code_map_aliases_bind_only_their_operation_parameters(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    from contextunity.forge.workspace import code_map_aliases
    from contextunity.forge.workspace import service as tools

    calls: list[dict[str, object]] = []

    def capture(**kwargs: object) -> object:
        calls.append(kwargs)
        return object()

    monkeypatch.setattr(code_map_aliases, "_query", capture)

    _ = tools.code_map_explain("file:services/forge/example.py", profile="contract")
    _ = tools.code_map_inspect("function:example", context_lines=30)
    _ = tools.code_map_impact("file:services/forge/example.py", profile="security")
    _ = tools.code_map_overview(component="services/forge", profile="release")
    _ = tools.code_map_analyze("SELECT kind, count(*) FROM nodes GROUP BY kind")

    assert calls == [
        {
            "operation": "explain",
            "selector": "file:services/forge/example.py",
            "depth": 3,
            "limit": 80,
            "profile": "contract",
            "refresh": "auto",
        },
        {
            "operation": "inspect",
            "selector": "function:example",
            "depth": 30,
            "limit": 40,
            "refresh": "auto",
        },
        {
            "operation": "impact",
            "selector": "file:services/forge/example.py",
            "depth": 3,
            "limit": 80,
            "view": "summary",
            "profile": "security",
            "refresh": "auto",
        },
        {
            "operation": "overview",
            "component": "services/forge",
            "path_prefix": None,
            "source_class": "production",
            "profile": "release",
            "limit": 40,
            "refresh": "auto",
        },
        {
            "operation": "analyze",
            "analysis_sql": "SELECT kind, count(*) FROM nodes GROUP BY kind",
            "limit": 50,
            "refresh": "auto",
        },
    ]


@pytest.mark.parametrize("path", ["../outside.py", "services/demo/node_modules/source.py"])
def test_ast_grep_rejects_unsafe_paths_before_starting_subprocess(
    path: str,
    workspace: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    from contextunity.forge.workspace import service as tools

    monkeypatch.setattr(tools, "get_config", lambda: _config(workspace))
    with pytest.raises(LocalEvidenceInvalidArgumentError, match="workspace-relative|allowlist"):
        tools.ast_grep_search(
            pattern="def $NAME($$$) -> $TYPE: $$$",
            language="python",
            paths=[path],
        )


def test_local_evidence_allows_source_namespaces_but_not_secret_artifacts() -> None:
    from contextunity.forge.workspace.checkpoint_admission import validate_expected_paths
    from contextunity.forge.workspace.identity import normalize_relative_path

    sources = {
        "services/shield/src/contextunity/shield/secrets/backend.py",
        "services/demo/secrets/credentials.py",
    }
    assert {
        normalize_relative_path(path, allow_secret_source_namespace=True) for path in sources
    } == sources
    assert validate_expected_paths(sorted(sources)) == sources
    with pytest.raises(LocalEvidenceInvalidArgumentError, match="allowlist"):
        normalize_relative_path("services/demo/secrets/credentials.py")
    with pytest.raises(LocalEvidenceInvalidArgumentError, match="allowlist"):
        validate_expected_paths(["services/demo/secrets/credentials.json"])


def test_ast_grep_broad_root_prunes_blocked_dependencies_and_keeps_shield_source(
    workspace: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    from contextunity.forge.workspace import service as tools

    shield_source = workspace / "services/shield/src/contextunity/shield/secrets/backend.py"
    shield_source.parent.mkdir(parents=True)
    shield_source.write_text("def load_secret() -> str:\n    return 'redacted'\n", encoding="utf-8")
    blocked_dependency = workspace / "services/demo/node_modules/vendor/ignored.py"
    blocked_dependency.parent.mkdir(parents=True)
    blocked_dependency.write_text("def ignored() -> None:\n    return None\n", encoding="utf-8")
    monkeypatch.setattr(tools, "get_config", lambda: _config(workspace))
    _build_code_map_for_test(tools)

    def assert_snapshot(
        command: list[str],
        *,
        cwd: Path,
        timeout_seconds: int,
        check: Callable[[], None] | None = None,
    ) -> tuple[bytes, bytes]:
        assert check is not None
        check()
        del command, timeout_seconds
        assert (cwd / shield_source.relative_to(workspace)).is_file()
        assert not (cwd / blocked_dependency.relative_to(workspace)).exists()
        return b"", b""

    monkeypatch.setattr(ast_search, "_run_ast_grep", assert_snapshot)
    result = tools.ast_grep_search(
        pattern="def $NAME($$$) -> $TYPE: $$$",
        language="python",
        paths=["services"],
    )
    assert result.paths == ["services"]


@pytest.mark.parametrize(
    "path_template",
    ["contextunity/services/demo", "worktrees/{worktree}/services/demo"],
)
def test_ast_grep_normalizes_known_checkout_prefixes(
    path_template: str,
    workspace: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    from contextunity.forge.workspace import service as tools

    source = workspace / "services/demo/example.py"
    source.parent.mkdir(parents=True)
    source.write_text("def sample() -> str:\n    return 'ok'\n", encoding="utf-8")
    monkeypatch.setattr(tools, "get_config", lambda: _config(workspace))
    _build_code_map_for_test(tools)

    result = tools.ast_grep_search(
        pattern="def $NAME($$$) -> $TYPE: $$$",
        language="python",
        paths=[path_template.format(worktree=workspace.name)],
    )

    assert result.paths == ["services/demo"]
    assert result.matches[0].path == "services/demo/example.py"


def test_ast_grep_rejects_foreign_worktree_prefix(
    workspace: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    from contextunity.forge.workspace import service as tools

    monkeypatch.setattr(tools, "get_config", lambda: _config(workspace))
    with pytest.raises(LocalEvidenceInvalidArgumentError, match="trusted checkout"):
        tools.ast_grep_search(
            pattern="def $NAME($$$): $$$",
            language="python",
            paths=["worktrees/other/services/demo"],
        )


def test_ast_grep_enforces_aggregate_file_bound_across_roots(
    workspace: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    from contextunity.forge.workspace import ast_search
    from contextunity.forge.workspace import service as tools

    for root_name in ("one", "two"):
        source = workspace / "services" / root_name / "example.py"
        source.parent.mkdir(parents=True)
        source.write_text("def sample() -> None:\n    return None\n", encoding="utf-8")
    monkeypatch.setattr(tools, "get_config", lambda: _config(workspace))
    monkeypatch.setattr(ast_search, "_MAX_AST_INPUT_FILES", 1)

    with pytest.raises(LocalEvidenceUnavailableError, match="file bound"):
        tools.ast_grep_search(
            pattern="def $NAME($$$): $$$",
            language="python",
            paths=["services/one", "services/two"],
        )


def test_ast_grep_returns_bounded_structural_matches(
    workspace: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    from contextunity.forge.workspace import service as tools

    source = workspace / "services" / "demo" / "example.py"
    source.parent.mkdir(parents=True)
    source.write_text("def sample() -> str:\n    return 'ok'\n", encoding="utf-8")
    monkeypatch.setattr(tools, "get_config", lambda: _config(workspace))
    _build_code_map_for_test(tools)

    result = tools.ast_grep_search(
        pattern="def $NAME($$$) -> $TYPE: $$$",
        language="python",
        paths=["services/demo"],
    )

    assert result.match_count == 1
    assert result.matches[0].path == "services/demo/example.py"


def test_ast_grep_construct_enriches_match_with_smallest_current_symbol(
    workspace: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    from contextunity.forge.workspace import service as tools

    source = workspace / "services" / "demo" / "example.py"
    source.parent.mkdir(parents=True)
    source.write_text(
        """
def audit_trace(function):
    return function

@audit_trace
def publish(client, event_name: str) -> None:
    client.publish_event(event_name)

class Publisher:
    pass
""".lstrip(),
        encoding="utf-8",
    )
    monkeypatch.setattr(tools, "get_config", lambda: _config(workspace))
    database = _build_code_map_for_test(tools)

    result = tools.ast_grep_search(
        construct="call",
        name="client.publish_event",
        language="python",
        paths=["services/demo"],
    )

    assert result.code_map_index_state == "current"
    assert len(result.index_fingerprint) == 64
    match = result.matches[0]
    assert match.symbol is not None
    assert match.symbol.selector.endswith(".publish")
    assert match.symbol.line == 5
    assert match.symbol.end_line == 6
    function_result = tools.ast_grep_search(
        construct="function",
        name="publish",
        language="python",
        paths=["services/demo"],
    )
    class_result = tools.ast_grep_search(
        construct="class",
        name="Publisher",
        language="python",
        paths=["services/demo"],
    )
    assert function_result.match_count == 1
    assert class_result.match_count == 1
    with sqlite3.connect(database) as connection:
        row = connection.execute(
            "SELECT line, end_line FROM nodes WHERE qualname LIKE '%.publish'"
        ).fetchone()
    assert row == (5, 6)


def test_ast_grep_rejects_mixed_or_invalid_construct_contract(
    workspace: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    from contextunity.forge.workspace import service as tools

    monkeypatch.setattr(tools, "get_config", lambda: _config(workspace))
    with pytest.raises(LocalEvidenceInvalidArgumentError, match="either pattern or construct"):
        tools.ast_grep_search(
            pattern="$X()",
            construct="call",
            name="target",
            language="python",
        )
    with pytest.raises(LocalEvidenceInvalidArgumentError, match="dotted identifier"):
        tools.ast_grep_search(construct="call", name="target()", language="python")


def test_discover_indexes_parameters_qualified_calls_decorators_and_literals(
    workspace: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    from contextunity.forge.workspace import service as tools

    source = workspace / "services" / "demo" / "searchable.py"
    source.parent.mkdir(parents=True)
    source.write_text(
        """
def audit_trace(function):
    return function

@audit_trace
def publish(client, rare_parameter: str) -> None:
    client.publish_event("revision_marker", rare_parameter)
""".lstrip(),
        encoding="utf-8",
    )
    monkeypatch.setattr(tools, "get_config", lambda: _config(workspace))
    _build_code_map_for_test(tools)

    for query in ("rare_parameter", "client.publish_event", "audit_trace", "revision_marker"):
        response = tools.code_map_query(
            operation="discover",
            query_text=query,
            refresh="never",
        )
        assert response.status == "ready"
        assert any(
            candidate["qualname"].endswith(".publish")
            for candidate in response.result["candidates"]
        )


def test_ast_grep_long_match_returns_complete_line_preview(
    workspace: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    from contextunity.forge.workspace import service as tools

    source = workspace / "services" / "demo" / "large.py"
    source.parent.mkdir(parents=True)
    body = "\n".join(f"    field_{index} = {index}" for index in range(30))
    source.write_text(f"class Large:\n{body}\n", encoding="utf-8")
    monkeypatch.setattr(tools, "get_config", lambda: _config(workspace))
    _build_code_map_for_test(tools)

    result = tools.ast_grep_search(
        pattern="class $NAME",
        language="python",
        paths=["services/demo/large.py"],
    )

    match = result.matches[0]
    assert match.text_truncated is True
    assert match.text.splitlines() == [
        "class Large:",
        "    field_0 = 0",
        "    field_1 = 1",
        "    field_2 = 2",
        "    field_3 = 3",
        "    field_4 = 4",
        "    field_5 = 5",
        "    field_6 = 6",
        "…",
    ]


def test_ast_grep_rejects_in_worktree_symlink_before_starting_subprocess(
    workspace: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    from contextunity.forge.workspace import service as tools

    source = workspace / "services" / "demo" / "source.py"
    source.parent.mkdir(parents=True)
    source.write_text("def sample() -> str:\n    return 'ok'\n", encoding="utf-8")
    (source.parent / "alias.py").symlink_to(source)
    monkeypatch.setattr(tools, "get_config", lambda: _config(workspace))
    monkeypatch.setattr(
        ast_search,
        "_run_ast_grep",
        lambda *_args, **_kwargs: pytest.fail("symlink must reject before subprocess"),
    )

    with pytest.raises(LocalEvidenceInvalidArgumentError, match="symlink"):
        tools.ast_grep_search(
            pattern="def $NAME($$$) -> $TYPE: $$$",
            language="python",
            paths=["services/demo/alias.py"],
        )


class _FakeAstGrepProcess:
    def __init__(
        self,
        *,
        output: bytes = b"",
        error: bytes = b"",
        timeout: bool = False,
        return_code: int = 0,
    ) -> None:
        self.stdout = BytesIO(output)
        self.stderr = BytesIO(error)
        self._timeout = timeout
        self._return_code = return_code
        self.killed = False

    def wait(self, timeout: int | None = None) -> int:
        if self._timeout and not self.killed:
            raise subprocess.TimeoutExpired("ast-grep", timeout)
        return -9 if self.killed else self._return_code

    def kill(self) -> None:
        self.killed = True


def test_ast_grep_rejects_intermediate_symlink_before_starting_subprocess(
    workspace: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    from contextunity.forge.workspace import service as tools

    target = workspace / "services" / "real-demo"
    target.mkdir(parents=True)
    (target / "source.py").write_text("def sample() -> str:\n    return 'ok'\n", encoding="utf-8")
    (workspace / "services" / "demo").symlink_to(target, target_is_directory=True)
    monkeypatch.setattr(tools, "get_config", lambda: _config(workspace))
    monkeypatch.setattr(
        ast_search,
        "_run_ast_grep",
        lambda *_args, **_kwargs: pytest.fail("symlink must reject before subprocess"),
    )

    with pytest.raises(LocalEvidenceInvalidArgumentError, match="symlink"):
        tools.ast_grep_search(
            pattern="def $NAME($$$) -> $TYPE: $$$",
            language="python",
            paths=["services/demo/source.py"],
        )


class _StuckAstGrepReader:
    def __init__(self, *_args: object, **_kwargs: object) -> None:
        self.join_timeout: float | None = None

    def start(self) -> None:
        return None

    def join(self, timeout: float | None = None) -> None:
        self.join_timeout = timeout

    def is_alive(self) -> bool:
        return True


def test_ast_grep_rejects_unclosed_reader_without_partial_output(
    workspace: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:

    process = _FakeAstGrepProcess()
    monkeypatch.setattr(ast_search.subprocess, "Popen", lambda *_args, **_kwargs: process)
    monkeypatch.setattr(ast_search.threading, "Thread", _StuckAstGrepReader)

    with pytest.raises(LocalEvidenceInvariantError, match="output stream did not close"):
        ast_search._run_ast_grep(["ast-grep", "run"], cwd=workspace, timeout_seconds=1)


def test_ast_grep_timeout_kills_the_fixed_subprocess(
    workspace: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:

    process = _FakeAstGrepProcess(timeout=True)
    monkeypatch.setattr(ast_search.subprocess, "Popen", lambda *_args, **_kwargs: process)

    with pytest.raises(LocalEvidenceUnavailableError, match="timed out after 1s"):
        ast_search._run_ast_grep(["ast-grep", "run"], cwd=workspace, timeout_seconds=1)

    assert process.killed is True


def test_ast_grep_oversized_output_rejects_without_partial_success(
    workspace: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:

    process = _FakeAstGrepProcess(output=b"x" * (code_map_response._MAX_OUTPUT_BYTES + 1))
    monkeypatch.setattr(ast_search.subprocess, "Popen", lambda *_args, **_kwargs: process)

    with pytest.raises(LocalEvidenceInvariantError, match="output exceeded"):
        ast_search._run_ast_grep(["ast-grep", "run"], cwd=workspace, timeout_seconds=1)

    assert process.killed is False


def test_ast_grep_nonzero_exit_is_unavailable_without_stderr_leak(
    workspace: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:

    process = _FakeAstGrepProcess(
        error=b"internal path /secret/token",
        return_code=7,
    )
    monkeypatch.setattr(ast_search.subprocess, "Popen", lambda *_args, **_kwargs: process)

    with pytest.raises(LocalEvidenceUnavailableError) as captured:
        ast_search._run_ast_grep(["ast-grep", "run"], cwd=workspace, timeout_seconds=1)

    assert "secret" not in str(captured.value)


def test_ast_grep_pattern_rejection_is_typed_without_stderr_leak(
    workspace: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:

    process = _FakeAstGrepProcess(
        error=b"PatternError: invalid pattern near /secret/token",
        return_code=2,
    )
    monkeypatch.setattr(ast_search.subprocess, "Popen", lambda *_args, **_kwargs: process)

    with pytest.raises(LocalEvidenceInvalidArgumentError) as captured:
        ast_search._run_ast_grep(["ast-grep", "run"], cwd=workspace, timeout_seconds=1)

    assert "secret" not in str(captured.value)


def test_ast_grep_no_match_exit_is_an_empty_success(
    workspace: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:

    process = _FakeAstGrepProcess(return_code=1)
    monkeypatch.setattr(ast_search.subprocess, "Popen", lambda *_args, **_kwargs: process)

    assert ast_search._run_ast_grep(["ast-grep", "run"], cwd=workspace, timeout_seconds=1) == (
        b"",
        b"",
    )


def test_ast_grep_oversized_stderr_rejects_without_partial_success(
    workspace: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:

    process = _FakeAstGrepProcess(error=b"x" * (code_map_response._MAX_OUTPUT_BYTES + 1))
    monkeypatch.setattr(ast_search.subprocess, "Popen", lambda *_args, **_kwargs: process)

    with pytest.raises(LocalEvidenceInvariantError, match="output exceeded"):
        ast_search._run_ast_grep(["ast-grep", "run"], cwd=workspace, timeout_seconds=1)

    assert process.killed is False


def test_session_checkpoint_enqueues_changed_docs_once_and_reuses_receipt(
    workspace: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    from contextunity.forge.workspace import service as tools

    doc = workspace / "docs" / "architecture" / "local-evidence.md"
    doc.parent.mkdir(parents=True)
    doc.write_text("# Local evidence\n", encoding="utf-8")
    calls: list[list[str]] = []

    def enqueue(
        *,
        paths: list[str] | None = None,
        deleted_source_paths: list[str] | None = None,
        service: str | None = None,
        force: bool = False,
        workspace: object | None = None,
    ) -> dict[str, str]:
        assert service is None
        assert force is False
        assert paths is not None
        calls.append(paths)
        return enqueue_doc_refresh(
            paths=paths, deleted_source_paths=deleted_source_paths, workspace=workspace
        )

    enqueue_doc_refresh = checkpoint_admission.enqueue_doc_refresh

    monkeypatch.setattr(tools, "get_config", lambda: _config(workspace))
    monkeypatch.setattr(checkpoint_admission, "enqueue_doc_refresh", enqueue)

    first = tools.session_checkpoint()
    second = tools.session_checkpoint()

    expected = f"{workspace.name}/docs/architecture/local-evidence.md"
    assert first.documentation.status == "queued"
    assert len(first.documentation.job_ids) == 1
    _assert_accepted_documentation_receipt(tools, first)
    assert calls == [[expected]]
    assert second.reused is True
    assert second.documentation.job_ids == first.documentation.job_ids


def test_session_checkpoint_aligns_service_markdown_refresh_and_deletion(
    workspace: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    from contextunity.forge.workspace import service as tools

    service_docs = workspace / "services" / "brain"
    service_docs.mkdir(parents=True)
    removed = service_docs / "removed.md"
    removed.write_text("# Removed\n", encoding="utf-8")
    _run_git(workspace, "add", "services")
    _run_git(workspace, "commit", "-m", "service docs")
    removed.unlink()
    (service_docs / "README.md").write_text("# Brain\n", encoding="utf-8")
    calls: list[dict[str, list[str]]] = []
    enqueue_doc_refresh = checkpoint_admission.enqueue_doc_refresh

    def enqueue(
        *, paths: list[str], deleted_source_paths: list[str], workspace: object
    ) -> dict[str, object]:
        calls.append({"paths": paths, "deleted_source_paths": deleted_source_paths})
        return enqueue_doc_refresh(
            paths=paths, deleted_source_paths=deleted_source_paths, workspace=workspace
        )

    monkeypatch.setattr(tools, "get_config", lambda: _config(workspace))
    monkeypatch.setattr(checkpoint_admission, "enqueue_doc_refresh", enqueue)

    receipt = tools.session_checkpoint()

    assert receipt.documentation.status == "queued"
    assert calls == [
        {
            "paths": [f"{workspace.name}/services/brain/README.md"],
            "deleted_source_paths": ["services/brain/removed.md"],
        }
    ]

    _assert_accepted_documentation_receipt(tools, receipt)


def test_session_checkpoint_batches_docs_at_queue_boundary(
    workspace: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    from contextunity.forge.workspace import service as tools

    docs_root = workspace / "docs" / "batch"
    docs_root.mkdir(parents=True)
    for index in range(65):
        (docs_root / f"{index}.md").write_text(f"# {index}\n", encoding="utf-8")
    calls: list[dict[str, list[str]]] = []
    enqueue_doc_refresh = checkpoint_admission.enqueue_doc_refresh

    def enqueue(
        *, paths: list[str], deleted_source_paths: list[str], workspace: object
    ) -> dict[str, str]:
        assert len(paths) + len(deleted_source_paths) <= 64
        calls.append({"paths": paths, "deleted_source_paths": deleted_source_paths})
        return enqueue_doc_refresh(
            paths=paths, deleted_source_paths=deleted_source_paths, workspace=workspace
        )

    monkeypatch.setattr(tools, "get_config", lambda: _config(workspace))
    monkeypatch.setattr(checkpoint_admission, "enqueue_doc_refresh", enqueue)

    receipt = tools.session_checkpoint()

    assert receipt.documentation.status == "queued"
    assert len(receipt.documentation.job_ids) == 2
    assert [len(call["paths"]) for call in calls] == [64, 1]
    assert all(call["deleted_source_paths"] == [] for call in calls)

    _assert_accepted_documentation_receipt(tools, receipt)


def test_session_checkpoint_projects_multiple_jobs_and_subscriptions(
    workspace: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    from contextunity.forge.jobs.contracts import DOCS_REFRESH_KIND
    from contextunity.forge.workspace import service as tools

    docs_root = workspace / "docs" / "batch"
    docs_root.mkdir(parents=True)
    for index in range(65):
        (docs_root / f"{index}.md").write_text(f"# {index}\n", encoding="utf-8")

    monkeypatch.setattr(tools, "get_config", lambda: _config(workspace))
    local_workspace = tools.current_workspace()
    repository = open_job_repository(local_workspace)
    sequence = 0

    def enqueue(
        *, paths: list[str], deleted_source_paths: list[str], workspace: object
    ) -> dict[str, str]:
        nonlocal sequence
        sequence += 1
        queued = repository.enqueue(
            workspace_id=local_workspace.workspace_id,
            kind=DOCS_REFRESH_KIND,
            resource_key=f"checkpoint-batch-{sequence}",
            revision=f"revision-{sequence}",
            payload={"paths": paths, "deleted_source_paths": deleted_source_paths},
        )
        return {
            "job_id": queued["job_id"],
            "status": queued["state"],
            "sequence": queued["sequence"],
            "revision": queued["revision"],
        }

    monkeypatch.setattr(checkpoint_admission, "enqueue_doc_refresh", enqueue)

    first = tools.session_checkpoint()

    assert first.terminal_state == "pending"
    assert first.changed_path_count == 65
    assert len(first.changed_paths) == 64
    assert first.changed_paths_truncated is True
    assert len(first.jobs) == 2
    assert len(first.documentation.job_ids) == 2
    assert len(first.documentation.subscription_ids) == 2
    assert all(job.subscription_id for job in first.jobs)
    first_subscription_ids = {job.subscription_id for job in first.jobs}
    with sqlite3.connect(repository.database) as connection:
        connection.execute("UPDATE forge_job_subscriptions SET expires_at=0")

    for index in range(2):
        claim = repository.claim(
            workspace_id=local_workspace.workspace_id,
            owner=f"checkpoint-test-{index}",
        )
        assert claim is not None
        repository.complete(claim, result_code="documentation_updated")

    second = tools.session_checkpoint()

    assert second.reused is True
    assert second.terminal_state == "succeeded"
    assert {job.state for job in second.jobs} == {"succeeded"}
    assert second.documentation.job_ids == first.documentation.job_ids
    assert len(second.documentation.subscription_ids) == 2
    second_subscription_ids = {job.subscription_id for job in second.jobs}
    assert None not in second_subscription_ids
    assert first_subscription_ids.isdisjoint(second_subscription_ids)
    assert set(second.documentation.subscription_ids) == second_subscription_ids


def test_session_checkpoint_retains_accepted_job_ids_after_later_batch_failure(
    workspace: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    from contextunity.forge.workspace import service as tools

    enqueue_doc_refresh = checkpoint_admission.enqueue_doc_refresh
    docs_root = workspace / "docs" / "batch"
    docs_root.mkdir(parents=True)
    for index in range(65):
        (docs_root / f"{index}.md").write_text(f"# {index}\n", encoding="utf-8")
    calls = 0

    def enqueue(
        *, paths: list[str], deleted_source_paths: list[str], workspace: object
    ) -> dict[str, str]:
        nonlocal calls
        assert len(paths) + len(deleted_source_paths) <= 64
        calls += 1
        if calls == 2:
            raise LocalEvidenceUnavailableError("queue unavailable")
        return enqueue_doc_refresh(
            paths=paths, deleted_source_paths=deleted_source_paths, workspace=workspace
        )

    monkeypatch.setattr(tools, "get_config", lambda: _config(workspace))
    monkeypatch.setattr(checkpoint_admission, "enqueue_doc_refresh", enqueue)

    receipt = tools.session_checkpoint()

    assert receipt.documentation.status == "blocked"
    assert len(receipt.documentation.job_ids) == 1
    assert calls == 2
    assert any("FORGE_LOCAL_EVIDENCE_UNAVAILABLE" in blocker for blocker in receipt.blockers)


def test_session_checkpoint_never_splits_rename_pair_at_batch_boundary(
    workspace: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    from contextunity.forge.workspace import service as tools

    docs_root = workspace / "docs" / "batch"
    docs_root.mkdir(parents=True)
    enqueue_doc_refresh = checkpoint_admission.enqueue_doc_refresh
    for index in range(63):
        (docs_root / f"{index}.md").write_text(f"# {index}\n", encoding="utf-8")
    old_doc = workspace / "docs" / "old.md"
    old_doc.write_text("# Old\n", encoding="utf-8")
    _run_git(workspace, "add", "docs")
    _run_git(workspace, "commit", "-m", "documents")
    for index in range(63):
        (docs_root / f"{index}.md").write_text(f"# changed {index}\n", encoding="utf-8")
    old_doc.rename(workspace / "docs" / "new.md")
    _run_git(workspace, "add", "-A")
    calls: list[dict[str, list[str]]] = []

    def enqueue(
        *, paths: list[str], deleted_source_paths: list[str], workspace: object
    ) -> dict[str, str]:
        calls.append({"paths": paths, "deleted_source_paths": deleted_source_paths})
        if len(calls) == 2:
            raise LocalEvidenceUnavailableError("queue unavailable")
        return enqueue_doc_refresh(
            paths=paths, deleted_source_paths=deleted_source_paths, workspace=workspace
        )

    monkeypatch.setattr(tools, "get_config", lambda: _config(workspace))
    monkeypatch.setattr(checkpoint_admission, "enqueue_doc_refresh", enqueue)

    receipt = tools.session_checkpoint()

    new_path = f"{workspace.name}/docs/new.md"
    assert receipt.documentation.status == "blocked"
    assert len(receipt.documentation.job_ids) == 1
    assert len(calls[0]["paths"]) == 63
    assert new_path not in calls[0]["paths"]
    assert calls[0]["deleted_source_paths"] == []
    assert calls[1] == {"paths": [new_path], "deleted_source_paths": ["docs/old.md"]}
    _assert_accepted_documentation_receipt(tools, receipt)


@pytest.mark.parametrize(
    "expected_paths",
    [
        [f"docs/{index}.md" for index in range(257)],
        ["docs/" + "x" * 509],
    ],
)
def test_session_checkpoint_bounds_expected_path_allowlist(
    workspace: Path,
    monkeypatch: pytest.MonkeyPatch,
    expected_paths: list[str],
) -> None:
    from contextunity.forge.workspace import service as tools

    monkeypatch.setattr(tools, "get_config", lambda: _config(workspace))

    with pytest.raises(LocalEvidenceInvalidArgumentError, match="expected_paths"):
        tools.session_checkpoint(expected_paths=expected_paths)


def test_session_checkpoint_key_includes_selected_paths_and_refresh_options(
    workspace: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    from contextunity.forge.workspace import service as tools

    first_doc = workspace / "docs" / "architecture" / "first.md"
    second_doc = workspace / "docs" / "architecture" / "second.md"
    first_doc.parent.mkdir(parents=True)
    first_doc.write_text("# First\n", encoding="utf-8")
    second_doc.write_text("# Second\n", encoding="utf-8")
    enqueue_doc_refresh = checkpoint_admission.enqueue_doc_refresh
    calls: list[list[str]] = []

    def enqueue(
        *,
        paths: list[str] | None = None,
        deleted_source_paths: list[str] | None = None,
        service: str | None = None,
        force: bool = False,
        workspace: object | None = None,
    ) -> dict[str, str]:
        assert paths is not None
        calls.append(paths)
        return enqueue_doc_refresh(
            paths=paths, deleted_source_paths=deleted_source_paths, workspace=workspace
        )

    monkeypatch.setattr(tools, "get_config", lambda: _config(workspace))
    monkeypatch.setattr(checkpoint_admission, "enqueue_doc_refresh", enqueue)

    first = tools.session_checkpoint(expected_paths=["docs/architecture/first.md"])
    second = tools.session_checkpoint(expected_paths=["docs/architecture/second.md"])

    assert first.reused is False
    assert second.reused is False
    assert calls == [
        [f"{workspace.name}/docs/architecture/first.md"],
        [f"{workspace.name}/docs/architecture/second.md"],
    ]

    _assert_accepted_documentation_receipt(tools, first)
    _assert_accepted_documentation_receipt(tools, second)


def test_session_checkpoint_receipt_changes_when_dirty_document_content_changes(
    workspace: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    from contextunity.forge.workspace import service as tools

    doc = workspace / "docs" / "architecture" / "mutable.md"
    doc.parent.mkdir(parents=True)
    doc.write_text("# First\n", encoding="utf-8")
    calls: list[list[str]] = []

    enqueue_doc_refresh = checkpoint_admission.enqueue_doc_refresh

    def enqueue(
        *, paths: list[str], deleted_source_paths: list[str], workspace: object
    ) -> dict[str, str]:
        calls.append(paths)
        return enqueue_doc_refresh(
            paths=paths, deleted_source_paths=deleted_source_paths, workspace=workspace
        )

    monkeypatch.setattr(tools, "get_config", lambda: _config(workspace))
    monkeypatch.setattr(checkpoint_admission, "enqueue_doc_refresh", enqueue)

    first = tools.session_checkpoint(refresh_code_map="skip")
    doc.write_text("# Second\n", encoding="utf-8")
    second = tools.session_checkpoint(refresh_code_map="skip")

    assert first.changed_set_fingerprint != second.changed_set_fingerprint
    assert second.reused is False
    assert len(calls) == 2
    _assert_accepted_documentation_receipt(tools, first)
    _assert_accepted_documentation_receipt(tools, second)


def test_session_checkpoint_skips_secret_like_git_path_without_blocking_allowed_work(
    workspace: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    from contextunity.forge.workspace import service as tools

    (workspace / ".env.local").write_text("TOKEN=secret", encoding="utf-8")
    doc = workspace / "docs" / "allowed.md"
    doc.parent.mkdir(parents=True)
    doc.write_text("# Allowed\n", encoding="utf-8")
    monkeypatch.setattr(tools, "get_config", lambda: _config(workspace))
    monkeypatch.setattr(
        checkpoint_admission,
        "enqueue_doc_refresh",
        _enqueue_documentation_durably([]),
    )

    receipt = tools.session_checkpoint(expected_paths=["docs/allowed.md"], refresh_code_map="skip")

    assert receipt.documentation.status == "queued"
    assert ".env.local" in receipt.unowned_paths

    _assert_accepted_documentation_receipt(tools, receipt)


def test_session_checkpoint_key_includes_refresh_policy(
    workspace: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    from contextunity.forge.workspace import service as tools

    doc = workspace / "docs" / "architecture" / "local-evidence.md"
    doc.parent.mkdir(parents=True)
    doc.write_text("# Local evidence\n", encoding="utf-8")
    enqueue_doc_refresh = checkpoint_admission.enqueue_doc_refresh
    calls: list[list[str]] = []

    def enqueue(
        *,
        paths: list[str] | None = None,
        deleted_source_paths: list[str] | None = None,
        service: str | None = None,
        force: bool = False,
        workspace: object | None = None,
    ) -> dict[str, str]:
        assert paths is not None
        calls.append(paths)
        return enqueue_doc_refresh(
            paths=paths, deleted_source_paths=deleted_source_paths, workspace=workspace
        )

    monkeypatch.setattr(tools, "get_config", lambda: _config(workspace))
    monkeypatch.setattr(checkpoint_admission, "enqueue_doc_refresh", enqueue)

    skipped = tools.session_checkpoint(refresh_docs="skip")
    queued = tools.session_checkpoint(refresh_docs="auto")

    assert skipped.documentation.status == "skipped"
    assert queued.reused is False
    assert queued.documentation.status == "queued"
    assert len(calls) == 1

    _assert_accepted_documentation_receipt(tools, queued)


@pytest.mark.parametrize(
    ("queue_outcome", "blocker_code"),
    [
        (
            LocalEvidenceInvariantError("queue unavailable"),
            "FORGE_LOCAL_EVIDENCE_INVARIANT",
        ),
        (
            LocalEvidenceUnavailableError("queue unavailable"),
            "FORGE_LOCAL_EVIDENCE_UNAVAILABLE",
        ),
        ({}, "FORGE_LOCAL_EVIDENCE_INVARIANT"),
        ({"job_id": "job-1", "status": "rejected"}, "FORGE_LOCAL_EVIDENCE_INVARIANT"),
    ],
    ids=["invariant-error", "unavailable-error", "malformed-receipt", "rejected-status"],
)
def test_session_checkpoint_blocks_doc_queue_rejection_without_false_success(
    workspace: Path,
    monkeypatch: pytest.MonkeyPatch,
    queue_outcome: Exception | dict[str, str],
    blocker_code: str,
) -> None:
    from contextunity.forge.workspace import service as tools

    doc = workspace / "docs" / "architecture" / "local-evidence.md"
    doc.parent.mkdir(parents=True)
    doc.write_text("# Local evidence\n", encoding="utf-8")
    monkeypatch.setattr(tools, "get_config", lambda: _config(workspace))

    def reject_documentation_queue(**_kwargs: object) -> dict[str, str]:
        if isinstance(queue_outcome, Exception):
            raise queue_outcome
        return queue_outcome

    monkeypatch.setattr(checkpoint_admission, "enqueue_doc_refresh", reject_documentation_queue)

    receipt = tools.session_checkpoint()

    assert receipt.documentation.status == "blocked"
    assert receipt.documentation.job_ids == []
    assert any(blocker_code in blocker for blocker in receipt.blockers)


@pytest.mark.parametrize(
    ("code_map_error", "blocker_code"),
    [
        (OSError("index unavailable"), "FORGE_LOCAL_EVIDENCE_UNAVAILABLE"),
        (LocalEvidenceInvariantError("corpus_hash"), "FORGE_LOCAL_EVIDENCE_INVARIANT"),
    ],
    ids=["os-error", "invariant-error"],
)
def test_session_checkpoint_returns_partial_receipt_after_code_map_failure(
    workspace: Path,
    monkeypatch: pytest.MonkeyPatch,
    code_map_error: Exception,
    blocker_code: str,
) -> None:
    from contextunity.forge.workspace import checkpoint_service
    from contextunity.forge.workspace import service as tools

    source = workspace / "services" / "demo" / "example.py"
    source.parent.mkdir(parents=True)
    source.write_text("def sample() -> str:\n    return 'ok'\n", encoding="utf-8")
    doc = workspace / "docs" / "architecture" / "local-evidence.md"
    doc.parent.mkdir(parents=True)
    doc.write_text("# Local evidence\n", encoding="utf-8")
    monkeypatch.setattr(tools, "get_config", lambda: _config(workspace))

    def reject_refresh(
        _workspace: LocalWorkspace,
        *,
        force: bool = False,
        bypass_debounce: bool = False,
    ) -> object:
        del force, bypass_debounce
        raise code_map_error

    def queue_checkpoint_code_map(
        local_workspace: LocalWorkspace,
        *,
        selected_paths: list[str],
        refresh_code_map: Literal["auto", "force", "skip"],
        consumer_key: str,
    ) -> tuple[CheckpointCodeMap, list[CheckpointJob], list[str]]:
        return checkpoint_admission.queue_checkpoint_code_map(
            local_workspace,
            selected_paths=selected_paths,
            refresh_code_map=refresh_code_map,
            consumer_key=consumer_key,
            enqueue_refresh=reject_refresh,
        )

    monkeypatch.setattr(
        checkpoint_service,
        "queue_checkpoint_code_map",
        queue_checkpoint_code_map,
    )
    monkeypatch.setattr(
        checkpoint_admission,
        "enqueue_doc_refresh",
        _enqueue_documentation_durably([]),
    )

    receipt = tools.session_checkpoint()

    assert receipt.code_map.status == "blocked"
    assert receipt.documentation.status == "queued"
    assert any(blocker_code in blocker for blocker in receipt.blockers)
    _assert_accepted_documentation_receipt(tools, receipt)


def test_session_checkpoint_converts_typed_code_map_failure_to_blocker(
    workspace: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    from contextunity.forge.workspace import checkpoint_service
    from contextunity.forge.workspace import service as tools

    source = workspace / "services" / "demo" / "example.py"
    source.parent.mkdir(parents=True)
    source.write_text("def sample() -> str:\n    return 'ok'\n", encoding="utf-8")
    monkeypatch.setattr(tools, "get_config", lambda: _config(workspace))

    def queue_checkpoint_code_map(
        local_workspace: LocalWorkspace,
        *,
        selected_paths: list[str],
        refresh_code_map: Literal["auto", "force", "skip"],
        consumer_key: str,
    ) -> tuple[CheckpointCodeMap, list[CheckpointJob], list[str]]:
        return checkpoint_admission.queue_checkpoint_code_map(
            local_workspace,
            selected_paths=selected_paths,
            refresh_code_map=refresh_code_map,
            consumer_key=consumer_key,
            enqueue_refresh=lambda *_args, **_kwargs: (_ for _ in ()).throw(
                LocalEvidenceInvariantError("broken map")
            ),
        )

    monkeypatch.setattr(checkpoint_service, "queue_checkpoint_code_map", queue_checkpoint_code_map)

    receipt = tools.session_checkpoint(refresh_docs="skip")

    assert receipt.code_map.status == "blocked"
    assert receipt.blockers == ["Code Map refresh failed: FORGE_LOCAL_EVIDENCE_INVARIANT"]


def test_session_checkpoint_enqueues_code_map_without_claiming_freshness(
    workspace: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    from contextunity.forge.workspace import service as tools

    source = workspace / "services" / "demo" / "example.py"
    source.parent.mkdir(parents=True)
    source.write_text("def sample() -> str:\n    return 'ok'\n", encoding="utf-8")
    monkeypatch.setattr(tools, "get_config", lambda: _config(workspace))
    monkeypatch.setattr(
        code_map_query_owner.index_builder,
        "build",
        lambda *_args, **_kwargs: pytest.fail("checkpoint must not build synchronously"),
    )

    receipt = tools.session_checkpoint()

    assert receipt.code_map.status == "queued"
    assert receipt.code_map.job_id is not None
    assert receipt.code_map.doctor_ok is None
    assert receipt.terminal_state == "pending"


def test_session_checkpoint_enqueues_mixed_doc_refresh_and_delete(
    workspace: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    from contextunity.forge.workspace import service as tools

    deleted_doc = workspace / "docs" / "architecture" / "deleted.md"
    deleted_doc.parent.mkdir(parents=True)
    deleted_doc.write_text("# Deleted\n", encoding="utf-8")
    _run_git(workspace, "add", "docs/architecture/deleted.md")
    _run_git(workspace, "commit", "-m", "document")
    deleted_doc.unlink()
    current_doc = workspace / "docs" / "architecture" / "current.md"
    current_doc.write_text("# Current\n", encoding="utf-8")
    calls: list[dict[str, object]] = []
    enqueue_doc_refresh = _enqueue_documentation_durably(calls)
    monkeypatch.setattr(tools, "get_config", lambda: _config(workspace))
    monkeypatch.setattr(
        checkpoint_admission,
        "enqueue_doc_refresh",
        enqueue_doc_refresh,
    )

    receipt = tools.session_checkpoint()

    assert receipt.documentation.status == "queued"
    _assert_accepted_documentation_receipt(tools, receipt)
    assert receipt.documentation.deleted_source_paths == ["docs/architecture/deleted.md"]
    queued_workspace = calls[0].pop("workspace")
    assert getattr(queued_workspace, "root") == workspace
    assert calls == [
        {
            "paths": [f"{workspace.name}/docs/architecture/current.md"],
            "deleted_source_paths": ["docs/architecture/deleted.md"],
        }
    ]


def test_session_checkpoint_enqueues_doc_rename_as_cleanup_and_refresh(
    workspace: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    from contextunity.forge.workspace import service as tools

    old_doc = workspace / "docs" / "architecture" / "old.md"
    old_doc.parent.mkdir(parents=True)
    old_doc.write_text("# Old\n", encoding="utf-8")
    _run_git(workspace, "add", "docs/architecture/old.md")
    _run_git(workspace, "commit", "-m", "document")
    new_doc = workspace / "docs" / "architecture" / "new.md"
    _run_git(workspace, "mv", "docs/architecture/old.md", "docs/architecture/new.md")
    calls: list[dict[str, object]] = []
    enqueue_doc_refresh = _enqueue_documentation_durably(calls)
    monkeypatch.setattr(tools, "get_config", lambda: _config(workspace))
    monkeypatch.setattr(
        checkpoint_admission,
        "enqueue_doc_refresh",
        enqueue_doc_refresh,
    )

    receipt = tools.session_checkpoint()

    assert receipt.documentation.status == "queued"
    assert receipt.documentation.paths == [f"{workspace.name}/docs/architecture/new.md"]
    assert receipt.documentation.deleted_source_paths == ["docs/architecture/old.md"]
    queued_workspace = calls[0].pop("workspace")
    assert getattr(queued_workspace, "root") == workspace
    assert calls == [
        {
            "paths": [f"{workspace.name}/docs/architecture/new.md"],
            "deleted_source_paths": ["docs/architecture/old.md"],
        }
    ]
    assert new_doc.is_file()


def test_session_checkpoint_enqueues_deleted_docs_through_cleanup_queue(
    workspace: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    from contextunity.forge.workspace import service as tools

    doc = workspace / "docs" / "architecture" / "local-evidence.md"
    doc.parent.mkdir(parents=True)
    doc.write_text("# Local evidence\n", encoding="utf-8")
    _run_git(workspace, "add", "docs/architecture/local-evidence.md")
    _run_git(workspace, "commit", "-m", "document")
    doc.unlink()
    calls: list[dict[str, object]] = []
    enqueue_doc_refresh = _enqueue_documentation_durably(calls)
    monkeypatch.setattr(tools, "get_config", lambda: _config(workspace))
    monkeypatch.setattr(
        checkpoint_admission,
        "enqueue_doc_refresh",
        enqueue_doc_refresh,
    )

    receipt = tools.session_checkpoint()

    assert receipt.documentation.status == "queued"
    assert receipt.documentation.paths == []
    assert receipt.documentation.deleted_source_paths == ["docs/architecture/local-evidence.md"]
    queued_workspace = calls[0].pop("workspace")
    assert getattr(queued_workspace, "root") == workspace
    assert calls == [{"paths": [], "deleted_source_paths": ["docs/architecture/local-evidence.md"]}]


@pytest.mark.parametrize("extension", [".md", ".py", ".proto", ".yaml", ".yml"])
@pytest.mark.parametrize("action", ["changed", "deleted", "renamed"])
def test_session_checkpoint_admits_all_document_source_extensions(
    workspace: Path,
    monkeypatch: pytest.MonkeyPatch,
    extension: str,
    action: str,
) -> None:
    from contextunity.forge.workspace import service as tools

    path = f"docs/architecture/current{extension}"
    original_path = f"docs/architecture/original{extension}"
    current = workspace / path
    original = workspace / original_path
    current.parent.mkdir(parents=True)
    if action == "deleted":
        original.write_text("content\n", encoding="utf-8")
        _run_git(workspace, "add", original_path)
        _run_git(workspace, "commit", "-m", "document")
        original.unlink()
    elif action == "renamed":
        original.write_text("content\n", encoding="utf-8")
        _run_git(workspace, "add", original_path)
        _run_git(workspace, "commit", "-m", "document")
        _run_git(workspace, "mv", original_path, path)
    else:
        current.write_text("content\n", encoding="utf-8")
    calls: list[dict[str, object]] = []
    enqueue_doc_refresh = _enqueue_documentation_durably(calls)
    monkeypatch.setattr(tools, "get_config", lambda: _config(workspace))
    monkeypatch.setattr(
        checkpoint_admission,
        "enqueue_doc_refresh",
        enqueue_doc_refresh,
    )

    receipt = tools.session_checkpoint()

    expected_path = f"{workspace.name}/{path}"
    assert receipt.documentation.status == "queued"
    assert receipt.documentation.paths == ([] if action == "deleted" else [expected_path])
    assert receipt.documentation.deleted_source_paths == (
        [original_path] if action in {"deleted", "renamed"} else []
    )
    assert calls[0].pop("workspace").root == workspace


def test_session_checkpoint_ignores_unsupported_document_source_extension(
    workspace: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    from contextunity.forge.workspace import service as tools

    unsupported = workspace / "docs" / "architecture" / "ignored.txt"
    unsupported.parent.mkdir(parents=True)
    unsupported.write_text("content\n", encoding="utf-8")
    monkeypatch.setattr(tools, "get_config", lambda: _config(workspace))
    monkeypatch.setattr(
        checkpoint_admission,
        "enqueue_doc_refresh",
        lambda **_kwargs: pytest.fail("unsupported document source must not queue"),
    )

    receipt = tools.session_checkpoint()

    assert receipt.documentation.status == "skipped"
    assert receipt.documentation.paths == []
    assert receipt.documentation.deleted_source_paths == []


def test_session_checkpoint_rebuilds_source_index_and_queues_document_refresh(
    workspace: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    from contextunity.forge.workspace import service as tools

    source = workspace / "services" / "demo" / "example.py"
    source.parent.mkdir(parents=True)
    source.write_text("def sample() -> str:\n    return 'ok'\n", encoding="utf-8")

    monkeypatch.setattr(tools, "get_config", lambda: _config(workspace))
    calls: list[dict[str, object]] = []
    monkeypatch.setattr(
        checkpoint_admission,
        "enqueue_doc_refresh",
        _enqueue_documentation_durably(calls),
    )

    receipt = tools.session_checkpoint()

    assert receipt.code_map.status == "queued"
    assert receipt.code_map.job_id is not None
    assert receipt.code_map.doctor_ok is None
    assert receipt.documentation.status == "queued"
    assert receipt.documentation.paths == [f"{workspace.name}/services/demo/example.py"]
    assert calls[0].pop("workspace").root == workspace
    assert receipt.terminal_state == "pending"

    _assert_accepted_documentation_receipt(tools, receipt)


@pytest.mark.parametrize(
    ("durable_state", "terminal_state"),
    [("queued", "pending"), ("running", "pending"), ("succeeded", "succeeded")],
)
def test_session_checkpoint_projects_code_map_enqueue_status_race(
    workspace: Path, monkeypatch: pytest.MonkeyPatch, durable_state: str, terminal_state: str
) -> None:
    from contextunity.forge.workspace import checkpoint_service
    from contextunity.forge.workspace import service as tools
    from contextunity.forge.workspace.code_map import refresh_job

    source = workspace / "services" / "demo" / "example.py"
    source.parent.mkdir(parents=True)
    source.write_text("def sample() -> str:\n    return 'ok'\n", encoding="utf-8")
    monkeypatch.setattr(tools, "get_config", lambda: _config(workspace))
    local_workspace = tools.current_workspace()
    repository = open_job_repository(local_workspace)
    enqueue = refresh_job.enqueue_code_map_refresh

    def enqueue_then_transition(
        local: LocalWorkspace, *, force: bool = False, bypass_debounce: bool = False
    ) -> object:
        del bypass_debounce
        queued = enqueue(local, force=force, bypass_debounce=True)
        if durable_state == "queued":
            return queued
        claim = repository.claim(workspace_id=local_workspace.workspace_id, owner="checkpoint-race")
        assert claim is not None
        if durable_state == "succeeded":
            repository.complete(claim, result_code="rebuilt")
        return queued

    def queue_checkpoint_code_map(
        local_workspace: LocalWorkspace,
        *,
        selected_paths: list[str],
        refresh_code_map: Literal["auto", "force", "skip"],
        consumer_key: str,
    ) -> tuple[CheckpointCodeMap, list[CheckpointJob], list[str]]:
        return checkpoint_admission.queue_checkpoint_code_map(
            local_workspace,
            selected_paths=selected_paths,
            refresh_code_map=refresh_code_map,
            consumer_key=consumer_key,
            enqueue_refresh=enqueue_then_transition,
        )

    monkeypatch.setattr(checkpoint_service, "queue_checkpoint_code_map", queue_checkpoint_code_map)
    receipt = tools.session_checkpoint(refresh_docs="skip")

    assert receipt.code_map.status == "queued"
    assert receipt.jobs[0].state == durable_state
    assert receipt.terminal_state == terminal_state
    assert receipt.blockers == []


def test_session_checkpoint_blocks_inconsistent_code_map_durable_receipt(
    workspace: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    from contextunity.forge.workspace import checkpoint_service
    from contextunity.forge.workspace import service as tools
    from contextunity.forge.workspace.code_map import refresh_job

    source = workspace / "services" / "demo" / "example.py"
    source.parent.mkdir(parents=True)
    source.write_text("def sample() -> str:\n    return 'ok'\n", encoding="utf-8")
    monkeypatch.setattr(tools, "get_config", lambda: _config(workspace))
    enqueue = refresh_job.enqueue_code_map_refresh

    def enqueue_with_bad_sequence(
        local: LocalWorkspace, *, force: bool = False, bypass_debounce: bool = False
    ) -> dict[str, object]:
        queued = dict(enqueue(local, force=force, bypass_debounce=bypass_debounce))
        queued["sequence"] = int(queued["sequence"]) + 1
        return queued

    def queue_checkpoint_code_map(
        local_workspace: LocalWorkspace,
        *,
        selected_paths: list[str],
        refresh_code_map: Literal["auto", "force", "skip"],
        consumer_key: str,
    ) -> tuple[CheckpointCodeMap, list[CheckpointJob], list[str]]:
        return checkpoint_admission.queue_checkpoint_code_map(
            local_workspace,
            selected_paths=selected_paths,
            refresh_code_map=refresh_code_map,
            consumer_key=consumer_key,
            enqueue_refresh=enqueue_with_bad_sequence,
        )

    monkeypatch.setattr(checkpoint_service, "queue_checkpoint_code_map", queue_checkpoint_code_map)
    receipt = tools.session_checkpoint(refresh_docs="skip")

    assert receipt.code_map.status == "blocked"
    assert receipt.jobs == []
    assert receipt.blockers == ["Code Map refresh failed: FORGE_LOCAL_EVIDENCE_INVARIANT"]


def test_session_checkpoint_sanitizes_code_map_repository_failure(
    workspace: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    from contextunity.forge.jobs.errors import ForgeJobStorageError
    from contextunity.forge.workspace import checkpoint_admission
    from contextunity.forge.workspace import service as tools

    source = workspace / "services" / "demo" / "example.py"
    source.parent.mkdir(parents=True)
    source.write_text("def sample() -> str:\n    return 'ok'\n", encoding="utf-8")
    monkeypatch.setattr(tools, "get_config", lambda: _config(workspace))
    monkeypatch.setattr(
        checkpoint_admission,
        "open_job_repository",
        lambda _workspace: (_ for _ in ()).throw(ForgeJobStorageError("secret database path")),
    )

    receipt = tools.session_checkpoint(refresh_docs="skip")

    assert receipt.code_map.status == "blocked"
    assert receipt.blockers == ["Code Map refresh failed: FORGE_JOB_STORAGE"]


@pytest.mark.parametrize("durable_state", ["queued", "running", "succeeded"])
def test_session_checkpoint_projects_documentation_enqueue_status_race(
    workspace: Path, monkeypatch: pytest.MonkeyPatch, durable_state: str
) -> None:
    from contextunity.forge.workspace import service as tools

    doc = workspace / "docs" / "architecture" / "local-evidence.md"
    doc.parent.mkdir(parents=True)
    doc.write_text("# Local evidence\n", encoding="utf-8")
    monkeypatch.setattr(tools, "get_config", lambda: _config(workspace))
    local_workspace = tools.current_workspace()
    repository = open_job_repository(local_workspace)
    enqueue = checkpoint_admission.enqueue_doc_refresh

    def enqueue_then_transition(**kwargs: object) -> object:
        queued = enqueue(**kwargs)  # type: ignore[arg-type]
        if durable_state == "queued":
            return queued
        claim = repository.claim(workspace_id=local_workspace.workspace_id, owner="checkpoint-race")
        assert claim is not None
        if durable_state == "succeeded":
            repository.complete(claim, result_code="documentation_updated")
        return queued

    monkeypatch.setattr(checkpoint_admission, "enqueue_doc_refresh", enqueue_then_transition)
    receipt = tools.session_checkpoint(refresh_code_map="skip")

    assert receipt.documentation.status == "queued"
    assert receipt.jobs[0].state == durable_state
    assert receipt.terminal_state == ("pending" if durable_state != "succeeded" else "succeeded")
    assert receipt.blockers == []


@pytest.mark.parametrize("field", ["workspace_id", "kind", "sequence", "revision", "subscription"])
def test_session_checkpoint_blocks_inconsistent_documentation_durable_records(
    workspace: Path, monkeypatch: pytest.MonkeyPatch, field: str
) -> None:
    from contextunity.forge.jobs.repository import ForgeJobRepository
    from contextunity.forge.workspace import service as tools

    doc = workspace / "docs" / "architecture" / "local-evidence.md"
    doc.parent.mkdir(parents=True)
    doc.write_text("# Local evidence\n", encoding="utf-8")
    monkeypatch.setattr(tools, "get_config", lambda: _config(workspace))
    if field == "subscription":
        subscribe = ForgeJobRepository.subscribe

        def inconsistent_subscription(self: ForgeJobRepository, **kwargs: object) -> object:
            subscription = dict(subscribe(self, **kwargs))  # type: ignore[arg-type]
            subscription["job_id"] = "other-job"
            return subscription

        monkeypatch.setattr(ForgeJobRepository, "subscribe", inconsistent_subscription)
    else:
        status = ForgeJobRepository.status

        def inconsistent_status(self: ForgeJobRepository, **kwargs: object) -> object:
            durable = dict(status(self, **kwargs))  # type: ignore[arg-type]
            durable[field] = {
                "workspace_id": "other-workspace",
                "kind": "workspace.code_map.refresh.v1",
                "sequence": 0,
                "revision": "",
            }[field]
            return durable

        monkeypatch.setattr(ForgeJobRepository, "status", inconsistent_status)

    receipt = tools.session_checkpoint(refresh_code_map="skip")

    assert receipt.documentation.status == "blocked"
    assert receipt.documentation.job_ids == []
    assert receipt.jobs == []
    assert receipt.blockers == [
        "Documentation queue refresh failed: FORGE_LOCAL_EVIDENCE_INVARIANT"
    ]


def test_session_checkpoint_blocks_typed_documentation_repository_failure(
    workspace: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    from contextunity.forge.jobs.errors import ForgeJobStorageError
    from contextunity.forge.workspace import checkpoint_admission
    from contextunity.forge.workspace import service as tools

    doc = workspace / "docs" / "architecture" / "local-evidence.md"
    doc.parent.mkdir(parents=True)
    doc.write_text("# Local evidence\n", encoding="utf-8")
    monkeypatch.setattr(tools, "get_config", lambda: _config(workspace))

    def unavailable_repository(_workspace: object) -> object:
        raise ForgeJobStorageError("secret database path")

    monkeypatch.setattr(checkpoint_admission, "open_job_repository", unavailable_repository)
    receipt = tools.session_checkpoint(refresh_code_map="skip")

    assert receipt.documentation.status == "blocked"
    assert receipt.blockers == ["Documentation queue refresh failed: FORGE_JOB_STORAGE"]


def test_session_checkpoint_does_not_swallow_code_map_programming_error(
    workspace: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    from contextunity.forge.workspace import checkpoint_service
    from contextunity.forge.workspace import service as tools

    source = workspace / "services" / "demo" / "example.py"
    source.parent.mkdir(parents=True)
    source.write_text("def sample() -> str:\n    return 'ok'\n", encoding="utf-8")
    monkeypatch.setattr(tools, "get_config", lambda: _config(workspace))

    def programming_error(*_args: object, **_kwargs: object) -> object:
        raise KeyError("unexpected internal seam")

    monkeypatch.setattr(checkpoint_service, "queue_checkpoint_code_map", programming_error)

    with pytest.raises(KeyError, match="unexpected internal seam"):
        tools.session_checkpoint(refresh_docs="skip")


def test_worktree_manifest_list_and_init_are_portable(
    workspace: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    from contextunity.forge.workspace import identity
    from contextunity.forge.workspace import service as tools

    sibling = workspace.parent / "sibling"
    sibling.mkdir()
    runner = _same_common_dir_git((workspace, sibling), workspace / ".git")
    monkeypatch.setattr(identity, "run_git", runner)
    monkeypatch.setattr(tools, "get_config", lambda: _config(workspace))

    listed = tools.worktree(action="list")
    current = tools.current_workspace()

    assert listed.action == "list"
    assert {(item.root, item.state) for item in listed.worktrees} == {
        (str(workspace), "active"),
        (str(sibling), "uninitialized"),
    }
    assert (current.cache_dir / "workspace-manifest.json").stat().st_mode & 0o777 == 0o600

    initialized = tools.worktree(action="init", path=str(sibling))
    manifest = identity.workspace_manifest(
        identity.resolve_workspace_root(sibling, cache_root=workspace.parent / ".cache")
    )

    assert initialized.action == "init"
    assert initialized.worktree.state == "active"
    assert initialized.worktree.workspace_id == manifest.workspace_id
    assert initialized.worktree.workspace_id != current.workspace_id


def test_versioned_worktree_manifest_accepts_canonical_identity_across_readers(
    workspace: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """A normal same-common-dir Git worktree remains readable through every projection."""
    from contextunity.forge.workspace import identity
    from contextunity.forge.workspace import service as tools

    runner = _same_common_dir_git((workspace,), workspace / ".git")
    monkeypatch.setattr(identity, "run_git", runner)
    monkeypatch.setattr(tools, "get_config", lambda: _config(workspace))
    current = tools.current_workspace()

    manifest = identity.workspace_manifest(current)
    direct = identity.read_workspace_manifest(workspace.parent / ".cache", current.workspace_id)
    projected = identity.workspace_from_manifest(workspace.parent / ".cache", current.workspace_id)
    discovered = identity.discover_workspaces(current, cache_root=workspace.parent / ".cache")
    listed = tools.worktree(action="list")

    assert manifest == direct
    assert projected.root == workspace
    assert {(item.root, item.state) for item in discovered} == {(workspace, "active")}
    assert [(item.root, item.state) for item in listed.worktrees] == [(str(workspace), "active")]


@pytest.mark.parametrize("mutation", ("mode", "nlink", "root", "common_dir"))
@pytest.mark.parametrize(
    "reader",
    ("workspace_manifest", "read_workspace_manifest", "workspace_from_manifest", "discovery"),
)
def test_versioned_worktree_manifest_rejects_unsafe_identity_across_readers(
    workspace: Path,
    monkeypatch: pytest.MonkeyPatch,
    mutation: str,
    reader: str,
) -> None:
    """Every manifest reader rejects unsafe inode metadata and noncanonical paths."""
    from contextunity.core.exceptions import ConfigurationError

    from contextunity.forge.workspace import identity
    from contextunity.forge.workspace import service as tools

    runner = _same_common_dir_git((workspace,), workspace / ".git")
    monkeypatch.setattr(identity, "run_git", runner)
    monkeypatch.setattr(tools, "get_config", lambda: _config(workspace))
    current = tools.current_workspace()
    manifest = current.cache_dir / "workspace-manifest.json"
    if mutation == "mode":
        manifest.chmod(0o640)
    elif mutation == "nlink":
        os.link(manifest, manifest.with_name("workspace-manifest-link.json"))
    else:
        payload = json.loads(manifest.read_text(encoding="utf-8"))
        payload[mutation] = f"{payload[mutation]}/."
        manifest.write_text(
            json.dumps(payload, separators=(",", ":"), sort_keys=True) + "\n",
            encoding="utf-8",
        )

    with pytest.raises(ConfigurationError):
        if reader == "workspace_manifest":
            identity.workspace_manifest(current)
        elif reader == "read_workspace_manifest":
            identity.read_workspace_manifest(workspace.parent / ".cache", current.workspace_id)
        elif reader == "workspace_from_manifest":
            identity.workspace_from_manifest(workspace.parent / ".cache", current.workspace_id)
        else:
            identity.discover_workspaces(current, cache_root=workspace.parent / ".cache")


def test_worktree_rejects_irrelevant_and_foreign_action_fields(
    workspace: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    from contextunity.forge.workspace import identity
    from contextunity.forge.workspace import service as tools

    foreign = workspace.parent / "foreign"
    foreign.mkdir()
    monkeypatch.setattr(identity, "run_git", _same_common_dir_git((workspace,), workspace / ".git"))
    monkeypatch.setattr(tools, "get_config", lambda: _config(workspace))

    with pytest.raises(LocalEvidenceInvalidArgumentError):
        tools.worktree(action="list", workspace_id="0" * 24)
    with pytest.raises(LocalEvidenceInvalidArgumentError):
        tools.worktree(action="diff", workspace_id="0" * 24, other_workspace_id="0" * 24)
    with pytest.raises(LocalEvidenceInvalidArgumentError):
        tools.worktree(action="init", path=str(foreign))
    with pytest.raises(LocalEvidenceInvalidArgumentError):
        tools.worktree(action="purge", workspace_id="0" * 24)


@pytest.mark.parametrize(
    ("action", "kwargs"),
    [("init", {}), ("purge", {"workspace_id": "0" * 24})],
)
def test_worktree_mutations_require_a_write_contract_before_discovery(
    action: str, kwargs: dict[str, str], monkeypatch: pytest.MonkeyPatch
) -> None:
    from contextunity.forge.workspace import service as tools

    class ContractMismatch(Exception):
        pass

    def reject() -> None:
        raise ContractMismatch()

    monkeypatch.setattr(worktree_service, "require_local_mcp_write_contract", reject)
    monkeypatch.setattr(
        worktree_service,
        "_discovered_worktrees",
        lambda: pytest.fail("write-contract mismatch must not discover worktrees"),
    )

    with pytest.raises(ContractMismatch):
        cast(Callable[..., object], tools.worktree)(action=action, **kwargs)


def test_worktree_rejects_unsafe_manifest_and_malformed_porcelain(
    workspace: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    from contextunity.core.exceptions import ConfigurationError

    from contextunity.forge.workspace import identity
    from contextunity.forge.workspace import service as tools

    runner = _same_common_dir_git((workspace,), workspace / ".git")
    monkeypatch.setattr(identity, "run_git", runner)
    monkeypatch.setattr(tools, "get_config", lambda: _config(workspace))
    current = tools.current_workspace()
    manifest = current.cache_dir / "workspace-manifest.json"
    manifest.unlink()
    manifest.symlink_to(workspace / "outside-manifest")

    with pytest.raises(ConfigurationError):
        tools.worktree(action="list")

    manifest.unlink()
    identity.resolve_workspace_root(workspace, cache_root=workspace.parent / ".cache")

    def malformed(path: Path, *args: str, **kwargs: object) -> bytes:
        if args == ("worktree", "list", "--porcelain", "-z"):
            return b"worktree " + str(workspace).encode() + b"\0broken\0\0"
        return runner(path, *args, **kwargs)

    monkeypatch.setattr(identity, "run_git", malformed)
    with pytest.raises(ConfigurationError):
        tools.worktree(action="list")


def test_worktree_diff_compares_only_persisted_snapshots_and_fails_closed(
    workspace: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    from contextunity.forge.workspace import identity
    from contextunity.forge.workspace import service as tools
    from contextunity.forge.workspace.code_map import index_builder, index_model

    sibling = workspace.parent / "sibling"
    sibling.mkdir()
    runner = _same_common_dir_git((workspace, sibling), workspace / ".git")
    monkeypatch.setattr(identity, "run_git", runner)
    monkeypatch.setattr(index_model, "run_git", runner)
    monkeypatch.setattr(tools, "get_config", lambda: _config(workspace))
    for root, target in ((workspace, "target"), (sibling, "replacement")):
        source = root / "packages" / "core" / "example.py"
        source.parent.mkdir(parents=True)
        source.write_text(
            f"def {target}() -> None:\n    pass\n\ndef caller() -> None:\n    {target}()\n",
            encoding="utf-8",
        )

    base = tools.current_workspace()
    other = identity.resolve_workspace_root(sibling, cache_root=workspace.parent / ".cache")
    index_builder.build(base.root, base.cache_dir / "code-map.sqlite", force=True)
    index_builder.build(other.root, other.cache_dir / "code-map.sqlite", force=True)

    result = tools.worktree(
        action="diff",
        workspace_id=base.workspace_id,
        other_workspace_id=other.workspace_id,
        limit=1,
    )

    assert result.action == "diff"
    assert result.files.changed_count == 1
    assert result.nodes.added_count == result.nodes.removed_count == 1
    assert result.edges.added_count == result.edges.removed_count == 2
    assert result.truncated is True

    with sqlite3.connect(other.cache_dir / "code-map.sqlite") as connection:
        connection.execute("DELETE FROM metadata WHERE key = 'root'")
        connection.commit()
    with pytest.raises(LocalEvidenceUnavailableError):
        tools.worktree(
            action="diff",
            workspace_id=base.workspace_id,
            other_workspace_id=other.workspace_id,
        )
    (other.cache_dir / "code-map.sqlite").unlink()
    (other.cache_dir / "code-map.sqlite").symlink_to(base.cache_dir / "code-map.sqlite")
    with pytest.raises(LocalEvidenceUnavailableError):
        tools.worktree(
            action="diff",
            workspace_id=base.workspace_id,
            other_workspace_id=other.workspace_id,
        )
    (other.cache_dir / "code-map.sqlite").unlink()
    os.mkfifo(other.cache_dir / "code-map.sqlite")
    with pytest.raises(LocalEvidenceUnavailableError):
        tools.worktree(
            action="diff",
            workspace_id=base.workspace_id,
            other_workspace_id=other.workspace_id,
        )


@pytest.mark.parametrize("limit", [True, "1"])
def test_worktree_diff_rejects_non_integer_limit(limit: object) -> None:
    from contextunity.forge.workspace import service as tools

    with pytest.raises(LocalEvidenceInvalidArgumentError):
        cast(Callable[..., object], tools.worktree)(
            action="diff",
            workspace_id="0" * 24,
            other_workspace_id="1" * 24,
            limit=limit,
        )


def test_worktree_rejects_fifo_manifest_without_blocking(
    workspace: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    from contextunity.core.exceptions import ConfigurationError

    from contextunity.forge.workspace import identity
    from contextunity.forge.workspace import service as tools

    monkeypatch.setattr(identity, "run_git", _same_common_dir_git((workspace,), workspace / ".git"))
    monkeypatch.setattr(tools, "get_config", lambda: _config(workspace))
    manifest = tools.current_workspace().cache_dir / "workspace-manifest.json"
    manifest.unlink()
    os.mkfifo(manifest)

    with pytest.raises(ConfigurationError):
        tools.worktree(action="list")


def test_snapshot_diff_rejects_sql_bound_overflow_before_materializing(
    workspace: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    from contextunity.forge.workspace import service as tools
    from contextunity.forge.workspace import snapshot_diff

    source = workspace / "packages" / "core" / "example.py"
    source.parent.mkdir(parents=True)
    source.write_text("def example() -> None:\n    pass\n", encoding="utf-8")
    monkeypatch.setattr(tools, "get_config", lambda: _config(workspace))
    database = _build_code_map_for_test(tools)
    with sqlite3.connect(database) as connection:
        connection.executemany(
            "INSERT INTO files(path,digest,language,is_test,generated) VALUES(?,?,?,?,?)",
            [
                (f"overflow/{index}.py", "a" * 64, "python", 0, 0)
                for index in range(snapshot_diff._MAX_FILES + 1)
            ],
        )
        connection.commit()

    with pytest.raises(LocalEvidenceUnavailableError):
        snapshot_diff.snapshot_store(tools.current_workspace())


@pytest.mark.parametrize(
    "mutation",
    [
        "wrong_files_columns",
        "forged_edge_relations_table",
        "forged_edge_relations_view",
        "forged_nodes_name_index",
    ],
)
def test_snapshot_diff_rejects_forged_canonical_relation_layout(
    workspace: Path, monkeypatch: pytest.MonkeyPatch, mutation: str
) -> None:
    from contextunity.forge.workspace import service as tools
    from contextunity.forge.workspace import snapshot_diff

    source = workspace / "packages" / "core" / "example.py"
    source.parent.mkdir(parents=True)
    source.write_text("def example() -> None:\n    pass\n", encoding="utf-8")
    monkeypatch.setattr(tools, "get_config", lambda: _config(workspace))
    database = _build_code_map_for_test(tools)
    with sqlite3.connect(database) as connection:
        if mutation == "wrong_files_columns":
            connection.execute("DROP TABLE files")
            connection.execute("CREATE TABLE files(path TEXT PRIMARY KEY, digest TEXT NOT NULL)")
        elif mutation == "forged_edge_relations_table":
            connection.execute("DROP VIEW edge_relations")
            connection.execute(
                "CREATE TABLE edge_relations("
                "id INTEGER, src TEXT, dst TEXT, kind TEXT, path TEXT, line INTEGER, "
                "evidence TEXT, confidence TEXT, occurrence_count INTEGER)"
            )
        elif mutation == "forged_edge_relations_view":
            connection.execute("DROP VIEW edge_relations")
            connection.execute(
                "CREATE VIEW edge_relations AS "
                "SELECT edges.id, src.id AS src, dst.id AS dst, edges.kind, edges.path, "
                "edges.line, edges.evidence, edges.confidence, edges.occurrence_count "
                "FROM edges JOIN nodes AS src ON src.node_id = edges.src_node_id "
                "JOIN nodes AS dst ON dst.node_id = edges.dst_node_id WHERE 1 = 0"
            )
        else:
            connection.execute("DROP INDEX nodes_name")
            connection.execute("CREATE INDEX nodes_name ON nodes(qualname)")
        connection.commit()

    with pytest.raises(LocalEvidenceUnavailableError):
        snapshot_diff.snapshot_store(tools.current_workspace())


@pytest.mark.parametrize(
    ("retryable", "attempts", "error_type", "error_match", "expected_state", "result_code"),
    [
        pytest.param(
            True,
            1,
            LocalEvidenceUnavailableError,
            "purge job is retryable",
            "queued",
            None,
            id="scheduled-retry",
        ),
        pytest.param(
            True,
            3,
            LocalEvidenceUnavailableError,
            "purge job exhausted retryable attempts",
            "failed",
            "retry_exhausted",
            id="exhausted-operational-retry",
        ),
        pytest.param(
            False,
            1,
            LocalEvidenceInvalidArgumentError,
            "purge job did not complete",
            "failed",
            None,
            id="invalid-terminal-failure",
        ),
    ],
)
def test_worktree_purge_projects_repository_retry_terminal_state(
    workspace: Path,
    monkeypatch: pytest.MonkeyPatch,
    retryable: bool,
    attempts: int,
    error_type: type[Exception],
    error_match: str,
    expected_state: str,
    result_code: str | None,
) -> None:
    from contextunity.forge.jobs.contracts import WORKSPACE_PURGE_KIND, ClaimedJob
    from contextunity.forge.jobs.errors import ForgeJobHandlerError
    from contextunity.forge.jobs.registry import ForgeJobRegistry
    from contextunity.forge.jobs.repository import ForgeJobRepository
    from contextunity.forge.workspace import identity
    from contextunity.forge.workspace import service as tools

    sibling = workspace.parent / "orphan"
    sibling.mkdir()
    monkeypatch.setattr(
        identity,
        "run_git",
        _same_common_dir_git((workspace, sibling), workspace / ".git"),
    )
    monkeypatch.setattr(tools, "get_config", lambda: _config(workspace))
    _ = tools.current_workspace()
    orphan = identity.resolve_workspace_root(sibling, cache_root=workspace.parent / ".cache")
    _create_purge_inventory(orphan)
    sibling.rmdir()
    monkeypatch.setattr(
        identity,
        "run_git",
        _same_common_dir_git((workspace,), workspace / ".git"),
    )
    job_ids: list[str] = []

    def register_failing_purge(
        registry: ForgeJobRegistry,
        _repository: ForgeJobRepository,
        **_kwargs: object,
    ) -> None:
        async def fail(claim: ClaimedJob) -> None:
            job_ids.append(claim["job_id"])
            raise ForgeJobHandlerError("injected_purge_failure", retryable=retryable)

        registry.register(WORKSPACE_PURGE_KIND, fail)

    monkeypatch.setattr(worktree_service, "register_workspace_purge_job", register_failing_purge)

    for attempt in range(attempts):
        match = error_match if attempt == attempts - 1 else "purge job is retryable"
        with pytest.raises(error_type, match=match):
            tools.worktree(action="purge", workspace_id=orphan.workspace_id)

    assert len(job_ids) == attempts
    assert len(set(job_ids)) == 1
    status = ForgeJobRepository(orphan.cache_dir / "forge-jobs.sqlite3").status(
        workspace_id=orphan.workspace_id,
        job_id=job_ids[0],
    )
    assert status["state"] == expected_state
    assert status["result_code"] == result_code
    assert orphan.cache_dir.exists()


def test_worktree_purge_registers_and_runs_the_exact_orphan_target(
    workspace: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    from contextunity.forge.workspace import identity
    from contextunity.forge.workspace import service as tools

    sibling = workspace.parent / "orphan"
    sibling.mkdir()
    monkeypatch.setattr(
        identity,
        "run_git",
        _same_common_dir_git((workspace, sibling), workspace / ".git"),
    )
    monkeypatch.setattr(tools, "get_config", lambda: _config(workspace))
    current = tools.current_workspace()
    orphan = identity.resolve_workspace_root(sibling, cache_root=workspace.parent / ".cache")
    _create_purge_inventory(orphan)
    sibling.rmdir()
    monkeypatch.setattr(
        identity,
        "run_git",
        _same_common_dir_git((workspace,), workspace / ".git"),
    )
    observed: dict[str, str] = {}
    finalize = worktree_service.finalize_workspace_purge

    def capture_terminal(
        target: AdmittedOrphanWorkspace,
        *,
        cache_parent: Path,
        job_id: str,
        cleanup_guard: Callable[[], None],
        revalidate: Callable[[], None],
        deadline: float,
        cancelled: Callable[[], bool],
    ) -> None:
        from contextunity.forge.jobs.repository import ForgeJobRepository

        cache_dir = Path(target["cache_dir"])
        repository = ForgeJobRepository(cache_dir / "forge-jobs.sqlite3")
        observed["state"] = repository.status(
            workspace_id=target["workspace_id"],
            job_id=job_id,
        )["state"]
        finalize(
            target,
            cache_parent=cache_parent,
            job_id=job_id,
            cleanup_guard=cleanup_guard,
            revalidate=revalidate,
            deadline=deadline,
            cancelled=cancelled,
        )

    monkeypatch.setattr(worktree_service, "finalize_workspace_purge", capture_terminal)

    result = tools.worktree(action="purge", workspace_id=orphan.workspace_id)

    assert result.status == "purged"
    assert result.workspace_id == orphan.workspace_id
    assert result.job_id
    assert observed == {"state": "succeeded"}
    assert current.cache_dir.exists()
    assert not orphan.cache_dir.exists()


def test_worktree_purge_does_not_promise_replay_after_terminal_evidence_is_removed(
    workspace: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    from contextunity.forge.workspace import identity
    from contextunity.forge.workspace import service as tools

    sibling = workspace.parent / "orphan"
    sibling.mkdir()
    monkeypatch.setattr(
        identity, "run_git", _same_common_dir_git((workspace, sibling), workspace / ".git")
    )
    monkeypatch.setattr(tools, "get_config", lambda: _config(workspace))
    _ = tools.current_workspace()
    orphan = identity.resolve_workspace_root(sibling, cache_root=workspace.parent / ".cache")
    _create_purge_inventory(orphan)
    sibling.rmdir()
    monkeypatch.setattr(identity, "run_git", _same_common_dir_git((workspace,), workspace / ".git"))

    result = tools.worktree(action="purge", workspace_id=orphan.workspace_id)
    assert not orphan.cache_dir.exists()
    with pytest.raises(LocalEvidenceInvalidArgumentError, match="initialized"):
        tools.worktree(action="purge", workspace_id=orphan.workspace_id)
    assert result.workspace_id == orphan.workspace_id


def test_worktree_purge_cancellation_stops_before_destructive_effects(
    workspace: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """A cancelled public request must not start an admitted or destructive effect."""
    from contextunity.forge.jobs.errors import ForgeJobHandlerError
    from contextunity.forge.workspace import identity
    from contextunity.forge.workspace import service as tools

    sibling = workspace.parent / "orphan"
    sibling.mkdir()
    monkeypatch.setattr(
        identity, "run_git", _same_common_dir_git((workspace, sibling), workspace / ".git")
    )
    monkeypatch.setattr(tools, "get_config", lambda: _config(workspace))
    _ = tools.current_workspace()
    orphan = identity.resolve_workspace_root(sibling, cache_root=workspace.parent / ".cache")
    sibling.rmdir()
    monkeypatch.setattr(identity, "run_git", _same_common_dir_git((workspace,), workspace / ".git"))
    monkeypatch.setattr(worktree_service, "require_local_mcp_write_contract", lambda: None)
    monkeypatch.setattr(
        worktree_service._code_map_query,
        "workspace_request_cancelled",
        lambda: True,
    )

    with pytest.raises(ForgeJobHandlerError, match="request_interrupted"):
        tools.worktree(action="purge", workspace_id=orphan.workspace_id)

    assert (orphan.cache_dir / "workspace-manifest.json").is_file()
    assert not (orphan.cache_dir / "forge-jobs.sqlite3").exists()
    assert not any(orphan.cache_dir.parent.glob(f".{orphan.workspace_id}.*.purging"))


def test_worktree_purge_rejects_manifest_only_orphan_without_creating_a_jobs_database(
    workspace: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Purge accepts only an orphan that already has its own jobs database."""
    from contextunity.forge.workspace import identity
    from contextunity.forge.workspace import service as tools

    sibling = workspace.parent / "orphan"
    sibling.mkdir()
    monkeypatch.setattr(
        identity,
        "run_git",
        _same_common_dir_git((workspace, sibling), workspace / ".git"),
    )
    monkeypatch.setattr(tools, "get_config", lambda: _config(workspace))
    _ = tools.current_workspace()
    orphan = identity.resolve_workspace_root(sibling, cache_root=workspace.parent / ".cache")
    sibling.rmdir()
    monkeypatch.setattr(identity, "run_git", _same_common_dir_git((workspace,), workspace / ".git"))

    with pytest.raises(LocalEvidenceInvalidArgumentError, match="untracked"):
        tools.worktree(action="purge", workspace_id=orphan.workspace_id)

    assert (orphan.cache_dir / "workspace-manifest.json").is_file()
    assert not (orphan.cache_dir / "forge-jobs.sqlite3").exists()
    assert not any(orphan.cache_dir.parent.glob(f".{orphan.workspace_id}.*.purging"))


def test_worktree_init_replacement_generation_fails_before_cache_or_manifest_write(
    workspace: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """The generation captured during discovery fences the later cache bind."""
    from contextunity.core.exceptions import ConfigurationError

    from contextunity.forge.workspace import identity
    from contextunity.forge.workspace import service as tools

    sibling = workspace.parent / "sibling"
    sibling.mkdir()
    common_dir = workspace / ".git"
    monkeypatch.setattr(identity, "run_git", _same_common_dir_git((workspace, sibling), common_dir))
    monkeypatch.setattr(tools, "get_config", lambda: _config(workspace))
    current = tools.current_workspace()
    expected_cache = (
        workspace.parent
        / ".cache"
        / "contextunity"
        / "workspaces"
        / hashlib.sha256(f"{sibling}\0{common_dir}".encode()).hexdigest()[:24]
    )
    resolve = identity.resolve_workspace_root

    def replace_before_bind(
        root: Path,
        *,
        cache_root: Path,
        expected_common_dir_identity: identity.CommonDirectoryIdentity | None,
    ) -> LocalWorkspace:
        assert expected_common_dir_identity == current.common_dir_identity
        assert current.common_dir_identity is not None
        monkeypatch.setattr(
            identity,
            "common_directory_identity",
            lambda path: identity.CommonDirectoryIdentity(
                path=path,
                device=current.common_dir_identity.device,
                inode=current.common_dir_identity.inode + 1,
            ),
        )
        return resolve(
            root,
            cache_root=cache_root,
            expected_common_dir_identity=expected_common_dir_identity,
        )

    monkeypatch.setattr(worktree_service, "resolve_workspace_root", replace_before_bind)
    with pytest.raises(ConfigurationError, match="generation"):
        tools.worktree(action="init", path=str(sibling))

    assert not expected_cache.exists()


def test_worktree_purge_tombstone_preserves_same_name_replacement(
    workspace: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    from contextunity.forge.jobs import workspace_purge_finalization
    from contextunity.forge.workspace import identity
    from contextunity.forge.workspace import service as tools

    sibling = workspace.parent / "orphan"
    sibling.mkdir()
    monkeypatch.setattr(
        identity,
        "run_git",
        _same_common_dir_git((workspace, sibling), workspace / ".git"),
    )
    monkeypatch.setattr(tools, "get_config", lambda: _config(workspace))
    _ = tools.current_workspace()
    orphan = identity.resolve_workspace_root(sibling, cache_root=workspace.parent / ".cache")
    _create_purge_inventory(orphan)
    sibling.rmdir()
    monkeypatch.setattr(
        identity,
        "run_git",
        _same_common_dir_git((workspace,), workspace / ".git"),
    )
    rename = workspace_purge_finalization.os.rename

    def replace_after_tombstone_rename(
        source: object, destination: object, *args: object, **kwargs: object
    ) -> None:
        rename(source, destination, *args, **kwargs)
        if source == orphan.cache_dir.name:
            orphan.cache_dir.mkdir(mode=0o700)
            (orphan.cache_dir / "replacement").write_text("preserve", encoding="utf-8")

    monkeypatch.setattr(workspace_purge_finalization.os, "rename", replace_after_tombstone_rename)
    result = tools.worktree(action="purge", workspace_id=orphan.workspace_id)

    assert result.workspace_id == orphan.workspace_id
    assert (orphan.cache_dir / "replacement").read_text(encoding="utf-8") == "preserve"


def test_workspace_purge_rejects_a_mismatched_deterministic_tombstone(
    workspace: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    from contextunity.forge.jobs import workspace_purge_finalization
    from contextunity.forge.jobs.errors import ForgeJobHandlerError

    orphan, target, job_id = _completed_orphan_purge_target(workspace, monkeypatch)
    tombstone = orphan.cache_dir.parent / (
        f".{orphan.workspace_id}.{hashlib.sha256(orphan.instance_token.encode()).hexdigest()[:24]}.purging"
    )
    shutil.copytree(orphan.cache_dir, tombstone)
    manifest = tombstone / "workspace-manifest.json"
    payload = json.loads(manifest.read_text(encoding="utf-8"))
    payload["root"] = str(workspace.parent / "mismatched-root")
    manifest.write_text(
        json.dumps(payload, sort_keys=True, separators=(",", ":")) + "\n",
        encoding="utf-8",
    )
    manifest.chmod(0o600)

    with pytest.raises(ForgeJobHandlerError, match="workspace_purge_recovery_conflict"):
        workspace_purge_finalization.finalize_workspace_purge(
            target,
            cache_parent=orphan.cache_dir.parent,
            job_id=job_id,
        )

    assert (orphan.cache_dir / "forge-jobs.sqlite3").is_file()
    assert tombstone.is_dir()


@pytest.mark.parametrize("interruption", ["cancelled", "deadline"])
def test_workspace_purge_tombstone_cleanup_stops_before_destructive_effects(
    workspace: Path, monkeypatch: pytest.MonkeyPatch, interruption: str
) -> None:
    from contextunity.forge.jobs import workspace_purge_finalization
    from contextunity.forge.jobs.errors import ForgeJobHandlerError

    orphan, target, job_id = _completed_orphan_purge_target(workspace, monkeypatch)
    tombstone = orphan.cache_dir.parent / (
        f".{orphan.workspace_id}.{hashlib.sha256(orphan.instance_token.encode()).hexdigest()[:24]}.purging"
    )
    shutil.copytree(orphan.cache_dir, tombstone)
    kwargs = (
        {"cancelled": lambda: True}
        if interruption == "cancelled"
        else {"deadline": time.monotonic() - 1}
    )

    with pytest.raises(ForgeJobHandlerError, match="workspace_purge_request_interrupted"):
        workspace_purge_finalization.finalize_workspace_purge(
            target,
            cache_parent=orphan.cache_dir.parent,
            job_id=job_id,
            **kwargs,
        )

    assert tombstone.is_dir()
    assert (tombstone / "forge-jobs.sqlite3").is_file()
    assert (tombstone / "workspace-manifest.json").is_file()
    assert (tombstone / ".workspace-instance").is_file()


@pytest.mark.parametrize("mutation", ["token-hash", "job-authority", "plan-digest"])
def test_workspace_purge_rejects_mismatched_tombstone_authority_without_unlinking(
    workspace: Path, monkeypatch: pytest.MonkeyPatch, mutation: str
) -> None:
    from contextunity.forge.jobs import workspace_purge_finalization
    from contextunity.forge.jobs.errors import ForgeJobHandlerError

    orphan, target, job_id = _completed_orphan_purge_target(workspace, monkeypatch)
    exact_tombstone = orphan.cache_dir.parent / (
        f".{orphan.workspace_id}.{hashlib.sha256(orphan.instance_token.encode()).hexdigest()[:24]}.purging"
    )
    tombstone = (
        orphan.cache_dir.parent / f".{orphan.workspace_id}.wrong-token-hash.purging"
        if mutation == "token-hash"
        else exact_tombstone
    )
    shutil.copytree(orphan.cache_dir, tombstone)
    if mutation == "plan-digest":
        with sqlite3.connect(tombstone / "forge-jobs.sqlite3") as connection:
            connection.execute(
                "UPDATE forge_jobs SET plan_digest=? WHERE job_id=?",
                ("f" * 64, job_id),
            )
            connection.commit()

    with pytest.raises(ForgeJobHandlerError, match="workspace_purge_recovery_conflict"):
        workspace_purge_finalization.finalize_workspace_purge(
            target,
            cache_parent=orphan.cache_dir.parent,
            job_id=str(uuid4()) if mutation == "job-authority" else job_id,
        )

    assert tombstone.is_dir()
    assert (tombstone / "forge-jobs.sqlite3").is_file()
    assert (orphan.cache_dir / "forge-jobs.sqlite3").is_file()


def test_workspace_purge_resumes_the_exact_manifest_and_job_bound_tombstone(
    workspace: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    from contextunity.forge.jobs import workspace_purge_finalization

    orphan, target, job_id = _completed_orphan_purge_target(workspace, monkeypatch)
    tombstone = orphan.cache_dir.parent / (
        f".{orphan.workspace_id}.{hashlib.sha256(orphan.instance_token.encode()).hexdigest()[:24]}.purging"
    )
    shutil.copytree(orphan.cache_dir, tombstone)

    workspace_purge_finalization.finalize_workspace_purge(
        target,
        cache_parent=orphan.cache_dir.parent,
        job_id=job_id,
    )

    assert not tombstone.exists()
    assert orphan.cache_dir.is_dir()


def test_workspace_purge_resumes_after_rename_before_tombstone_cleanup(
    workspace: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    from contextunity.forge.jobs import workspace_purge_finalization
    from contextunity.forge.jobs.errors import ForgeJobHandlerError

    orphan, target, job_id = _completed_orphan_purge_target(workspace, monkeypatch)
    tombstone = orphan.cache_dir.parent / (
        f".{orphan.workspace_id}.{hashlib.sha256(orphan.instance_token.encode()).hexdigest()[:24]}.purging"
    )
    fsync = workspace_purge_finalization.os.fsync

    def crash_after_rename(descriptor: int) -> None:
        if tombstone.exists():
            raise OSError("crash after tombstone rename")
        fsync(descriptor)

    monkeypatch.setattr(workspace_purge_finalization.os, "fsync", crash_after_rename)
    with pytest.raises(ForgeJobHandlerError, match="workspace_store_cleanup_failed"):
        workspace_purge_finalization.finalize_workspace_purge(
            target,
            cache_parent=orphan.cache_dir.parent,
            job_id=job_id,
        )

    assert tombstone.is_dir()
    assert not orphan.cache_dir.exists()
    monkeypatch.setattr(workspace_purge_finalization.os, "fsync", fsync)
    workspace_purge_finalization.finalize_workspace_purge(
        target,
        cache_parent=orphan.cache_dir.parent,
        job_id=job_id,
    )
    assert not tombstone.exists()


def test_workspace_purge_resumes_after_manifest_unlink_before_final_jobs_authority(
    workspace: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    from contextunity.forge.jobs import workspace_purge_finalization
    from contextunity.forge.jobs.errors import ForgeJobHandlerError

    orphan, target, job_id = _completed_orphan_purge_target(workspace, monkeypatch)
    tombstone = orphan.cache_dir.parent / (
        f".{orphan.workspace_id}.{hashlib.sha256(orphan.instance_token.encode()).hexdigest()[:24]}.purging"
    )
    unlink_regular = workspace_purge_finalization._unlink_regular

    def crash_after_manifest_unlink(directory: int, name: str) -> None:
        unlink_regular(directory, name)
        if name == "workspace-manifest.json":
            raise ForgeJobHandlerError("after_manifest_unlink", retryable=True)

    monkeypatch.setattr(
        workspace_purge_finalization, "_unlink_regular", crash_after_manifest_unlink
    )
    with pytest.raises(ForgeJobHandlerError, match="after_manifest_unlink"):
        workspace_purge_finalization.finalize_workspace_purge(
            target,
            cache_parent=orphan.cache_dir.parent,
            job_id=job_id,
        )

    assert tombstone.is_dir()
    assert not (tombstone / "workspace-manifest.json").exists()
    assert (tombstone / "forge-jobs.sqlite3").is_file()
    monkeypatch.setattr(workspace_purge_finalization, "_unlink_regular", unlink_regular)
    workspace_purge_finalization.finalize_workspace_purge(
        target,
        cache_parent=orphan.cache_dir.parent,
        job_id=job_id,
    )
    assert not tombstone.exists()


def test_workspace_purge_finishes_after_final_authority_unlink_despite_cancellation(
    workspace: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    from contextunity.forge.jobs import workspace_purge_finalization

    orphan, target, job_id = _completed_orphan_purge_target(workspace, monkeypatch)
    tombstone = orphan.cache_dir.parent / (
        f".{orphan.workspace_id}.{hashlib.sha256(orphan.instance_token.encode()).hexdigest()[:24]}.purging"
    )
    shutil.copytree(orphan.cache_dir, tombstone)
    unlink_regular = workspace_purge_finalization._unlink_regular
    cancelled = False

    def cancel_after_jobs_database_unlink(directory: int, name: str) -> None:
        nonlocal cancelled
        unlink_regular(directory, name)
        if name == "forge-jobs.sqlite3":
            cancelled = True

    monkeypatch.setattr(
        workspace_purge_finalization, "_unlink_regular", cancel_after_jobs_database_unlink
    )
    workspace_purge_finalization.finalize_workspace_purge(
        target,
        cache_parent=orphan.cache_dir.parent,
        job_id=job_id,
        cancelled=lambda: cancelled,
    )

    assert not tombstone.exists()


def test_workspace_purge_removes_authority_bound_deterministic_tombstone(
    workspace: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    from contextunity.forge.jobs import workspace_purge_finalization

    orphan, _target, job_id = _completed_orphan_purge_target(workspace, monkeypatch)
    tombstone = orphan.cache_dir.parent / (
        f".{orphan.workspace_id}.{hashlib.sha256(orphan.instance_token.encode()).hexdigest()[:24]}.purging"
    )
    shutil.copytree(orphan.cache_dir, tombstone)

    finalization = workspace_purge_finalization.discover_workspace_purge_finalization(
        orphan.cache_dir.parent, orphan.workspace_id
    )
    assert finalization == {
        "workspace_id": orphan.workspace_id,
        "tombstone": tombstone.name,
        "job_id": job_id,
    }
    workspace_purge_finalization.resume_workspace_purge_finalization(
        finalization, cache_parent=orphan.cache_dir.parent
    )

    assert not tombstone.exists()


def test_workspace_lock_keeps_owner_only_regular_file_semantics(
    workspace: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    import stat

    from contextunity.forge.workspace import identity
    from contextunity.forge.workspace import service as tools

    monkeypatch.setattr(tools, "get_config", lambda: _config(workspace))
    current = tools.current_workspace()
    lock = current.cache_dir / "workspace-cache.lock"

    with identity.workspace_lock(current):
        metadata = lock.stat()
        assert stat.S_ISREG(metadata.st_mode)
        assert metadata.st_uid == os.getuid()
        assert metadata.st_mode & 0o777 == 0o600
    with identity.workspace_lock(current):
        assert lock.is_file()


def test_workspace_lock_rejects_attacker_replaced_symlink(
    workspace: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    from contextunity.core.exceptions import ConfigurationError

    from contextunity.forge.workspace import identity
    from contextunity.forge.workspace import service as tools

    monkeypatch.setattr(tools, "get_config", lambda: _config(workspace))
    current = tools.current_workspace()
    target = workspace.parent / "attacker-target"
    target.write_text("unchanged", encoding="utf-8")
    (current.cache_dir / "workspace-cache.lock").symlink_to(target)

    with pytest.raises(ConfigurationError):
        with identity.workspace_lock(current):
            pass

    assert target.read_text(encoding="utf-8") == "unchanged"


def test_workspace_instance_marker_creates_and_matches_owner_only_inode(tmp_path: Path) -> None:
    import stat

    from contextunity.forge.workspace import identity

    cache_dir = tmp_path / "cache"
    cache_dir.mkdir(mode=0o700)

    assert identity._marker_matches_or_create(cache_dir, b"marker")
    assert identity._marker_matches_or_create(cache_dir, b"marker")
    metadata = (cache_dir / ".workspace-instance").stat()
    assert stat.S_ISREG(metadata.st_mode)
    assert metadata.st_uid == os.getuid()
    assert metadata.st_nlink == 1
    assert metadata.st_mode & 0o777 == 0o600


@pytest.mark.parametrize("kind", ["symlink", "fifo", "socket", "device"])
def test_workspace_instance_marker_rejects_special_files(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, kind: str
) -> None:
    import socket

    from contextunity.core.exceptions import ConfigurationError

    from contextunity.forge.workspace import identity

    cache_dir = tmp_path / "cache"
    cache_dir.mkdir(mode=0o700)
    marker = cache_dir / ".workspace-instance"
    cleanup_socket: socket.socket | None = None
    if kind == "symlink":
        target = tmp_path / "target"
        target.write_text("marker", encoding="utf-8")
        marker.symlink_to(target)
    elif kind == "fifo":
        os.mkfifo(marker, 0o600)
    elif kind == "socket":
        cleanup_socket = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
        cleanup_socket.bind(str(marker))
    else:
        marker.write_bytes(b"marker")
        marker.chmod(0o600)
        real_open = os.open

        def open_device(path: str | Path, flags: int, *args: object, **kwargs: object) -> int:
            if path == ".workspace-instance" and flags & os.O_ACCMODE == os.O_RDONLY:
                return real_open(os.devnull, flags)
            return real_open(path, flags, *args, **kwargs)

        monkeypatch.setattr(identity.os, "open", open_device)
    try:
        with pytest.raises(ConfigurationError):
            identity._marker_matches_or_create(cache_dir, b"marker")
    finally:
        if cleanup_socket is not None:
            cleanup_socket.close()


def test_workspace_instance_marker_rejects_replacement_after_descriptor_open(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    from contextunity.core.exceptions import ConfigurationError

    from contextunity.forge.workspace import identity

    cache_dir = tmp_path / "cache"
    cache_dir.mkdir(mode=0o700)
    marker = cache_dir / ".workspace-instance"
    marker.write_bytes(b"marker")
    marker.chmod(0o600)
    target = tmp_path / "replacement"
    target.write_bytes(b"marker")
    target.chmod(0o600)
    real_open = os.open

    def replace_after_open(path: str | Path, flags: int, *args: object, **kwargs: object) -> int:
        descriptor = real_open(path, flags, *args, **kwargs)
        if path == ".workspace-instance" and flags & os.O_ACCMODE == os.O_RDONLY:
            marker.unlink()
            marker.symlink_to(target)
        return descriptor

    monkeypatch.setattr(identity.os, "open", replace_after_open)

    with pytest.raises(ConfigurationError):
        identity._marker_matches_or_create(cache_dir, b"marker")


@pytest.mark.asyncio
async def test_worktree_mcp_registration_rejects_malformed_fields_before_service(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    import importlib
    import sys
    from types import ModuleType

    from fastmcp import FastMCP
    from pydantic import ValidationError

    calls: list[dict[str, object]] = []

    def worktree(**kwargs: object) -> object:
        calls.append(kwargs)
        return {"action": "list", "worktrees": []}

    def unsupported() -> None:
        pytest.fail("unrelated workspace MCP tool executed")

    class WorkspaceServiceModule(ModuleType):
        worktree: Callable[..., object]

        def __init__(self) -> None:
            super().__init__("contextunity.forge.workspace.service")
            self.worktree = worktree

        def __getattr__(self, _name: str) -> object:
            return unsupported()

    service = WorkspaceServiceModule()
    monkeypatch.setitem(sys.modules, "contextunity.forge.workspace.service", service)
    monkeypatch.delitem(sys.modules, "contextunity.forge.lab.mcp.tools.workspace", raising=False)
    tools = importlib.import_module("contextunity.forge.lab.mcp.tools.workspace")
    mcp = FastMCP("worktree-schema")
    tools.register(mcp)
    worktree_tool = next(tool for tool in await mcp.list_tools() if tool.name == "worktree")
    properties = worktree_tool.parameters["properties"]
    constrained = {
        name: next(item for item in properties[name]["anyOf"] if item.get("type") != "null")
        for name in ("path", "workspace_id", "other_workspace_id", "limit")
    }

    assert constrained["path"]["minLength"] == 1
    assert constrained["path"]["maxLength"] == 2048
    assert constrained["workspace_id"]["pattern"] == "^[0-9a-f]{24}$"
    assert constrained["other_workspace_id"]["pattern"] == "^[0-9a-f]{24}$"
    assert constrained["limit"]["minimum"] == 1
    assert constrained["limit"]["maximum"] == 100
    for malformed in (
        {"action": "list", "path": ""},
        {"action": "list", "workspace_id": "not-an-id"},
        {"action": "diff", "workspace_id": "0" * 24, "other_workspace_id": "1" * 24, "limit": 1.0},
        {"action": "diff", "workspace_id": "0" * 24, "other_workspace_id": "1" * 24, "limit": 101},
    ):
        with pytest.raises(ValidationError):
            await mcp.call_tool("worktree", malformed)
    assert calls == []
