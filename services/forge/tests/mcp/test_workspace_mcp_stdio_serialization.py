"""Behavioral tests for atomic stdio Code Map snapshot publication."""

from __future__ import annotations

import asyncio
import os
import sqlite3
import sys
import threading
from contextlib import AsyncExitStack
from pathlib import Path
from typing import TypeVar

import pytest
from contextunity.core.narrowing import as_json_dict, as_str, object_attr
from contextunity.core.types import JsonDict
from fastmcp.client import Client, PythonStdioTransport
from support.canonical_git import CanonicalGit

from contextunity.forge.jobs.repository import ForgeJobRepository

pytest_plugins = ("support.workspace_mcp_fixtures",)

_TaskResult = TypeVar("_TaskResult")


async def _cancel_and_await(tasks: list[asyncio.Task[_TaskResult]]) -> None:
    """Cancel retained sibling tasks and wait for every cleanup path."""
    for task in tasks:
        task.cancel()
    await asyncio.gather(*tasks, return_exceptions=True)


@pytest.mark.asyncio
async def test_stdio_code_map_reads_complete_on_prior_snapshot_during_worker_publication(
    workspace: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Real stdio reads keep one complete generation while the worker publishes another."""
    from contextunity.forge.config import ForgeConfig
    from contextunity.forge.jobs.contracts import CODE_MAP_REFRESH_KIND
    from contextunity.forge.jobs.registry import ForgeJobRegistry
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
    selector_first_ready_path = workspace.parent / "selector-first-ready"
    selector_release_path = workspace.parent / "selector-release"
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
    assert isinstance(old_hash, str)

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
            publication_release.wait()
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
            "CU_TEST_SELECTOR_FIRST_READY_PATH": str(selector_first_ready_path),
            "CU_TEST_SELECTOR_RELEASE_PATH": str(selector_release_path),
            "CU_TEST_SELECTOR_TIMEOUT": "10",
        }
    )
    helper = Path(__file__).parents[1] / "support" / "workspace_stdio_server.py"

    try:
        assert await asyncio.to_thread(publication_ready.wait, 10), "worker did not validate stage"
        stacks = [AsyncExitStack() for _ in range(2)]

        async def close_stacks() -> None:
            close_tasks = [asyncio.create_task(stack.aclose()) for stack in stacks]
            try:
                close_results = await asyncio.gather(*close_tasks, return_exceptions=True)
            finally:
                await _cancel_and_await(close_tasks)
            for close_result in close_results:
                if isinstance(close_result, BaseException):
                    raise close_result

        client_tasks = [
            asyncio.create_task(
                stack.enter_async_context(
                    Client(
                        PythonStdioTransport(
                            helper,
                            python_cmd=sys.executable,
                            env=environment,
                            cwd=str(Path(__file__).parents[4]),
                        ),
                        timeout=10,
                    )
                )
            )
            for stack in stacks
        ]
        try:
            clients = await asyncio.gather(*client_tasks)
            calls: list[tuple[str, dict[str, object]]] = [
                (
                    "code_map_query",
                    {
                        "operation": "neighbors",
                        "selector": "function:old_api",
                        "depth": 2,
                        "refresh": "never",
                    },
                )
                for _ in range(6)
            ]

            async def call(index: int, name: str, arguments: dict[str, object]) -> object:
                return await clients[index % len(clients)].call_tool(name, arguments)

            async def wait_for_path(path: Path) -> None:
                async with asyncio.timeout(10):
                    while not path.exists():
                        await asyncio.sleep(0)

            async def wait_for_queued_calls(expected: int) -> None:
                admission_dir = runtime_dir / "mcp-admission"
                prefix = f"workspace-{local_workspace.workspace_id}.ticket-"
                async with asyncio.timeout(10):
                    while (
                        len(
                            [
                                path
                                for path in admission_dir.iterdir()
                                if path.name.startswith(prefix)
                            ]
                        )
                        != expected
                    ):
                        await asyncio.sleep(0)

            first_name, first_arguments = calls[0]
            call_tasks = [asyncio.create_task(call(0, first_name, first_arguments))]
            try:
                await wait_for_path(selector_first_ready_path)
                call_tasks.extend(
                    asyncio.create_task(call(index, name, arguments))
                    for index, (name, arguments) in enumerate(calls[1:], start=1)
                )
                await wait_for_queued_calls(5)
                assert len(list(selector_ready_dir.iterdir())) == 1
                selector_release_path.write_text("release", encoding="utf-8")
                results = await asyncio.wait_for(asyncio.gather(*call_tasks), timeout=10)
            finally:
                await _cancel_and_await(call_tasks)
            assert len(results) == 6
            payloads: list[JsonDict] = [
                as_json_dict(object_attr(result, "data")) for result in results
            ]
            assert len(list(selector_ready_dir.iterdir())) == 6
            assert {as_str(payload["index_fingerprint"]) for payload in payloads} == {old_hash}
            assert all(payload["result_available"] is True for payload in payloads)
            assert {as_str(payload["index_state"]) for payload in payloads} == {"stale"}
            assert all(payload["status"] == "stale" for payload in payloads)
            assert all(
                as_json_dict(as_json_dict(payload["result"])["resolution"])["status"] == "resolved"
                for payload in payloads
            )
            assert all(
                "old_api"
                in str(as_json_dict(as_json_dict(payload["result"])["resolution"])["candidates"])
                for payload in payloads
            )
            evidence_field = {
                "neighbors": "nodes",
            }
            assert all(
                as_json_dict(payload["result"]).get(evidence_field[as_str(payload["operation"])])
                for payload in payloads
            )
            assert all(
                "new_api" not in str(as_json_dict(payload["result"])) for payload in payloads
            )
        finally:
            try:
                await _cancel_and_await(client_tasks)
            finally:
                await close_stacks()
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
            cwd=str(Path(__file__).parents[4]),
        ),
        timeout=10,
    ) as client:
        current = await client.call_tool(
            "code_map_query",
            {"operation": "query", "selector": "new_api", "refresh": "auto"},
        )
    payload = as_json_dict(object_attr(current, "data"))
    assert payload["status"] == "ready"
    assert payload["index_state"] == "current"
    assert payload["result_available"] is True
    assert payload["index_fingerprint"] != old_hash
    result_payload = as_json_dict(payload["result"])
    assert result_payload.get("nodes")
    assert "new_api" in str(result_payload)
