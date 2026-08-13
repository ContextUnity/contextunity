"""Behavioral tests for stdio-only local checkout evidence MCP tools."""

from __future__ import annotations

import asyncio
import hashlib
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

import pytest
from fastmcp.client import Client, PythonStdioTransport
from support.canonical_git import CanonicalGit

from contextunity.forge.workspace.exceptions import (
    LocalEvidenceInvalidArgumentError,
    LocalEvidenceInvariantError,
    LocalEvidenceUnavailableError,
)


def _run_git(root: Path, *args: str) -> None:
    CanonicalGit.at(root).setup(*args)


def _config(root: Path) -> SimpleNamespace:
    return SimpleNamespace(
        monorepo_path=lambda: root,
        workspace_path=lambda: root.parent,
        local_evidence_cache_root=str(root.parent / ".cache"),
    )


def _build_code_map_for_test(tools: object) -> Path:
    from contextunity.forge.workspace.code_map import index_builder

    workspace = tools._workspace()  # type: ignore[attr-defined]
    database = workspace.cache_dir / "code-map.sqlite"
    index_builder.build(workspace.root, database, force=False)
    return database


def _enqueue_documentation_durably(
    tools: object, calls: list[dict[str, object]]
) -> Callable[..., object]:
    enqueue = tools.enqueue_doc_refresh  # type: ignore[attr-defined]

    def enqueue_and_record(**kwargs: object) -> object:
        calls.append(dict(kwargs))
        return enqueue(**kwargs)

    return enqueue_and_record


def _assert_accepted_documentation_receipt(tools: object, receipt: object) -> None:
    from contextunity.forge.jobs.contracts import DOCS_REFRESH_KIND

    documentation = receipt.documentation  # type: ignore[attr-defined]
    jobs = [
        job
        for job in receipt.jobs  # type: ignore[attr-defined]
        if job.kind == DOCS_REFRESH_KIND
    ]
    repository = tools.open_job_repository(tools._workspace())  # type: ignore[attr-defined]
    assert documentation.job_ids == [job.job_id for job in jobs]
    assert all(job.subscription_id for job in jobs)
    for job in jobs:
        durable = repository.status(workspace_id=tools._workspace().workspace_id, job_id=job.job_id)
        assert durable is not None
        assert durable["kind"] == DOCS_REFRESH_KIND
        assert durable["state"] == job.state


