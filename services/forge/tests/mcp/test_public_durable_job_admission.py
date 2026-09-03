"""Public stdio MCP regression coverage for durable Code Map job admission."""

from __future__ import annotations

import asyncio
import os
import sys
import time
from pathlib import Path
from typing import Protocol, TypeGuard, runtime_checkable

import pytest
from contextunity.core.narrowing import as_int, as_str, object_attr
from fastmcp.client import Client, PythonStdioTransport
from fastmcp.exceptions import ToolError
from support.canonical_git import CanonicalGit
from support.workspace_mcp_fixtures import build_code_map_for_test

pytest_plugins = ("support.workspace_mcp_fixtures",)


@runtime_checkable
class _AdmissionProjection(Protocol):
    """The public job-admission shape returned by the stdio MCP producer."""

    job_id: object
    revision: object
    state: object
    workspace_id: object


@runtime_checkable
class _SubscriptionProjection(Protocol):
    """The public pull-subscription shape returned by the stdio MCP server."""

    job_id: object
    subscription_id: object


def _response_data(response: object) -> object:
    """Return the typed data projection from one successful MCP tool call."""
    data = object_attr(response, "data")
    assert data is not None
    return data


def _as_admission(value: object) -> _AdmissionProjection:
    """Narrow one public build or status projection before reading its fields."""
    assert isinstance(value, _AdmissionProjection)
    return value


def _as_subscription(value: object) -> _SubscriptionProjection:
    """Narrow one public subscription projection before reading its fields."""
    assert isinstance(value, _SubscriptionProjection)
    return value


def _is_object_list(value: object) -> TypeGuard[list[object]]:
    """Narrow the generated MCP event list without an untyped element surface."""
    return isinstance(value, list)


def _event_states(page: object) -> list[str]:
    """Return ordered public lifecycle states from one event-page response."""
    events = object_attr(page, "events")
    assert _is_object_list(events)
    return [as_str(object_attr(event, "state")) for event in events]


async def _build_until_admitted(client: Client[PythonStdioTransport]) -> object:
    """Retry only the public temporary capacity response within its bounded remedy window."""
    deadline = time.monotonic() + 5
    while True:
        try:
            return await client.call_tool("code_map_build", {"force": False})
        except ToolError as error:
            if "FORGE_MCP_CAPACITY" not in str(error) or time.monotonic() >= deadline:
                raise
            await asyncio.sleep(0.01)


@pytest.mark.asyncio
async def test_public_stdio_concurrent_admission_coalesces_and_subscriptions_remain_independent(
    workspace: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Concurrent production MCP producers share one durable job and independent cursors."""
    from contextunity.forge.workspace import service as tools

    source = workspace / "packages" / "core" / "example.py"
    source.parent.mkdir(parents=True)
    source.write_text("def example() -> str:\n    return 'ok'\n", encoding="utf-8")
    git = CanonicalGit.at(workspace)
    git.seed_isolated_cli()
    git.restore_real_run_git(monkeypatch)
    code_map_database = build_code_map_for_test(tools)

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

    async with (
        Client(
            PythonStdioTransport(
                helper,
                python_cmd=sys.executable,
                env=environment,
                cwd=str(Path(__file__).parents[3]),
            ),
            timeout=10,
        ) as first_client,
        Client(
            PythonStdioTransport(
                helper,
                python_cmd=sys.executable,
                env=environment,
                cwd=str(Path(__file__).parents[3]),
            ),
            timeout=10,
        ) as second_client,
    ):
        first_build, second_build = await asyncio.gather(
            _build_until_admitted(first_client),
            _build_until_admitted(second_client),
        )
        first_admission = _as_admission(_response_data(first_build))
        second_admission = _as_admission(_response_data(second_build))
        job_id = as_str(first_admission.job_id)

        assert job_id == as_str(second_admission.job_id)
        assert as_str(first_admission.workspace_id) == as_str(second_admission.workspace_id)
        assert as_str(first_admission.revision) == as_str(second_admission.revision)
        assert as_str(first_admission.state) == as_str(second_admission.state) == "queued"

        first_status, second_status = await asyncio.gather(
            first_client.call_tool("get_workspace_job_status", {"job_id": job_id}),
            second_client.call_tool("get_workspace_job_status", {"job_id": job_id}),
        )
        first_durable = _as_admission(_response_data(first_status))
        second_durable = _as_admission(_response_data(second_status))
        assert as_str(first_durable.job_id) == as_str(second_durable.job_id) == job_id
        assert as_str(first_durable.revision) == as_str(second_durable.revision)
        assert as_str(first_durable.state) == as_str(second_durable.state) == "queued"

        first_subscription, second_subscription = await asyncio.gather(
            first_client.call_tool(
                "subscribe_workspace_job",
                {"job_id": job_id, "consumer_key": "coalesced-first-reader"},
            ),
            second_client.call_tool(
                "subscribe_workspace_job",
                {"job_id": job_id, "consumer_key": "coalesced-second-reader"},
            ),
        )
        first_reader = _as_subscription(_response_data(first_subscription))
        second_reader = _as_subscription(_response_data(second_subscription))
        first_subscription_id = as_str(first_reader.subscription_id)
        second_subscription_id = as_str(second_reader.subscription_id)
        assert as_str(first_reader.job_id) == as_str(second_reader.job_id) == job_id
        assert first_subscription_id != second_subscription_id

        first_page = await first_client.call_tool(
            "read_workspace_job_events",
            {"subscription_id": first_subscription_id, "limit": 1},
        )
        second_page = await second_client.call_tool(
            "read_workspace_job_events",
            {"subscription_id": second_subscription_id, "limit": 1},
        )
        first_events = _response_data(first_page)
        second_events = _response_data(second_page)
        assert _event_states(first_events) == _event_states(second_events) == ["queued"]
        assert as_int(object_attr(first_events, "next_cursor")) == 1
        assert as_int(object_attr(second_events, "next_cursor")) == 1

        await first_client.call_tool(
            "acknowledge_workspace_job_events",
            {"subscription_id": first_subscription_id, "cursor": 1},
        )
        second_replay = _response_data(
            await second_client.call_tool(
                "read_workspace_job_events",
                {"subscription_id": second_subscription_id, "limit": 1},
            )
        )
        assert _event_states(second_replay) == ["queued"]
        assert as_int(object_attr(second_replay, "next_cursor")) == 1
