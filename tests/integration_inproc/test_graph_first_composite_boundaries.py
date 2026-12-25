"""Independent in-process boundaries for graph-first composite retrieval."""

from __future__ import annotations

from typing import cast

import pytest
from contextunity.brain.core.config import BrainConfig
from contextunity.core import BrainClient, ContextToken, SearchScope
from contextunity.core.exceptions import PlatformServiceError
from contextunity.core.search_cells import SearchCellsGateOffError
from contextunity.core.types import is_object_dict
from contextunity.router.cortex.compiler.memory_injection.prompt import format_memory_context_for_prompt
from contextunity.router.cortex.types import GraphState
from langchain_core.messages import HumanMessage

from tests.integration_inproc.brain.harness import BrainHarness
from tests.integration_inproc.graph_first_support import (
    RETRIEVAL_METHODS,
    curate_runbook,
    documentation_command,
    graph_first_env,
    graph_state,
    injecting_format_graph,
    invoke_as,
    memory_of,
)

pytestmark = [pytest.mark.integration, pytest.mark.inproc]


async def _seed_engram(harness: BrainHarness, token: ContextToken, *, seed_id: str, marker: str, markdown: str) -> None:
    async with BrainClient(host=harness.address, token=token, tenant_id="tenant-a") as client:
        created = await client.ingest_document(
            command=documentation_command(
                tenant_id="tenant-a",
                user_id="user-a",
                source_path=f"docs/tenant-a-{seed_id}.md",
                records={f"tenant-a:{seed_id}": (marker, seed_id)},
                scope_path=None,
            )
        )
        assert created.outcome == "created"
        cells = (
            await client.search_cells(
                tenant_id="tenant-a", query_text=marker, scope=SearchScope(mode="tenant"), limit=1
            )
        ).require_applied()
        assert len(cells) == 1
        _ = await curate_runbook(client, cells[0].id, markdown)


async def _run(token: ContextToken, query: str) -> tuple[str, object]:
    """One injecting graph run; return the rendered memory prompt and the raw update."""
    state = graph_state(
        token,
        tenant_id="tenant-a",
        trace_id=None,
        session_id="graph-first-composite-boundary",
        allowed_tenants=("tenant-a", "tenant-b"),
    )
    state["messages"] = [HumanMessage(content=query)]
    update = await invoke_as(injecting_format_graph(), token, state)
    assert is_object_dict(update)
    return format_memory_context_for_prompt(cast(GraphState, {**state, **update})) or "", update


def _retrievals(methods: list[str]) -> tuple[str, ...]:
    return tuple(name for name in (method.rsplit("/", 1)[-1] for method in methods) if name in RETRIEVAL_METHODS)


@pytest.mark.asyncio
async def test_graph_first_gateoff_uses_real_brain_gate_without_legacy_retrieval(
    brain_permission_config: BrainConfig, monkeypatch: pytest.MonkeyPatch
) -> None:
    """The Brain-owned gate terminates the graph-first cascade with its typed error."""
    config = brain_permission_config.model_copy(
        update={"search_cells": brain_permission_config.search_cells.model_copy(update={"enabled": False})}
    )
    async with BrainHarness(config=config) as harness:
        token = harness.token(permissions=("brain:read", "memory:read", "memory:write", "router:execute"))
        with graph_first_env(monkeypatch, harness.address):
            with pytest.raises(PlatformServiceError) as raised:
                _ = await _run(token, "gate-off marker")
            assert isinstance(raised.value.__cause__, SearchCellsGateOffError)
            assert _retrievals(harness.recorded_methods) == ("RetrieveContext",)


@pytest.mark.asyncio
async def test_graph_first_composite_byte_cap_cannot_be_restored_by_router_prompt(
    brain_permission_config: BrainConfig, monkeypatch: pytest.MonkeyPatch
) -> None:
    """The fixed 65,536-byte Router request leaves a late UTF-8 marker unavailable to its prompt."""
    config = brain_permission_config.model_copy(
        update={"engrams": brain_permission_config.engrams.model_copy(update={"enabled": True})}
    )
    late_marker = "LATE-CAP-MARKER-\u7d42"
    oversized = ("escaped \\u2603 non-ascii \u043a\u043e\u043d\u0442\u0435\u043a\u0441\u0442 ") * 3_000 + late_marker
    fitting_marker = "LATE-FITTING-CANDIDATE"
    assert len(oversized.encode()) > 65_536
    async with BrainHarness(config=config) as harness:
        token = harness.token(
            permissions=("brain:read", "brain:write", "admin:write", "memory:read", "memory:write", "router:execute")
        )
        with graph_first_env(monkeypatch, harness.address):
            await _seed_engram(
                harness, token, seed_id="oversized", marker="byte cap marker ranked-first", markdown=oversized
            )
            await _seed_engram(
                harness, token, seed_id="fitting", marker="byte cap marker ranked-late", markdown=f"# {fitting_marker}"
            )
            prompt, update = await _run(token, "byte cap marker")
            assert late_marker not in prompt
            assert fitting_marker in prompt
            assert len(prompt.encode()) <= 65_536
            explanation = memory_of(update).get("_graph_first_retrieval_explanation")
            assert is_object_dict(explanation)
            assert explanation.get("outcome") == "degraded"