@pytest.fixture
def workspace(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    root = tmp_path / "contextunity"
    root.mkdir()
    CanonicalGit.bind(root, monkeypatch)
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
    monkeypatch.setattr(tools, "_cache_root", lambda: workspace.parent / ".cache")
    monkeypatch.setattr(
        tools.index_builder,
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
    monkeypatch.setattr(tools, "_cache_root", lambda: workspace.parent / ".cache")
    _build_code_map_for_test(tools)
    oversized = {
        "nodes": [
            {"id": f"node-{index}", "details": {"text": "x" * 10_000}} for index in range(80)
        ],
        "edges": [],
        "truncated": False,
    }
    monkeypatch.setattr(tools.index_queries, "query", lambda *_args, **_kwargs: oversized)

    result = tools.code_map_query(operation="query", selector="example", limit=100)
    encoded = result.model_dump_json().encode()

    assert len(encoded) <= tools._MAX_OUTPUT_BYTES + 2048
    assert result.result["truncated"] is False
    assert result.result["response_truncated"] is True
    assert result.result["byte_limit"] == tools._MAX_OUTPUT_BYTES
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
    monkeypatch.setattr(tools, "_cache_root", lambda: workspace.parent / ".cache")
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

    source = workspace / "packages" / "core" / "example.py"
    source.parent.mkdir(parents=True)
    source.write_text("def target() -> None:\n    pass\n", encoding="utf-8")
    monkeypatch.setattr(tools, "get_config", lambda: _config(workspace))
    monkeypatch.setattr(tools, "_cache_root", lambda: workspace.parent / ".cache")
    _build_code_map_for_test(tools)
    monkeypatch.setattr(
        tools.index_queries,
        "_outgoing_impact_boundary_edges",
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
    monkeypatch.setattr(tools, "get_config", lambda: _config(workspace))
    monkeypatch.setattr(tools, "_cache_root", lambda: workspace.parent / ".cache")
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

    source = workspace / "packages" / "core" / "example.py"
    source.parent.mkdir(parents=True)
    source.write_text(
        "def target() -> None:\n    pass\n\ndef caller() -> None:\n    target()\n",
        encoding="utf-8",
    )
    monkeypatch.setattr(tools, "get_config", lambda: _config(workspace))
    monkeypatch.setattr(tools, "_cache_root", lambda: workspace.parent / ".cache")
    _build_code_map_for_test(tools)
    original_neighbors = tools.index_queries.neighbors
    seen_profiles: list[str | None] = []

    def capture_neighbors(*args: object, **kwargs: object) -> object:
        profile = kwargs.get("profile", args[5] if len(args) > 5 else None)
        seen_profiles.append(profile if isinstance(profile, str) else None)
        return original_neighbors(*args, **kwargs)  # type: ignore[arg-type]

    monkeypatch.setattr(tools.index_queries, "neighbors", capture_neighbors)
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
    from contextunity.forge.workspace import service as tools
    from contextunity.forge.workspace.code_map.refresh_job import register_code_map_refresh_job

    source = workspace / "packages" / "core" / "example.py"
    source.parent.mkdir(parents=True)
    source.write_text("def example() -> str:\n    return 'ok'\n", encoding="utf-8")
    monkeypatch.setattr(tools, "get_config", lambda: _config(workspace))
    monkeypatch.setattr(tools, "_cache_root", lambda: workspace.parent / ".cache")

    started = time.monotonic()
    pending = tools.code_map_query(operation="query", selector="example", refresh="auto")
    assert time.monotonic() - started < 2.0
    assert pending.status == "pending"
    assert pending.index_state == "missing"
    assert pending.result_available is False

    local_workspace = tools._workspace()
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

    source = workspace / "packages" / "core" / "example.py"
    source.parent.mkdir(parents=True)
    source.write_text("def example() -> str:\n    return 'ok'\n", encoding="utf-8")
    monkeypatch.setattr(tools, "get_config", lambda: _config(workspace))
    monkeypatch.setattr(tools, "_cache_root", lambda: workspace.parent / ".cache")
    local_workspace = tools._workspace()

    first = tools._enqueue_code_map_refresh(local_workspace, force=True)
    second = tools._enqueue_code_map_refresh(local_workspace, force=True)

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
    monkeypatch.setattr(tools, "_cache_root", lambda: workspace.parent / ".cache")
    monkeypatch.setattr(
        tools.index_builder,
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
    monkeypatch.setattr(tools, "_cache_root", lambda: workspace.parent / ".cache")
    local_workspace = tools._workspace()
    monkeypatch.setattr(tools, "_workspace", lambda: local_workspace)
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
    monkeypatch.setattr(tools, "_cache_root", lambda: workspace.parent / ".cache")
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


@pytest.mark.parametrize(
    ("refresh", "expected_status"),
    [("never", "stale"), ("auto", "pending")],
)
def test_inspect_digest_race_updates_outer_freshness_and_refresh_receipt(
    workspace: Path,
    monkeypatch: pytest.MonkeyPatch,
    refresh: str,
    expected_status: str,
) -> None:
    from contextunity.forge.workspace import code_map_query as query_owner
    from contextunity.forge.workspace import service as tools

    source = workspace / "packages/core/example.py"
    source.parent.mkdir(parents=True)
    source.write_text("def example() -> str:\n    return 'old'\n", encoding="utf-8")
    monkeypatch.setattr(tools, "get_config", lambda: _config(workspace))
    monkeypatch.setattr(tools, "_cache_root", lambda: workspace.parent / ".cache")
    _build_code_map_for_test(tools)
    real_current = query_owner._index_current

    def mutate_after_freshness_check(local_workspace: object, database: Path) -> bool:
        current = real_current(local_workspace, database)
        assert current is True
        source.write_text("def example() -> str:\n    return 'new'\n", encoding="utf-8")
        return current

    monkeypatch.setattr(query_owner, "_index_current", mutate_after_freshness_check)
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


def test_inspect_source_capture_race_returns_pending_without_unverified_bytes(
    workspace: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    import builtins

    from contextunity.forge.workspace import service as tools

    source = workspace / "packages/core/example.py"
    source.parent.mkdir(parents=True)
    source.write_text("def example() -> str:\n    return 'old'\n", encoding="utf-8")
    monkeypatch.setattr(tools, "get_config", lambda: _config(workspace))
    monkeypatch.setattr(tools, "_cache_root", lambda: workspace.parent / ".cache")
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
        refresh="auto",
    )

    assert result.status == "pending"
    assert result.index_state == "stale"
    assert result.result["source"] is None
    assert result.result["source_status"] == "source_changed"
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
    monkeypatch.setattr(tools, "_cache_root", lambda: workspace.parent / ".cache")
    _build_code_map_for_test(tools)
    source.write_text("def example() -> str:\n    return 'new'\n", encoding="utf-8")

    def reject_refresh(*_args: object, **_kwargs: object) -> None:
        raise McpWriteContractUnavailableError()

    monkeypatch.setattr(tools, "_enqueue_code_map_refresh_impl", reject_refresh)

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
    monkeypatch.setattr(tools, "_cache_root", lambda: workspace.parent / ".cache")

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
    from contextunity.forge.workspace import identity

    captured: list[tuple[list[str], dict[str, str]]] = []

    def fake_popen(command: object, **kwargs: object) -> SimpleNamespace:
        env = kwargs.get("env")
        assert isinstance(env, dict)
        captured.append((list(command), env))
        return SimpleNamespace()

    monkeypatch.setattr(identity.subprocess, "Popen", fake_popen)
    monkeypatch.setattr(identity, "_read_bounded_process", lambda *_args, **_kwargs: b"")

    identity.run_git(tmp_path, "status", "--porcelain=v1", "-z")

    command, env = captured[0]
    assert "core.fsmonitor=false" in command
    assert "core.untrackedCache=false" in command
    assert f"core.hooksPath={os.devnull}" in command
    assert "GIT_DIR" not in env
    assert env.get("GIT_OPTIONAL_LOCKS") == "0"


def test_checkpoint_git_status_is_rejected_during_bounded_capture(
    workspace: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    from contextunity.forge.workspace import service as tools

    for index in range(8):
        path = workspace / "docs" / f"very-long-untracked-document-{index}.md"
        path.parent.mkdir(exist_ok=True)
        path.write_text("# bounded\n", encoding="utf-8")
    monkeypatch.setattr(tools, "get_config", lambda: _config(workspace))
    monkeypatch.setattr(tools, "_cache_root", lambda: workspace.parent / ".cache")
    monkeypatch.setattr(tools, "_MAX_CHECKPOINT_GIT_BYTES", 64)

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
    monkeypatch.setattr(tools, "_cache_root", lambda: workspace.parent / ".cache")
    local_workspace = tools._workspace()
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
    monkeypatch.setattr(tools, "_cache_root", lambda: workspace.parent / ".cache")
    _build_code_map_for_test(tools)
    monkeypatch.setattr(tools.index_queries, "query", lambda *_args, **_kwargs: [])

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
    monkeypatch.setattr(tools, "_cache_root", lambda: workspace.parent / ".cache")
    _build_code_map_for_test(tools)
    monkeypatch.setattr(
        tools.index_queries,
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
    monkeypatch.setattr(tools, "_cache_root", lambda: workspace.parent / ".cache")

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
    monkeypatch.setattr(tools, "_cache_root", lambda: workspace.parent / ".cache")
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
    monkeypatch.setattr(tools, "_cache_root", lambda: workspace.parent / ".cache")
    _build_code_map_for_test(tools)
    monkeypatch.setattr(
        tools.index_queries,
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
    }
    assert not (remote_names & expected_local)
    assert expected_local <= local_names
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
    }
    expected_destructive = {
        "enqueue_doc_refresh",
        "enqueue_doc_delete",
        "enqueue_doc_rename",
        "session_checkpoint",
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
    _ = tools.code_map_inspect("function:example", context_lines=4)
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
            "depth": 4,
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

    def assert_snapshot(
        command: list[str], *, cwd: Path, timeout_seconds: int
    ) -> tuple[bytes, bytes]:
        del command, timeout_seconds
        assert (cwd / shield_source.relative_to(workspace)).is_file()
        assert not (cwd / blocked_dependency.relative_to(workspace)).exists()
        return b"", b""

    monkeypatch.setattr(tools, "_run_ast_grep", assert_snapshot)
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
        tools,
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
        tools,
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
    from contextunity.forge.workspace import service as tools

    process = _FakeAstGrepProcess()
    monkeypatch.setattr(tools.subprocess, "Popen", lambda *_args, **_kwargs: process)
    monkeypatch.setattr(tools.threading, "Thread", _StuckAstGrepReader)

    with pytest.raises(LocalEvidenceInvariantError, match="output stream did not close"):
        tools._run_ast_grep(["ast-grep", "run"], cwd=workspace, timeout_seconds=1)


def test_ast_grep_timeout_kills_the_fixed_subprocess(
    workspace: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    from contextunity.forge.workspace import service as tools

    process = _FakeAstGrepProcess(timeout=True)
    monkeypatch.setattr(tools.subprocess, "Popen", lambda *_args, **_kwargs: process)

    with pytest.raises(LocalEvidenceUnavailableError, match="timed out after 1s"):
        tools._run_ast_grep(["ast-grep", "run"], cwd=workspace, timeout_seconds=1)

    assert process.killed is True


def test_ast_grep_oversized_output_rejects_without_partial_success(
    workspace: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    from contextunity.forge.workspace import service as tools

    process = _FakeAstGrepProcess(output=b"x" * (tools._MAX_OUTPUT_BYTES + 1))
    monkeypatch.setattr(tools.subprocess, "Popen", lambda *_args, **_kwargs: process)

    with pytest.raises(LocalEvidenceInvariantError, match="output exceeded"):
        tools._run_ast_grep(["ast-grep", "run"], cwd=workspace, timeout_seconds=1)

    assert process.killed is False


def test_ast_grep_nonzero_exit_is_unavailable_without_stderr_leak(
    workspace: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    from contextunity.forge.workspace import service as tools

    process = _FakeAstGrepProcess(
        error=b"internal path /secret/token",
        return_code=7,
    )
    monkeypatch.setattr(tools.subprocess, "Popen", lambda *_args, **_kwargs: process)

    with pytest.raises(LocalEvidenceUnavailableError) as captured:
        tools._run_ast_grep(["ast-grep", "run"], cwd=workspace, timeout_seconds=1)

    assert "secret" not in str(captured.value)


def test_ast_grep_pattern_rejection_is_typed_without_stderr_leak(
    workspace: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    from contextunity.forge.workspace import service as tools

    process = _FakeAstGrepProcess(
        error=b"PatternError: invalid pattern near /secret/token",
        return_code=2,
    )
    monkeypatch.setattr(tools.subprocess, "Popen", lambda *_args, **_kwargs: process)

    with pytest.raises(LocalEvidenceInvalidArgumentError) as captured:
        tools._run_ast_grep(["ast-grep", "run"], cwd=workspace, timeout_seconds=1)

    assert "secret" not in str(captured.value)


def test_ast_grep_no_match_exit_is_an_empty_success(
    workspace: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    from contextunity.forge.workspace import service as tools

    process = _FakeAstGrepProcess(return_code=1)
    monkeypatch.setattr(tools.subprocess, "Popen", lambda *_args, **_kwargs: process)

    assert tools._run_ast_grep(["ast-grep", "run"], cwd=workspace, timeout_seconds=1) == (b"", b"")


def test_ast_grep_oversized_stderr_rejects_without_partial_success(
    workspace: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    from contextunity.forge.workspace import service as tools

    process = _FakeAstGrepProcess(error=b"x" * (tools._MAX_OUTPUT_BYTES + 1))
    monkeypatch.setattr(tools.subprocess, "Popen", lambda *_args, **_kwargs: process)

    with pytest.raises(LocalEvidenceInvariantError, match="output exceeded"):
        tools._run_ast_grep(["ast-grep", "run"], cwd=workspace, timeout_seconds=1)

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

    enqueue_doc_refresh = tools.enqueue_doc_refresh

    monkeypatch.setattr(tools, "get_config", lambda: _config(workspace))
    monkeypatch.setattr(tools, "_cache_root", lambda: workspace.parent / ".cache")
    monkeypatch.setattr(tools, "enqueue_doc_refresh", enqueue)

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
    enqueue_doc_refresh = tools.enqueue_doc_refresh

    def enqueue(
        *, paths: list[str], deleted_source_paths: list[str], workspace: object
    ) -> dict[str, object]:
        calls.append({"paths": paths, "deleted_source_paths": deleted_source_paths})
        return enqueue_doc_refresh(
            paths=paths, deleted_source_paths=deleted_source_paths, workspace=workspace
        )

    monkeypatch.setattr(tools, "get_config", lambda: _config(workspace))
    monkeypatch.setattr(tools, "_cache_root", lambda: workspace.parent / ".cache")
    monkeypatch.setattr(tools, "enqueue_doc_refresh", enqueue)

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
    enqueue_doc_refresh = tools.enqueue_doc_refresh

    def enqueue(
        *, paths: list[str], deleted_source_paths: list[str], workspace: object
    ) -> dict[str, str]:
        assert len(paths) + len(deleted_source_paths) <= 64
        calls.append({"paths": paths, "deleted_source_paths": deleted_source_paths})
        return enqueue_doc_refresh(
            paths=paths, deleted_source_paths=deleted_source_paths, workspace=workspace
        )

    monkeypatch.setattr(tools, "get_config", lambda: _config(workspace))
    monkeypatch.setattr(tools, "_cache_root", lambda: workspace.parent / ".cache")
    monkeypatch.setattr(tools, "enqueue_doc_refresh", enqueue)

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
    monkeypatch.setattr(tools, "_cache_root", lambda: workspace.parent / ".cache")
    local_workspace = tools._workspace()
    repository = tools.open_job_repository(local_workspace)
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

    monkeypatch.setattr(tools, "enqueue_doc_refresh", enqueue)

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

    enqueue_doc_refresh = tools.enqueue_doc_refresh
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
    monkeypatch.setattr(tools, "_cache_root", lambda: workspace.parent / ".cache")
    monkeypatch.setattr(tools, "enqueue_doc_refresh", enqueue)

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
    enqueue_doc_refresh = tools.enqueue_doc_refresh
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
    monkeypatch.setattr(tools, "_cache_root", lambda: workspace.parent / ".cache")
    monkeypatch.setattr(tools, "enqueue_doc_refresh", enqueue)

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
    monkeypatch.setattr(tools, "_cache_root", lambda: workspace.parent / ".cache")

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
    enqueue_doc_refresh = tools.enqueue_doc_refresh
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
    monkeypatch.setattr(tools, "_cache_root", lambda: workspace.parent / ".cache")
    monkeypatch.setattr(tools, "enqueue_doc_refresh", enqueue)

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

    enqueue_doc_refresh = tools.enqueue_doc_refresh

    def enqueue(
        *, paths: list[str], deleted_source_paths: list[str], workspace: object
    ) -> dict[str, str]:
        calls.append(paths)
        return enqueue_doc_refresh(
            paths=paths, deleted_source_paths=deleted_source_paths, workspace=workspace
        )

    monkeypatch.setattr(tools, "get_config", lambda: _config(workspace))
    monkeypatch.setattr(tools, "_cache_root", lambda: workspace.parent / ".cache")
    monkeypatch.setattr(tools, "enqueue_doc_refresh", enqueue)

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
    monkeypatch.setattr(tools, "_cache_root", lambda: workspace.parent / ".cache")
    monkeypatch.setattr(
        tools,
        "enqueue_doc_refresh",
        _enqueue_documentation_durably(tools, []),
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
    enqueue_doc_refresh = tools.enqueue_doc_refresh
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
    monkeypatch.setattr(tools, "_cache_root", lambda: workspace.parent / ".cache")
    monkeypatch.setattr(tools, "enqueue_doc_refresh", enqueue)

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
    monkeypatch.setattr(tools, "_cache_root", lambda: workspace.parent / ".cache")

    def reject_documentation_queue(**_kwargs: object) -> dict[str, str]:
        if isinstance(queue_outcome, Exception):
            raise queue_outcome
        return queue_outcome

    monkeypatch.setattr(tools, "enqueue_doc_refresh", reject_documentation_queue)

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
    from contextunity.forge.workspace import service as tools

    source = workspace / "services" / "demo" / "example.py"
    source.parent.mkdir(parents=True)
    source.write_text("def sample() -> str:\n    return 'ok'\n", encoding="utf-8")
    doc = workspace / "docs" / "architecture" / "local-evidence.md"
    doc.parent.mkdir(parents=True)
    doc.write_text("# Local evidence\n", encoding="utf-8")
    monkeypatch.setattr(tools, "get_config", lambda: _config(workspace))
    monkeypatch.setattr(tools, "_cache_root", lambda: workspace.parent / ".cache")
    monkeypatch.setattr(
        tools,
        "_enqueue_code_map_refresh",
        lambda *_args, **_kwargs: (_ for _ in ()).throw(code_map_error),
    )
    monkeypatch.setattr(
        tools,
        "enqueue_doc_refresh",
        _enqueue_documentation_durably(tools, []),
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
    from contextunity.forge.workspace import service as tools

    source = workspace / "services" / "demo" / "example.py"
    source.parent.mkdir(parents=True)
    source.write_text("def sample() -> str:\n    return 'ok'\n", encoding="utf-8")
    monkeypatch.setattr(tools, "get_config", lambda: _config(workspace))
    monkeypatch.setattr(tools, "_cache_root", lambda: workspace.parent / ".cache")
    monkeypatch.setattr(
        tools,
        "_enqueue_code_map_refresh",
        lambda *_args, **_kwargs: (_ for _ in ()).throw(LocalEvidenceInvariantError("broken map")),
    )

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
    monkeypatch.setattr(tools, "_cache_root", lambda: workspace.parent / ".cache")
    monkeypatch.setattr(
        tools.index_builder,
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
    enqueue_doc_refresh = _enqueue_documentation_durably(tools, calls)
    monkeypatch.setattr(tools, "get_config", lambda: _config(workspace))
    monkeypatch.setattr(tools, "_cache_root", lambda: workspace.parent / ".cache")
    monkeypatch.setattr(
        tools,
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
    enqueue_doc_refresh = _enqueue_documentation_durably(tools, calls)
    monkeypatch.setattr(tools, "get_config", lambda: _config(workspace))
    monkeypatch.setattr(tools, "_cache_root", lambda: workspace.parent / ".cache")
    monkeypatch.setattr(
        tools,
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
    enqueue_doc_refresh = _enqueue_documentation_durably(tools, calls)
    monkeypatch.setattr(tools, "get_config", lambda: _config(workspace))
    monkeypatch.setattr(tools, "_cache_root", lambda: workspace.parent / ".cache")
    monkeypatch.setattr(
        tools,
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
    enqueue_doc_refresh = _enqueue_documentation_durably(tools, calls)
    monkeypatch.setattr(tools, "get_config", lambda: _config(workspace))
    monkeypatch.setattr(tools, "_cache_root", lambda: workspace.parent / ".cache")
    monkeypatch.setattr(
        tools,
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
    monkeypatch.setattr(tools, "_cache_root", lambda: workspace.parent / ".cache")
    monkeypatch.setattr(
        tools,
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
    monkeypatch.setattr(tools, "_cache_root", lambda: workspace.parent / ".cache")
    calls: list[dict[str, object]] = []
    monkeypatch.setattr(
        tools,
        "enqueue_doc_refresh",
        _enqueue_documentation_durably(tools, calls),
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
    from contextunity.forge.workspace import service as tools

    source = workspace / "services" / "demo" / "example.py"
    source.parent.mkdir(parents=True)
    source.write_text("def sample() -> str:\n    return 'ok'\n", encoding="utf-8")
    monkeypatch.setattr(tools, "get_config", lambda: _config(workspace))
    monkeypatch.setattr(tools, "_cache_root", lambda: workspace.parent / ".cache")
    local_workspace = tools._workspace()
    repository = tools.open_job_repository(local_workspace)
    enqueue = tools._enqueue_code_map_refresh

    def enqueue_then_transition(local: object, *, force: bool = False) -> object:
        queued = enqueue(local, force=force, bypass_debounce=True)  # type: ignore[arg-type]
        if durable_state == "queued":
            return queued
        claim = repository.claim(workspace_id=local_workspace.workspace_id, owner="checkpoint-race")
        assert claim is not None
        if durable_state == "succeeded":
            repository.complete(claim, result_code="rebuilt")
        return queued

    monkeypatch.setattr(tools, "_enqueue_code_map_refresh", enqueue_then_transition)
    receipt = tools.session_checkpoint(refresh_docs="skip")

    assert receipt.code_map.status == "queued"
    assert receipt.jobs[0].state == durable_state
    assert receipt.terminal_state == terminal_state
    assert receipt.blockers == []


def test_session_checkpoint_blocks_inconsistent_code_map_durable_receipt(
    workspace: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    from contextunity.forge.workspace import service as tools

    source = workspace / "services" / "demo" / "example.py"
    source.parent.mkdir(parents=True)
    source.write_text("def sample() -> str:\n    return 'ok'\n", encoding="utf-8")
    monkeypatch.setattr(tools, "get_config", lambda: _config(workspace))
    monkeypatch.setattr(tools, "_cache_root", lambda: workspace.parent / ".cache")
    enqueue = tools._enqueue_code_map_refresh

    def enqueue_with_bad_sequence(local: object, *, force: bool = False) -> dict[str, object]:
        queued = dict(enqueue(local, force=force))  # type: ignore[arg-type]
        queued["sequence"] = int(queued["sequence"]) + 1
        return queued

    monkeypatch.setattr(tools, "_enqueue_code_map_refresh", enqueue_with_bad_sequence)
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
    monkeypatch.setattr(tools, "_cache_root", lambda: workspace.parent / ".cache")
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
    monkeypatch.setattr(tools, "_cache_root", lambda: workspace.parent / ".cache")
    local_workspace = tools._workspace()
    repository = tools.open_job_repository(local_workspace)
    enqueue = tools.enqueue_doc_refresh

    def enqueue_then_transition(**kwargs: object) -> object:
        queued = enqueue(**kwargs)  # type: ignore[arg-type]
        if durable_state == "queued":
            return queued
        claim = repository.claim(workspace_id=local_workspace.workspace_id, owner="checkpoint-race")
        assert claim is not None
        if durable_state == "succeeded":
            repository.complete(claim, result_code="documentation_updated")
        return queued

    monkeypatch.setattr(tools, "enqueue_doc_refresh", enqueue_then_transition)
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
    monkeypatch.setattr(tools, "_cache_root", lambda: workspace.parent / ".cache")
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
    monkeypatch.setattr(tools, "_cache_root", lambda: workspace.parent / ".cache")

    def unavailable_repository(_workspace: object) -> object:
        raise ForgeJobStorageError("secret database path")

    monkeypatch.setattr(checkpoint_admission, "open_job_repository", unavailable_repository)
    receipt = tools.session_checkpoint(refresh_code_map="skip")

    assert receipt.documentation.status == "blocked"
    assert receipt.blockers == ["Documentation queue refresh failed: FORGE_JOB_STORAGE"]


def test_session_checkpoint_does_not_swallow_code_map_programming_error(
    workspace: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    from contextunity.forge.workspace import service as tools

    source = workspace / "services" / "demo" / "example.py"
    source.parent.mkdir(parents=True)
    source.write_text("def sample() -> str:\n    return 'ok'\n", encoding="utf-8")
    monkeypatch.setattr(tools, "get_config", lambda: _config(workspace))
    monkeypatch.setattr(tools, "_cache_root", lambda: workspace.parent / ".cache")

    def programming_error(*_args: object, **_kwargs: object) -> object:
        raise KeyError("unexpected internal seam")

    monkeypatch.setattr(tools, "_enqueue_code_map_refresh", programming_error)

    with pytest.raises(KeyError, match="unexpected internal seam"):
        tools.session_checkpoint(refresh_docs="skip")
