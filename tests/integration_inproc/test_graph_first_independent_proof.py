"""Independent in-process proof for CU-383 graph-first resolver boundaries."""

from __future__ import annotations

from dataclasses import dataclass, field
from math import ceil
from pathlib import Path
from time import perf_counter
from typing import cast
from uuid import uuid4

import grpc
import pytest
from contextunity.brain.core.config import EmbeddingProviderConfig, PostgresConfig
from contextunity.brain.core.config.main import BrainConfig, CellEdgesConfig, EngramsConfig
from contextunity.brain.service.brain_service import BrainService
from contextunity.brain.storage.sqlite import SqliteBrainStore
from contextunity.core import ContextToken, ContextUnit, SearchScope, contextunit_pb2
from contextunity.core.config import SharedSecurityConfig
from contextunity.core.config import get_core_config as get_shared_core_config
from contextunity.core.config.models import RedisConfig
from contextunity.core.types import is_object_dict
from contextunity.router.core.config import reset_core_config, set_core_config
from contextunity.router.cortex.compiler.memory_injection.prompt import format_memory_context_for_prompt
from contextunity.router.cortex.types import GraphState
from langchain_core.messages import HumanMessage

from tests.integration_inproc.brain.harness import BrainHarness
from tests.integration_inproc.graph_first_resolver_support import (
    ANCHOR,
    malformed_ref_status,
    resolved_match_count,
    seed_tenant,
)
from tests.integration_inproc.graph_first_support import (
    CompiledGraph,
    graph_first_config,
    graph_state,
    injecting_format_graph,
    invoke_as,
    memory_of,
    memory_read_graph,
)

pytestmark = [pytest.mark.integration, pytest.mark.inproc]

_A_FIRST, _A_SECOND, _B_FOREIGN = "# W4A tenant-A first", "# W4A tenant-A second", "# W4A tenant-B foreign"


class _RetrieveContextRecordingBrainService(BrainService):
    """Preserve composite request payloads; ``BrainService`` produces every response."""

    def __init__(self, storage: SqliteBrainStore, payloads: list[dict[str, object]]) -> None:
        super().__init__(storage=storage)
        self._payloads = payloads

    async def RetrieveContext(
        self, request: contextunit_pb2.ContextUnit, context: grpc.ServicerContext
    ) -> contextunit_pb2.ContextUnit:
        payload = ContextUnit.from_protobuf(request).payload
        assert is_object_dict(payload)
        self._payloads.append(dict(payload))
        return await super().RetrieveContext(request, context)


@dataclass
class _Proof:
    """One seeded Brain composition and the requests it observed."""

    harness: BrainHarness
    payloads: list[dict[str, object]]
    cells_a: tuple[str, ...] = field(default=())
    cells_b: tuple[str, ...] = field(default=())

    def router_token(self, tenant_id: str, user_id: str) -> ContextToken:
        permissions = ("brain:read", "memory:read", "memory:write", "router:execute")
        return self.harness.token(tenant=tenant_id, user_id=user_id, permissions=permissions)

    def calls(self, name: str) -> int:
        return sum(method.endswith(f"/{name}") for method in self.harness.recorded_methods)

    def forget_calls(self) -> None:
        self.harness.recorded_methods.clear()
        self.payloads.clear()


def _brain_harness(storage: SqliteBrainStore, payloads: list[dict[str, object]]) -> BrainHarness:
    embeddings = EmbeddingProviderConfig(provider="deterministic", dimension=8, space_id="w4a-resolver-v1")
    cell_edges, engrams = CellEdgesConfig(enabled=True), EngramsConfig(enabled=True)
    config = BrainConfig(
        debug=True,
        local_mode=True,
        redis=RedisConfig(enabled=False),
        shield_url="",
        security=SharedSecurityConfig(platform_secret="test-secret-1234"),
        postgres=PostgresConfig(vector_dim=8),
        embeddings=embeddings,
    )
    return BrainHarness(
        config=config,
        embeddings=embeddings,
        cell_edges=cell_edges,
        engrams=engrams,
        storage=storage,
        service_factory=lambda store: _RetrieveContextRecordingBrainService(store, payloads),
    )


async def _run(
    compiled: CompiledGraph,
    token: ContextToken,
    *,
    tenant_id: str,
    cache: dict[str, object] | None = None,
) -> tuple[GraphState, float]:
    trace_id = str(uuid4())
    state = graph_state(token, tenant_id=tenant_id, trace_id=trace_id, session_id=f"w4a-{tenant_id}-{trace_id}")
    state["messages"] = [HumanMessage(content=ANCHOR)]
    if cache is not None:
        cast(dict[str, object], state)["_memory_read_cache"] = cache
    started = perf_counter()
    update = await invoke_as(compiled, token, state)
    elapsed = perf_counter() - started
    assert is_object_dict(update)
    return cast(GraphState, {**state, **update}), elapsed


