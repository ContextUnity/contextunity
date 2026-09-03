"""Public stdio MCP contracts for durable Forge workspace-job projections."""

from __future__ import annotations

import os
import sys
from pathlib import Path
from typing import Protocol, TypeGuard, runtime_checkable

import pytest
from contextunity.core.narrowing import as_int, as_str, object_attr
from fastmcp.client import Client, PythonStdioTransport
from support.canonical_git import CanonicalGit
from support.workspace_mcp_fixtures import build_code_map_for_test, workspace_config

from contextunity.forge.jobs.contracts import CODE_MAP_REFRESH_KIND
from contextunity.forge.jobs.repository import ForgeJobRepository

pytest_plugins = ("support.workspace_mcp_fixtures",)


@runtime_checkable
class _EventProjection(Protocol):
    """The public event shape returned by FastMCP's generated response model."""

    state: object


def _response_data(response: object) -> object:
    """Return the typed data projection from one successful MCP tool call."""
    data = object_attr(response, "data")
    assert data is not None
    return data


def _is_object_list(value: object) -> TypeGuard[list[object]]:
    """Narrow a FastMCP response list without accepting an untyped element surface."""
    return isinstance(value, list)


def _event_states(page: object) -> list[str]:
    """Return the public state sequence from one paged job-event response."""
    events = object_attr(page, "events")
    assert _is_object_list(events)
    projections: list[_EventProjection] = []
    for event in events:
        assert isinstance(event, _EventProjection)
        projections.append(event)
    return [as_str(event.state) for event in projections]


@pytest.mark.asyncio
async def test_registered_stdio_job_tools_page_redacted_events_with_independent_cursors(
    workspace: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """The registered local adapter exposes one terminal job safely to independent readers."""
    from contextunity.forge.workspace import service as tools

    source = workspace / "packages" / "core" / "example.py"
    source.parent.mkdir(parents=True)
    source.write_text("def example() -> str:\n    return 'ok'\n", encoding="utf-8")
    git = CanonicalGit.at(workspace)
    git.seed_isolated_cli()
    git.restore_real_run_git(monkeypatch)
    monkeypatch.setattr(tools, "get_config", lambda: workspace_config(workspace))
    local_workspace = tools.current_workspace()
    code_map_database = build_code_map_for_test(tools)

    secret_resource_key = "tenant/acme/secret-resource-key"
    repository = ForgeJobRepository(local_workspace.cache_dir / "forge-jobs.sqlite3")
    queued = repository.enqueue(
        workspace_id=local_workspace.workspace_id,
        kind=CODE_MAP_REFRESH_KIND,
        resource_key=secret_resource_key,
        revision="job-events-revision",
        payload={},
    )
    claim = repository.claim(workspace_id=local_workspace.workspace_id, owner="job-events-worker")
    assert claim is not None
    repository.complete(claim, result_code="rebuilt")

    environment = dict(os.environ)
    environment.update(
        {
            "MONOREPO_ROOT": str(workspace),
            "FORGE_WORKSPACE_ROOT": str(workspace.parent),
            "FORGE_WORKSPACE_CACHE_ROOT": str(workspace.parent / ".cache"),
            "CU_FORGE_MCP_RUNTIME_DIR": str(workspace.parent / "runtime"),
            "CU_FORGE_MCP_CAPACITY_GLOBAL": "4",
            "CU_FORGE_MCP_CAPACITY_HEAVY": "1",
            "CU_FORGE_MCP_CAPACITY_LONG_POLL": "1",
            "CU_TEST_CODE_MAP_DATABASE": str(code_map_database),
        }
    )
    helper = Path(__file__).parents[1] / "support" / "workspace_stdio_server.py"

    async with Client(
        PythonStdioTransport(
            helper,
            python_cmd=sys.executable,
            env=environment,
            cwd=str(Path(__file__).parents[4]),
        ),
        timeout=10,
    ) as client:
        registered_tools = {tool.name for tool in await client.list_tools()}
        assert {
            "get_workspace_job_status",
            "subscribe_workspace_job",
            "read_workspace_job_events",
            "acknowledge_workspace_job_events",
        } <= registered_tools

        status = _response_data(
            await client.call_tool("get_workspace_job_status", {"job_id": queued["job_id"]})
        )
        assert as_str(object_attr(status, "state")) == "succeeded"
        assert as_str(object_attr(status, "result_code")) == "rebuilt"
        assert as_str(object_attr(status, "resource_key_hash")) != secret_resource_key
        assert "resource_key=" not in str(status)
        assert secret_resource_key not in str(status)

        first_subscription = _response_data(
            await client.call_tool(
                "subscribe_workspace_job",
                {"job_id": queued["job_id"], "consumer_key": "first-reader"},
            )
        )
        second_subscription = _response_data(
            await client.call_tool(
                "subscribe_workspace_job",
                {"job_id": queued["job_id"], "consumer_key": "second-reader"},
            )
        )
        first_subscription_id = as_str(object_attr(first_subscription, "subscription_id"))
        second_subscription_id = as_str(object_attr(second_subscription, "subscription_id"))

        first_page = _response_data(
            await client.call_tool(
                "read_workspace_job_events",
                {"subscription_id": first_subscription_id, "limit": 2},
            )
        )
        assert _event_states(first_page) == ["queued", "running"]
        assert as_int(object_attr(first_page, "next_cursor")) == 2
        assert secret_resource_key not in str(first_page)
        assert "resource_key=" not in str(first_page)

        await client.call_tool(
            "acknowledge_workspace_job_events",
            {
                "subscription_id": first_subscription_id,
                "cursor": as_int(object_attr(first_page, "next_cursor")),
            },
        )
        first_terminal_page = _response_data(
            await client.call_tool(
                "read_workspace_job_events",
                {"subscription_id": first_subscription_id, "limit": 2},
            )
        )
        assert _event_states(first_terminal_page) == ["succeeded"]
        assert as_int(object_attr(first_terminal_page, "next_cursor")) == 3
        assert secret_resource_key not in str(first_terminal_page)
        assert "resource_key=" not in str(first_terminal_page)

        second_page = _response_data(
            await client.call_tool(
                "read_workspace_job_events",
                {"subscription_id": second_subscription_id, "limit": 1},
            )
        )
        assert _event_states(second_page) == ["queued"]
        assert as_int(object_attr(second_page, "next_cursor")) == 1
        assert secret_resource_key not in str(second_page)
        assert "resource_key=" not in str(second_page)
        await client.call_tool(
            "acknowledge_workspace_job_events",
            {
                "subscription_id": second_subscription_id,
                "cursor": as_int(object_attr(second_page, "next_cursor")),
            },
        )
        second_remaining_page = _response_data(
            await client.call_tool(
                "read_workspace_job_events",
                {"subscription_id": second_subscription_id, "limit": 2},
            )
        )
        assert _event_states(second_remaining_page) == ["running", "succeeded"]
        assert as_int(object_attr(second_remaining_page, "next_cursor")) == 3
        assert secret_resource_key not in str(second_remaining_page)
        assert "resource_key=" not in str(second_remaining_page)
