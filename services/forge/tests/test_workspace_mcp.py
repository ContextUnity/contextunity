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
from io import BytesIO
from pathlib import Path
from types import SimpleNamespace

import pytest

from contextunity.forge.workspace.exceptions import (
    LocalEvidenceInvalidArgumentError,
    LocalEvidenceInvariantError,
    LocalEvidenceUnavailableError,
)


def _run_git(root: Path, *args: str) -> None:
    env = os.environ.copy()
    for name in (
        "GIT_ALTERNATE_OBJECT_DIRECTORIES",
        "GIT_COMMON_DIR",
        "GIT_CONFIG",
        "GIT_CONFIG_COUNT",
        "GIT_CONFIG_PARAMETERS",
        "GIT_CEILING_DIRECTORIES",
        "GIT_DIR",
        "GIT_DISCOVERY_ACROSS_FILESYSTEM",
        "GIT_GRAFT_FILE",
        "GIT_IMPLICIT_WORK_TREE",
        "GIT_INDEX_FILE",
        "GIT_INTERNAL_SUPER_PREFIX",
        "GIT_NAMESPACE",
        "GIT_NO_REPLACE_OBJECTS",
        "GIT_OBJECT_DIRECTORY",
        "GIT_PREFIX",
        "GIT_QUARANTINE_PATH",
        "GIT_REPLACE_REF_BASE",
        "GIT_SHALLOW_FILE",
        "GIT_WORK_TREE",
    ):
        env.pop(name, None)
    subprocess.run(["git", *args], cwd=root, check=True, capture_output=True, env=env)


def _commit_initial_worktree(root: Path) -> None:
    empty_hooks = root / ".empty-git-hooks"
    empty_hooks.mkdir(exist_ok=True)
    _run_git(root, "init")
    _run_git(root, "config", "core.hooksPath", str(empty_hooks.resolve()))
    _run_git(root, "config", "user.email", "tests@example.invalid")
    _run_git(root, "config", "user.name", "ContextUnity tests")
    (root / "README.md").write_text("fixture\n", encoding="utf-8")
    _run_git(root, "add", "README.md")
    _run_git(root, "commit", "-m", "fixture")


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


