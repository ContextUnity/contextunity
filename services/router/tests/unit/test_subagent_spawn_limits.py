"""Public seam tests for sub-agent depth, tenant, and session limits."""

from __future__ import annotations

from collections.abc import Generator

import pytest

from contextunity.router.modules.tools import subagent_tools

from .subagent_spawn_limits_support import (
    RecordingWorkerClient,
    RecordingWorkerClientFactory,
    StaticManifestGenerator,
    access_token,
    invoke_spawn_tool,
    nested_token,
    spawn_input,
)


@pytest.fixture
def worker_boundary() -> Generator[RecordingWorkerClient, None, None]:
    worker = RecordingWorkerClient()
    subagent_tools.configure_subagent_spawner(
        manifest_generator=StaticManifestGenerator(),
        worker_client_factory=RecordingWorkerClientFactory(worker),
    )
    try:
        yield worker
    finally:
        subagent_tools.configure_subagent_spawner()


@pytest.mark.asyncio
async def test_spawn_tool_reads_ambient_token_before_conflicting_tenant_resolution(
    worker_boundary: RecordingWorkerClient,
) -> None:
    with access_token(nested_token(0, tenant_id="tenant_a")):
        result = await invoke_spawn_tool(
            subagent_tools.spawn_subagent,
            spawn_input("conflicting-tenant", tenant_id="tenant_b"),
        )

    assert result["success"] is False
    assert result["error"] == "tenant_access_denied"
    assert worker_boundary.workflows == []
    assert worker_boundary.access_tokens == []


@pytest.mark.asyncio
async def test_spawn_tool_enforces_depth_and_session_limits_at_public_spawner_boundary(
    worker_boundary: RecordingWorkerClient,
) -> None:
    with access_token(nested_token(subagent_tools.MAX_SUBAGENT_DEPTH)):
        depth_denied = await invoke_spawn_tool(
            subagent_tools.spawn_subagent,
            spawn_input("depth-denied"),
        )

    with access_token(nested_token(subagent_tools.MAX_SUBAGENT_DEPTH - 1)):
        depth_allowed = await invoke_spawn_tool(
            subagent_tools.spawn_subagent,
            spawn_input("depth-allowed"),
        )

    with access_token(nested_token(0)):
        budget_results = [
            await invoke_spawn_tool(
                subagent_tools.spawn_subagent,
                spawn_input("budget-exhaustion"),
            )
            for _ in range(subagent_tools.MAX_SPAWNS_PER_SESSION + 1)
        ]
        reset_session = await invoke_spawn_tool(
            subagent_tools.spawn_subagent,
            spawn_input("budget-reset"),
        )
    assert depth_denied["success"] is False
    assert depth_denied["error"] == "max_depth_exceeded"
    assert depth_allowed["success"] is True
    assert all(result["success"] for result in budget_results[:-1])
    assert budget_results[-1]["success"] is False
    assert budget_results[-1]["error"] == "spawn_budget_exhausted"
    assert reset_session["success"] is True
    assert [workflow.session_id for workflow in worker_boundary.workflows] == [
        "depth-allowed",
        *("budget-exhaustion",) * subagent_tools.MAX_SPAWNS_PER_SESSION,
        "budget-reset",
    ]


pytestmark = pytest.mark.ordinary