def _prompt(state: GraphState) -> str:
    return format_memory_context_for_prompt(state) or ""


async def _assert_resolver_denials(proof: _Proof) -> None:
    """Malformed, outside-exact-scope and foreign-tenant refs resolve nothing."""
    reader = proof.harness.token(permissions=("brain:read",))
    assert await malformed_ref_status(proof.harness, reader) == grpc.StatusCode.INVALID_ARGUMENT
    # An authorized ref remains non-resolvable when the requested exact scope
    # does not include its source scope.
    excluded = SearchScope(mode="exact", path="docs.excluded")
    assert await resolved_match_count(proof.harness, reader, cell_id=proof.cells_a[0], scope=excluded) == 0
    tenant = SearchScope(mode="tenant")
    assert await resolved_match_count(proof.harness, reader, cell_id=proof.cells_b[0], scope=tenant) == 0


async def _assert_batched_read(proof: _Proof, graph: CompiledGraph, token: ContextToken) -> dict[str, object]:
    """One authorized composite read returns both tenant-A runbooks; return its run cache."""
    proof.forget_calls()
    normal, _ = await _run(graph, token, tenant_id="tenant-a")
    memory = memory_of(normal)
    assert set(cast(list[str], memory.get("engram_markdown"))) == {_A_FIRST, _A_SECOND}
    prompt = _prompt(normal)
    assert _A_FIRST in prompt
    assert _A_SECOND in prompt
    assert _B_FOREIGN not in prompt
    assert proof.calls("RetrieveContext") == 1
    assert proof.calls("QueryCells") == 0
    assert len(proof.payloads) == 1
    assert proof.payloads[0].get("query_text") == ANCHOR
    assert "conversation_history" not in proof.payloads[0]
    cache = memory.get("_memory_read_cache")
    assert is_object_dict(cache) and cache
    return dict(cache)


async def _assert_transplant_misses(proof: _Proof, graph: CompiledGraph, cache: dict[str, object]) -> None:
    """A cache moved across trace, authority and tenant must not suppress Brain resolution.

    This intentionally makes no claim about same-tenant cross-subject visibility policy.
    """
    proof.forget_calls()
    token = proof.router_token("tenant-b", "user-b")
    transplanted, _ = await _run(graph, token, tenant_id="tenant-b", cache=cache)
    prompt = _prompt(transplanted)
    assert memory_of(transplanted).get("cache_hit") is False
    assert _B_FOREIGN in prompt
    assert _A_FIRST not in prompt
    assert proof.calls("RetrieveContext") == 1


async def _assert_latency_bound(token: ContextToken) -> None:
    """Twenty uncached reads after an excluded warmup; each run constraint precludes cache reuse."""
    graph = memory_read_graph()
    _ = await _run(graph, token, tenant_id="tenant-a")
    durations: list[float] = []
    for _ in range(20):
        sample, duration = await _run(graph, token, tenant_id="tenant-a")
        durations.append(duration)
        prompt = _prompt(sample)
        assert _A_FIRST in prompt
        assert _A_SECOND in prompt
    p95_seconds = sorted(durations)[ceil(0.95 * len(durations)) - 1]
    # This localhost graph and SQLite smoke bound catches stalled resolution;
    # call count above proves batching independently of host scheduling.
    assert p95_seconds <= 0.500, sorted(durations)


@pytest.mark.asyncio
async def test_compiled_graph_first_resolver_is_batched_authorized_and_run_isolated(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """C3/W4.A: public resolution is bounded, authorized, and run-isolated.

    The malformed-ref and exact-scope calls are controlled sensitivity inputs.
    """
    storage = SqliteBrainStore(db_path=str(tmp_path / "w4a-resolver.sqlite3"), vector_dim=8)
    payloads: list[dict[str, object]] = []
    async with _brain_harness(storage, payloads) as harness:
        proof = _Proof(harness, payloads)
        proof.cells_a = await seed_tenant(harness, tenant_id="tenant-a", user_id="user-a", values=(_A_FIRST, _A_SECOND))
        proof.cells_b = await seed_tenant(harness, tenant_id="tenant-b", user_id="user-b", values=(_B_FOREIGN,))
        await _assert_resolver_denials(proof)
        set_core_config(graph_first_config(harness.address))
        monkeypatch.setattr(get_shared_core_config(), "brain_url", harness.address)
        try:
            graph, token = injecting_format_graph(), proof.router_token("tenant-a", "user-a")
            cache = await _assert_batched_read(proof, graph, token)
            await _assert_transplant_misses(proof, graph, cache)
            await _assert_latency_bound(token)
        finally:
            reset_core_config()
