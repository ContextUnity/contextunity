"""Graph-first Router cache identity across trace, subject and tenant."""

from __future__ import annotations

from dataclasses import dataclass
from typing import cast

import pytest
from contextunity.brain.core.config import BrainConfig
from contextunity.core import BrainClient, ContextToken, SearchScope
from contextunity.core.types import is_object_dict
from contextunity.router.cortex.compiler.memory_injection.prompt import format_memory_context_for_prompt
from contextunity.router.cortex.types import GraphState
from langchain_core.messages import HumanMessage

from tests.integration_inproc.brain.harness import BrainHarness
from tests.integration_inproc.graph_first_support import (
    RETRIEVAL_METHODS,
    CompiledGraph,
    curate_runbook,
    documentation_command,
    graph_first_env,
    graph_state,
    injecting_format_graph,
    invoke_as,
    memory_of,
)

pytestmark = [pytest.mark.integration, pytest.mark.inproc]

_MARKER = "cache identity marker"
_TRACE_ONE = "00000000-0000-0000-0000-000000000001"
_OWNER_PERMISSIONS = (
    *("brain:read", "brain:write", "admin:write"),
    *("memory:read", "memory:write", "router:execute"),
)


@dataclass(frozen=True)
class _Transplant:
    token: ContextToken
    tenant_id: str
    trace_id: str
    session_id: str
    foreign_marker: str
    cache: dict[str, object]
    keeps_marker: bool = False


async def _seed_user_engram(harness: BrainHarness, token: ContextToken) -> None:
    async with BrainClient(host=harness.address, token=token, tenant_id="tenant-a") as client:
        created = await client.ingest_document(
            command=documentation_command(
                tenant_id="tenant-a",
                user_id="user-a",
                source_path="docs/tenant-a-marker.md",
                records={"tenant-a:marker": (_MARKER, "marker")},
                scope_path=None,
                visibility="user",
            )
        )
        assert created.outcome == "created"
        cells = (
            await client.search_cells(
                tenant_id="tenant-a", query_text=_MARKER, scope=SearchScope(mode="tenant"), limit=1
            )
        ).require_applied()
        assert len(cells) == 1
        _ = await curate_runbook(client, cells[0].id, f"# {_MARKER}")


async def _run(
    graph: CompiledGraph,
    token: ContextToken,
    *,
    tenant_id: str = "tenant-a",
    trace_id: str = _TRACE_ONE,
    session_id: str = "graph-first-composite-boundary",
    cache: dict[str, object] | None = None,
) -> tuple[str, object]:
    """One graph run; return the rendered memory prompt and the raw update."""
    state = graph_state(
        token,
        tenant_id=tenant_id,
        trace_id=trace_id,
        session_id=session_id,
        allowed_tenants=("tenant-a", "tenant-b"),
    )
    state["messages"] = [HumanMessage(content=_MARKER)]
    if cache is not None:
        state = cast(GraphState, {**state, "memory": {"_memory_read_cache": cache}})
    update = await invoke_as(graph, token, state)
    assert is_object_dict(update)
    return format_memory_context_for_prompt(cast(GraphState, {**state, **update})) or "", update


def _retrievals(methods: list[str]) -> tuple[str, ...]:
    return tuple(name for name in (method.rsplit("/", 1)[-1] for method in methods) if name in RETRIEVAL_METHODS)


def _transplants(harness: BrainHarness, token_a: ContextToken, cache: dict[str, object]) -> tuple[_Transplant, ...]:
    reader = ("brain:read", "memory:read", "memory:write", "router:execute")
    token_b = harness.token(permissions=reader, user_id="user-b")
    tenant_b = harness.token(permissions=reader, tenant="tenant-b")
    poisoned: dict[str, object] = {
        key: ({**value, "engram_markdown": ["TRACE-POISON-MARKER"]} if is_object_dict(value) else value)
        for key, value in cache.items()
    }
    trace_two = "00000000-0000-0000-0000-000000000002"
    return (
        _Transplant(
            token_a, "tenant-a", trace_two, "cache-trace-two", "TRACE-POISON-MARKER", poisoned, keeps_marker=True
        ),
        _Transplant(token_b, "tenant-a", _TRACE_ONE, "cache-subject-b", _MARKER, cache),
        _Transplant(tenant_b, "tenant-b", _TRACE_ONE, "cache-tenant-b", _MARKER, cache),
    )


@pytest.mark.asyncio
async def test_graph_first_cache_transplant_misses_changed_trace_subject_and_tenant(
    brain_permission_config: BrainConfig, monkeypatch: pytest.MonkeyPatch
) -> None:
    """A copied Router cache cannot inject context across trace, subject, or tenant identities."""
    config = brain_permission_config.model_copy(
        update={"engrams": brain_permission_config.engrams.model_copy(update={"enabled": True})}
    )
    async with BrainHarness(config=config) as harness:
        with graph_first_env(monkeypatch, harness.address):
            token_a = harness.token(permissions=_OWNER_PERMISSIONS)
            await _seed_user_engram(harness, token_a)
            graph, calls = injecting_format_graph(), harness.recorded_methods
            calls.clear()
            prompt, original = await _run(graph, token_a)
            assert _MARKER in prompt
            cache = memory_of(original).get("_memory_read_cache")
            assert is_object_dict(cache) and cache
            assert _retrievals(calls) == ("RetrieveContext",)
            calls.clear()
            prompt, cached = await _run(graph, token_a, cache=dict(cache))
            assert _MARKER in prompt
            assert memory_of(cached).get("cache_hit") is True
            assert _retrievals(calls) == ()
            for case in _transplants(harness, token_a, dict(cache)):
                calls.clear()
                prompt, update = await _run(
                    graph,
                    case.token,
                    tenant_id=case.tenant_id,
                    trace_id=case.trace_id,
                    session_id=case.session_id,
                    cache=case.cache,
                )
                assert memory_of(update).get("cache_hit") is False
                assert case.foreign_marker not in prompt
                assert not case.keeps_marker or _MARKER in prompt
                assert _retrievals(calls) == ("RetrieveContext",)
