"""Code Map refresh-admission public-seam tests."""

from __future__ import annotations

import asyncio
import time
from collections.abc import Callable
from pathlib import Path

import pytest
from contextunity.core.narrowing import as_json_dict, as_str
from support.workspace_mcp_fixtures import workspace_config

from contextunity.forge.jobs.runtime import open_job_repository
from contextunity.forge.workspace import code_map_query as code_map_query_owner
from contextunity.forge.workspace.identity import LocalWorkspace

pytest_plugins = ("support.workspace_mcp_fixtures",)


def test_auto_refresh_is_durable_and_returns_before_build(
    workspace: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    from contextunity.forge.jobs.registry import ForgeJobRegistry
    from contextunity.forge.jobs.runner import run_forge_job_once
    from contextunity.forge.workspace import code_map_currentness
    from contextunity.forge.workspace import service as tools
    from contextunity.forge.workspace.code_map.refresh_job import register_code_map_refresh_job
    from contextunity.forge.workspace.code_map_request import QueryDeadline

    source = workspace / "packages" / "core" / "example.py"
    source.parent.mkdir(parents=True)
    source.write_text("def example() -> str:\n    return 'ok'\n", encoding="utf-8")
    monkeypatch.setattr(tools, "get_config", lambda: workspace_config(workspace))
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


@pytest.mark.asyncio
async def test_forced_code_map_refreshes_have_unique_durable_identity(
    workspace: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    from fastmcp import Client, FastMCP

    from contextunity.forge import config as forge_config
    from contextunity.forge.jobs.registry import ForgeJobRegistry
    from contextunity.forge.jobs.runner import run_forge_job_once
    from contextunity.forge.lab.mcp.tools import workspace as workspace_tools
    from contextunity.forge.workspace import service as workspace_service
    from contextunity.forge.workspace.code_map.refresh_job import register_code_map_refresh_job

    source = workspace / "packages" / "core" / "example.py"
    source.parent.mkdir(parents=True)
    source.write_text("def example() -> str:\n    return 'ok'\n", encoding="utf-8")
    config = workspace_config(workspace).model_copy(update={"code_map_refresh_quiet_delay_ms": 0})
    monkeypatch.setattr(forge_config, "get_config", lambda: config)
    local_workspace = workspace_service.current_workspace()
    local_server = FastMCP("force-currentness")
    workspace_tools.register(local_server)
    repository = open_job_repository(local_workspace)
    registry = ForgeJobRegistry()
    register_code_map_refresh_job(registry, repository, local_workspace)

    async with Client(local_server) as client:
        current_build = await client.call_tool("code_map_build", {"force": False})
        assert current_build.structured_content is not None
        current_request = as_json_dict(current_build.structured_content)
        current_job_id = as_str(current_request["job_id"])
        assert await run_forge_job_once(
            repository,
            local_workspace.workspace_id,
            registry,
            owner="force-currentness",
        )
        current_status_result = await client.call_tool(
            "get_workspace_job_status", {"job_id": current_job_id}
        )
        assert current_status_result.structured_content is not None
        current_status = as_json_dict(current_status_result.structured_content)
        assert current_status["state"] == "succeeded"
        assert current_status["revision"] == current_request["revision"]

        first_result = await client.call_tool("code_map_build", {"force": True})
        second_result = await client.call_tool("code_map_build", {"force": True})
        assert first_result.structured_content is not None
        assert second_result.structured_content is not None
        first = as_json_dict(first_result.structured_content)
        second = as_json_dict(second_result.structured_content)
        first_job_id = as_str(first["job_id"])
        second_job_id = as_str(second["job_id"])
        first_revision = as_str(first["revision"])
        second_revision = as_str(second["revision"])

        assert first_job_id != second_job_id
        assert first_revision != second_revision
        assert ":force:" in first_revision
        assert ":force:" in second_revision
        assert first["state"] == "queued"
        assert second["state"] == "queued"

        for (job_id, revision), expected_state in zip(
            ((first_job_id, first_revision), (second_job_id, second_revision)),
            ("superseded", "queued"),
            strict=True,
        ):
            status_result = await client.call_tool("get_workspace_job_status", {"job_id": job_id})
            assert status_result.structured_content is not None
            status = as_json_dict(status_result.structured_content)
            assert status["job_id"] == job_id
            assert status["workspace_id"] == local_workspace.workspace_id
            assert status["revision"] == revision
            assert status["state"] == expected_state


def test_forced_query_enqueues_instead_of_building_on_request_path(
    workspace: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    from contextunity.forge.workspace import service as tools

    source = workspace / "packages" / "core" / "example.py"
    source.parent.mkdir(parents=True)
    source.write_text("def example() -> str:\n    return 'ok'\n", encoding="utf-8")
    monkeypatch.setattr(tools, "get_config", lambda: workspace_config(workspace))

    def reject_direct_build(*_args: object, **_kwargs: object) -> None:
        raise AssertionError("direct build")

    monkeypatch.setattr(code_map_query_owner.index_builder, "build", reject_direct_build)

    pending = tools.code_map_query(operation="query", selector="example", refresh="force")

    assert pending.status == "pending"
    assert pending.job_id
    assert ":force:" in pending.revision


@pytest.mark.asyncio
async def test_parallel_doctor_requests_never_enqueue_refresh_work(
    workspace: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    from fastmcp import Client, FastMCP

    from contextunity.forge import config as forge_config
    from contextunity.forge.lab.mcp.tools import workspace as workspace_tools
    from contextunity.forge.workspace import service as tools

    (workspace / "packages").mkdir()
    config = workspace_config(workspace)
    monkeypatch.setattr(tools, "get_config", lambda: config)
    monkeypatch.setattr(forge_config, "get_config", lambda: config)
    tools.current_workspace()
    local_server = FastMCP("parallel-auto-refresh")
    workspace_tools.register(local_server)
    async with Client(local_server) as client:
        responses = await asyncio.gather(
            *[
                client.call_tool("code_map_query", {"operation": "doctor", "refresh": "auto"})
                for _ in range(32)
            ]
        )

    job_ids: set[str] = set()
    for response in responses:
        assert response.structured_content is not None
        pending = as_json_dict(response.structured_content)["result"]
        assert isinstance(pending, dict)
        assert pending["status"] == "stale"
        job_id = pending.get("job_id")
        if isinstance(job_id, str):
            job_ids.add(job_id)

    assert not job_ids