@pytest.fixture
def workspace(tmp_path: Path) -> Path:
    root = tmp_path / "contextunity"
    root.mkdir()
    _commit_initial_worktree(root)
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
        profile = kwargs.get("profile")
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
    events = asyncio.run(tools.read_workspace_job_events(subscription.subscription_id))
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
async def test_code_map_lease_loss_cancels_publication_and_cleans_deferred_build(
    workspace: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    from contextunity.forge.jobs import runner
    from contextunity.forge.jobs.contracts import CODE_MAP_REFRESH_KIND
    from contextunity.forge.jobs.errors import ForgeJobConflictError
    from contextunity.forge.jobs.registry import ForgeJobRegistry
    from contextunity.forge.jobs.repository import ForgeJobRepository
    from contextunity.forge.workspace.code_map import refresh_job
    from contextunity.forge.workspace.identity import LocalWorkspace

    cache = workspace / ".cache"
    cache.mkdir()
    local_workspace = LocalWorkspace(
        root=workspace,
        workspace_root=workspace.parent,
        cache_dir=cache,
        workspace_id="workspace-1",
    )
    repository = ForgeJobRepository(cache / "jobs.sqlite3")
    repository.enqueue(
        workspace_id=local_workspace.workspace_id,
        kind=CODE_MAP_REFRESH_KIND,
        resource_key="code-map",
        revision="revision-1",
        payload={},
    )
    target = cache / "code-map.sqlite"
    target.write_bytes(b"prior-valid-index")
    started = threading.Event()
    release = threading.Event()

    def blocked_build(_root: Path, database: Path, *, force: bool) -> dict[str, str]:
        assert force is True
        database.write_bytes(b"unpublished-index")
        started.set()
        release.wait(timeout=2)
        return {"status": "rebuilt"}

    def lose_lease(*_args: object, **_kwargs: object) -> None:
        raise ForgeJobConflictError("lost")

    monkeypatch.setattr(refresh_job, "desired_code_map_revision", lambda _root: "revision-1")
    monkeypatch.setattr(refresh_job.index_builder, "build", blocked_build)
    monkeypatch.setattr(repository, "renew", lose_lease)
    monkeypatch.setattr(runner, "HEARTBEAT_INTERVAL_SECONDS", 0.01)
    registry = ForgeJobRegistry()
    refresh_job.register_code_map_refresh_job(registry, repository, local_workspace)

    assert await runner.run_forge_job_once(
        repository, local_workspace.workspace_id, registry, owner="worker-1"
    )
    assert started.is_set()
    assert target.read_bytes() == b"prior-valid-index"

    release.set()
    for _ in range(100):
        if not list(cache.glob(".code-map.*.sqlite")):
            break
        await asyncio.sleep(0.01)
    assert list(cache.glob(".code-map.*.sqlite")) == []
    assert target.read_bytes() == b"prior-valid-index"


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


def test_parallel_auto_refresh_requests_share_one_durable_job(
    workspace: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    from contextunity.forge.workspace import service as tools

    (workspace / "packages").mkdir()
    monkeypatch.setattr(tools, "get_config", lambda: _config(workspace))
    monkeypatch.setattr(tools, "_cache_root", lambda: workspace.parent / ".cache")
    local_workspace = tools._workspace()
    monkeypatch.setattr(tools, "_workspace", lambda: local_workspace)
    job_ids: set[str] = set()

    for _ in range(4):
        pending = tools.code_map_query(operation="doctor", refresh="auto")
        assert pending.status == "pending"
        job_ids.add(pending.job_id)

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

    assert stale.status == "stale"
    assert stale.index_state == "stale"
    assert stale.result_available is True
    assert stale.result["nodes"]
    assert pending.status == "pending"
    assert pending.index_state == "stale"
    assert pending.result_available is True
    assert pending.result["nodes"]
    assert pending.job_id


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
    _commit_initial_worktree(workspace)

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


def test_git_reads_disable_repository_fsmonitor_helper(workspace: Path) -> None:
    from contextunity.forge.workspace.identity import run_git

    sentinel = workspace / "fsmonitor-ran"
    helper = workspace / "fsmonitor-helper.sh"
    helper.write_text(f"#!/bin/sh\ntouch '{sentinel}'\nexit 0\n", encoding="utf-8")
    helper.chmod(0o700)
    _run_git(workspace, "config", "core.fsmonitor", str(helper))

    run_git(workspace, "status", "--porcelain=v1", "-z")

    assert not sentinel.exists()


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
    }
    expected_mutating = {
        "enqueue_doc_refresh",
        "enqueue_doc_delete",
        "enqueue_doc_rename",
        "code_map_build",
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
    assert "does not run" in tools["enqueue_doc_refresh"].description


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
        return {"job_id": "job-1", "status": "queued"}

    monkeypatch.setattr(tools, "get_config", lambda: _config(workspace))
    monkeypatch.setattr(tools, "_cache_root", lambda: workspace.parent / ".cache")
    monkeypatch.setattr(tools, "enqueue_doc_refresh", enqueue)

    first = tools.session_checkpoint()
    second = tools.session_checkpoint()

    expected = f"{workspace.name}/docs/architecture/local-evidence.md"
    assert first.documentation.status == "queued"
    assert first.documentation.job_ids == ["job-1"]
    assert calls == [[expected]]
    assert second.reused is True
    assert second.documentation.job_ids == ["job-1"]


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

    def enqueue(
        *, paths: list[str], deleted_source_paths: list[str], workspace: object
    ) -> dict[str, str]:
        calls.append({"paths": paths, "deleted_source_paths": deleted_source_paths})
        return {"job_id": "job-1", "status": "queued"}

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

    def enqueue(
        *, paths: list[str], deleted_source_paths: list[str], workspace: object
    ) -> dict[str, str]:
        assert len(paths) + len(deleted_source_paths) <= 64
        calls.append({"paths": paths, "deleted_source_paths": deleted_source_paths})
        return {"job_id": f"job-{len(calls)}", "status": "queued"}

    monkeypatch.setattr(tools, "get_config", lambda: _config(workspace))
    monkeypatch.setattr(tools, "_cache_root", lambda: workspace.parent / ".cache")
    monkeypatch.setattr(tools, "enqueue_doc_refresh", enqueue)

    receipt = tools.session_checkpoint()

    assert receipt.documentation.status == "queued"
    assert receipt.documentation.job_ids == ["job-1", "job-2"]
    assert [len(call["paths"]) for call in calls] == [64, 1]
    assert all(call["deleted_source_paths"] == [] for call in calls)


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
        return {"job_id": queued["job_id"], "status": queued["state"]}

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
            raise OSError("queue unavailable")
        return {"job_id": "job-1", "status": "queued"}

    monkeypatch.setattr(tools, "get_config", lambda: _config(workspace))
    monkeypatch.setattr(tools, "_cache_root", lambda: workspace.parent / ".cache")
    monkeypatch.setattr(tools, "enqueue_doc_refresh", enqueue)

    receipt = tools.session_checkpoint()

    assert receipt.documentation.status == "blocked"
    assert receipt.documentation.job_ids == ["job-1"]
    assert calls == 2
    assert any("FORGE_LOCAL_EVIDENCE_UNAVAILABLE" in blocker for blocker in receipt.blockers)


def test_session_checkpoint_never_splits_rename_pair_at_batch_boundary(
    workspace: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    from contextunity.forge.workspace import service as tools

    docs_root = workspace / "docs" / "batch"
    docs_root.mkdir(parents=True)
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
            raise OSError("queue unavailable")
        return {"job_id": "job-1", "status": "queued"}

    monkeypatch.setattr(tools, "get_config", lambda: _config(workspace))
    monkeypatch.setattr(tools, "_cache_root", lambda: workspace.parent / ".cache")
    monkeypatch.setattr(tools, "enqueue_doc_refresh", enqueue)

    receipt = tools.session_checkpoint()

    new_path = f"{workspace.name}/docs/new.md"
    assert receipt.documentation.status == "blocked"
    assert receipt.documentation.job_ids == ["job-1"]
    assert len(calls[0]["paths"]) == 63
    assert new_path not in calls[0]["paths"]
    assert calls[0]["deleted_source_paths"] == []
    assert calls[1] == {"paths": [new_path], "deleted_source_paths": ["docs/old.md"]}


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
        return {"job_id": f"job-{len(calls)}", "status": "queued"}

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


def test_session_checkpoint_receipt_changes_when_dirty_document_content_changes(
    workspace: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    from contextunity.forge.workspace import service as tools

    doc = workspace / "docs" / "architecture" / "mutable.md"
    doc.parent.mkdir(parents=True)
    doc.write_text("# First\n", encoding="utf-8")
    calls: list[list[str]] = []

    def enqueue(
        *, paths: list[str], deleted_source_paths: list[str], workspace: object
    ) -> dict[str, str]:
        calls.append(paths)
        return {"job_id": f"job-{len(calls)}", "status": "queued"}

    monkeypatch.setattr(tools, "get_config", lambda: _config(workspace))
    monkeypatch.setattr(tools, "_cache_root", lambda: workspace.parent / ".cache")
    monkeypatch.setattr(tools, "enqueue_doc_refresh", enqueue)

    first = tools.session_checkpoint(refresh_code_map="skip")
    doc.write_text("# Second\n", encoding="utf-8")
    second = tools.session_checkpoint(refresh_code_map="skip")

    assert first.changed_set_fingerprint != second.changed_set_fingerprint
    assert second.reused is False
    assert len(calls) == 2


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
        lambda **_kwargs: {"job_id": "job-1", "status": "queued"},
    )

    receipt = tools.session_checkpoint(expected_paths=["docs/allowed.md"], refresh_code_map="skip")

    assert receipt.documentation.status == "queued"
    assert ".env.local" in receipt.unowned_paths


def test_session_checkpoint_key_includes_refresh_policy(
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
        assert paths is not None
        calls.append(paths)
        return {"job_id": "job-1", "status": "queued"}

    monkeypatch.setattr(tools, "get_config", lambda: _config(workspace))
    monkeypatch.setattr(tools, "_cache_root", lambda: workspace.parent / ".cache")
    monkeypatch.setattr(tools, "enqueue_doc_refresh", enqueue)

    skipped = tools.session_checkpoint(refresh_docs="skip")
    queued = tools.session_checkpoint(refresh_docs="auto")

    assert skipped.documentation.status == "skipped"
    assert queued.reused is False
    assert queued.documentation.status == "queued"
    assert len(calls) == 1


def test_session_checkpoint_reports_doc_queue_rejection_without_false_success(
    workspace: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    from contextunity.forge.workspace import service as tools

    doc = workspace / "docs" / "architecture" / "local-evidence.md"
    doc.parent.mkdir(parents=True)
    doc.write_text("# Local evidence\n", encoding="utf-8")
    monkeypatch.setattr(tools, "get_config", lambda: _config(workspace))
    monkeypatch.setattr(tools, "_cache_root", lambda: workspace.parent / ".cache")
    monkeypatch.setattr(
        tools,
        "enqueue_doc_refresh",
        lambda **_kwargs: (_ for _ in ()).throw(ValueError("queue unavailable")),
    )

    receipt = tools.session_checkpoint()

    assert receipt.documentation.status == "blocked"
    assert receipt.documentation.job_ids == []
    assert any("FORGE_LOCAL_EVIDENCE_INVARIANT" in blocker for blocker in receipt.blockers)


def test_session_checkpoint_normalizes_operational_queue_failure(
    workspace: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    from contextunity.forge.workspace import service as tools

    doc = workspace / "docs" / "architecture" / "local-evidence.md"
    doc.parent.mkdir(parents=True)
    doc.write_text("# Local evidence\n", encoding="utf-8")
    monkeypatch.setattr(tools, "get_config", lambda: _config(workspace))
    monkeypatch.setattr(tools, "_cache_root", lambda: workspace.parent / ".cache")
    monkeypatch.setattr(
        tools,
        "enqueue_doc_refresh",
        lambda **_kwargs: (_ for _ in ()).throw(OSError("queue unavailable")),
    )

    receipt = tools.session_checkpoint()

    assert receipt.documentation.status == "blocked"
    assert any("FORGE_LOCAL_EVIDENCE_UNAVAILABLE" in blocker for blocker in receipt.blockers)


def test_session_checkpoint_returns_partial_receipt_after_index_failure(
    workspace: Path,
    monkeypatch: pytest.MonkeyPatch,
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
        lambda *_args, **_kwargs: (_ for _ in ()).throw(OSError("index unavailable")),
    )
    monkeypatch.setattr(
        tools,
        "enqueue_doc_refresh",
        lambda **_kwargs: {"job_id": "job-1", "status": "queued"},
    )

    receipt = tools.session_checkpoint()

    assert receipt.code_map.status == "blocked"
    assert receipt.documentation.status == "queued"
    assert any("FORGE_LOCAL_EVIDENCE_UNAVAILABLE" in blocker for blocker in receipt.blockers)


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


def test_session_checkpoint_blocks_malformed_queue_result(
    workspace: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    from contextunity.forge.workspace import service as tools

    doc = workspace / "docs" / "architecture" / "local-evidence.md"
    doc.parent.mkdir(parents=True)
    doc.write_text("# Local evidence\n", encoding="utf-8")
    monkeypatch.setattr(tools, "get_config", lambda: _config(workspace))
    monkeypatch.setattr(tools, "_cache_root", lambda: workspace.parent / ".cache")
    monkeypatch.setattr(tools, "enqueue_doc_refresh", lambda **_kwargs: {})

    receipt = tools.session_checkpoint()

    assert receipt.documentation.status == "blocked"
    assert receipt.documentation.job_ids == []
    assert any("FORGE_LOCAL_EVIDENCE_INVARIANT" in blocker for blocker in receipt.blockers)


def test_session_checkpoint_blocks_rejected_queue_status(
    workspace: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    from contextunity.forge.workspace import service as tools

    doc = workspace / "docs" / "architecture" / "local-evidence.md"
    doc.parent.mkdir(parents=True)
    doc.write_text("# Local evidence\n", encoding="utf-8")
    monkeypatch.setattr(tools, "get_config", lambda: _config(workspace))
    monkeypatch.setattr(tools, "_cache_root", lambda: workspace.parent / ".cache")
    monkeypatch.setattr(
        tools,
        "enqueue_doc_refresh",
        lambda **_kwargs: {"job_id": "job-1", "status": "rejected"},
    )

    receipt = tools.session_checkpoint()

    assert receipt.documentation.status == "blocked"
    assert receipt.documentation.job_ids == []
    assert any("FORGE_LOCAL_EVIDENCE_INVARIANT" in blocker for blocker in receipt.blockers)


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
    monkeypatch.setattr(tools, "get_config", lambda: _config(workspace))
    monkeypatch.setattr(tools, "_cache_root", lambda: workspace.parent / ".cache")
    monkeypatch.setattr(
        tools,
        "enqueue_doc_refresh",
        lambda **kwargs: calls.append(kwargs) or {"job_id": "job-1", "status": "queued"},
    )

    receipt = tools.session_checkpoint()

    assert receipt.documentation.status == "queued"
    assert receipt.documentation.job_ids == ["job-1"]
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
    monkeypatch.setattr(tools, "get_config", lambda: _config(workspace))
    monkeypatch.setattr(tools, "_cache_root", lambda: workspace.parent / ".cache")
    monkeypatch.setattr(
        tools,
        "enqueue_doc_refresh",
        lambda **kwargs: calls.append(kwargs) or {"job_id": "job-1", "status": "queued"},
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
    monkeypatch.setattr(tools, "get_config", lambda: _config(workspace))
    monkeypatch.setattr(tools, "_cache_root", lambda: workspace.parent / ".cache")
    monkeypatch.setattr(
        tools,
        "enqueue_doc_refresh",
        lambda **kwargs: calls.append(kwargs) or {"job_id": "job-1", "status": "queued"},
    )

    receipt = tools.session_checkpoint()

    assert receipt.documentation.status == "queued"
    assert receipt.documentation.paths == []
    assert receipt.documentation.deleted_source_paths == ["docs/architecture/local-evidence.md"]
    queued_workspace = calls[0].pop("workspace")
    assert getattr(queued_workspace, "root") == workspace
    assert calls == [{"paths": [], "deleted_source_paths": ["docs/architecture/local-evidence.md"]}]


def test_session_checkpoint_normalizes_malformed_index_failure(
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
        lambda *_args, **_kwargs: (_ for _ in ()).throw(KeyError("corpus_hash")),
    )
    monkeypatch.setattr(
        tools,
        "enqueue_doc_refresh",
        lambda **_kwargs: pytest.fail("source-only checkpoint must not enqueue docs"),
    )

    receipt = tools.session_checkpoint()

    assert receipt.code_map.status == "blocked"
    assert any("FORGE_LOCAL_EVIDENCE_INVARIANT" in blocker for blocker in receipt.blockers)


def test_session_checkpoint_rebuilds_source_index_without_docs_enqueue(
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
        "enqueue_doc_refresh",
        lambda **_kwargs: pytest.fail("source-only checkpoint must not enqueue docs"),
    )

    receipt = tools.session_checkpoint()

    assert receipt.code_map.status == "queued"
    assert receipt.code_map.job_id is not None
    assert receipt.code_map.doctor_ok is None
    assert receipt.documentation.status == "skipped"
    assert receipt.terminal_state == "pending"
