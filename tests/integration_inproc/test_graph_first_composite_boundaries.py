"""Independent in-process boundaries for graph-first composite retrieval."""

from __future__ import annotations

from collections.abc import Awaitable, Callable
from operator import methodcaller
from pathlib import Path
from typing import Literal, Protocol, TypeGuard, cast, runtime_checkable
from uuid import UUID, uuid4

import grpc
import pytest
from contextunity.brain.core.config import BrainConfig
from contextunity.core import ContextToken, SearchScope, TokenBuilder
from contextunity.core.tokens import ProjectBound
from contextunity.core.types import is_object_dict
from contextunity.router.cortex.compiler.types import CompilerEdgeSpec, CompilerNodeSpec, ProjectManifest
from contextunity.router.cortex.types import GraphState

pytestmark = [pytest.mark.integration, pytest.mark.inproc]

_LEGACY_RETRIEVAL = ("SearchCells", "QueryEngrams", "TraverseCellGraph", "ResolveEngramsByEvidenceRefs")


@runtime_checkable
class _CompiledGraph(Protocol):
    async def ainvoke(self, state: GraphState) -> object: ...


def _is_compiled_graph(value: object) -> TypeGuard[_CompiledGraph]:
    return isinstance(value, _CompiledGraph)


def _state(
    token: ContextToken,
    *,
    tenant_id: str = "tenant-a",
    trace_id: str | None = None,
    session_id: str = "graph-first-composite-boundary",
) -> GraphState:
    return {
        "messages": [],
        "metadata": {
            "project_id": "test-project",
            "project_config": {"allowed_tenants": ["tenant-a", "tenant-b"], "graph": {}},
        },
        "tenant_id": tenant_id,
        "session_id": session_id,
        "platform": "inproc",
        "access_token": token,
        "iteration": 0,
        "max_iterations": 1,
        "allowed_tools": [],
        "denied_tools": [],
        "trace_id": trace_id,
        "_start_ts": 0.0,
        "final_output": {},
        "structured_output": "",
        "intermediate_results": {},
        "_last_node": "",
        "_raw_output": "",
        "dynamic": {},
        "__token__": token,
    }


def _compiled_graph() -> _CompiledGraph:
    from contextunity.router.cortex.compiler.builder import build_local_graph

    nodes: list[CompilerNodeSpec] = [
        {
            "name": "format",
            "type": "tool",
            "tool_binding": "router_format_output",
            "pii_masking": False,
            "config": {"tool_config": {"default_format": "json"}},
        }
    ]
    edges: list[CompilerEdgeSpec] = [
        {"from_node": "__start__", "to_node": "format"},
        {"from_node": "format", "to_node": "__end__"},
    ]
    manifest: ProjectManifest = {"config": {"memory": {"inject": True}}, "services": {"brain": {"enabled": True}}}
    graph: object = methodcaller("compile")(build_local_graph(nodes, edges, manifest))
    assert _is_compiled_graph(graph)
    return graph


async def _seed_engram(
    host: str,
    token: ContextToken,
    *,
    tenant_id: str,
    marker: str,
    markdown: str,
    seed_id: str = "marker",
    visibility: Literal["tenant", "user"] = "tenant",
) -> None:
    from contextunity.core.cell_source import (
        CellSourceCommand,
        CellSourceRecord,
        CellSourceRef,
        CellSourceSubject,
        NormalizationProfile,
    )
    from contextunity.core.engrams import EngramCommand, EngramEvidenceUuidRef, EngramKind
    from contextunity.core.sdk import BrainClient

    source_path = f"docs/{tenant_id}-{seed_id}.md"
    async with BrainClient(host=host, token=token, tenant_id=tenant_id) as client:
        created = await client.ingest_document(
            command=CellSourceCommand(
                operation_id=uuid4(),
                subject=CellSourceSubject(tenant_id=tenant_id, user_id="user-a"),
                expected_revision_id=None,
                reactivate_deleted=False,
                source=CellSourceRef(
                    kind="documentation",
                    source_uri=f"file://{source_path}",
                    source_key=source_path,
                ),
                scope_path=None,
                visibility=visibility,
                normalization_profile=NormalizationProfile(profile_id="documentation-symbols", profile_version="1.0.0"),
                records=(
                    CellSourceRecord(
                        record_key=f"{tenant_id}:{seed_id}",
                        search_text=marker,
                        title=source_path,
                        payload={
                            "source_path": source_path,
                            "symbol": seed_id,
                            "doc_type": "markdown",
                        },
                    ),
                ),
            )
        )
        assert created.outcome == "created"
        cells = (
            await client.search_cells(tenant_id=tenant_id, query_text=marker, scope=SearchScope(mode="tenant"), limit=1)
        ).require_applied()
        assert len(cells) == 1
        curated = await client.curate_engram(
            EngramCommand(
                operation_id=uuid4(),
                markdown=markdown,
                kind=EngramKind.RUNBOOK,
                linked_cell_ids=(UUID(cells[0].id),),
                evidence_refs=(EngramEvidenceUuidRef(kind="brain_cell", id=UUID(cells[0].id)),),
                submitted_confidence=0.8,
            )
        )
        assert curated.eligibility.eligible is True


async def _run(
    graph: _CompiledGraph,
    token: ContextToken,
    *,
    tenant_id: str,
    query: str,
    trace_id: str | None = None,
    session_id: str = "graph-first-composite-boundary",
    cache: object | None = None,
) -> tuple[GraphState, object]:
    from contextunity.router.core.context import reset_current_access_token, set_current_access_token
    from langchain_core.messages import HumanMessage

    state = _state(token, tenant_id=tenant_id, trace_id=trace_id, session_id=session_id)
    state["messages"] = [HumanMessage(content=query)]
    if is_object_dict(cache):
        state = cast(GraphState, {**state, "memory": {"_memory_read_cache": cache}})
    ref = set_current_access_token(token)
    try:
        return state, await graph.ainvoke(state)
    finally:
        reset_current_access_token(ref)


def _prompt(state: GraphState, update: object) -> str:
    from contextunity.router.cortex.compiler.memory_injection.prompt import format_memory_context_for_prompt

    assert is_object_dict(update)
    return format_memory_context_for_prompt(cast(GraphState, {**state, **update})) or ""


def _assert_composite_only(calls: list[str]) -> None:
    family = tuple(
        method.rsplit("/", 1)[-1]
        for method in calls
        if method.rsplit("/", 1)[-1] in {"RetrieveContext", *_LEGACY_RETRIEVAL}
    )
    assert family == ("RetrieveContext",)


@pytest.mark.asyncio
async def test_graph_first_cache_transplant_misses_changed_trace_subject_and_tenant(
    tmp_path: Path, brain_permission_config: BrainConfig, token_builder: TokenBuilder, monkeypatch: pytest.MonkeyPatch
) -> None:
    """A copied Router cache cannot inject context across trace, subject, or tenant identities."""
    from contextunity.brain.core.config import reset_core_config as reset_brain_core_config
    from contextunity.brain.core.config import set_core_config as set_brain_core_config
    from contextunity.brain.service.brain_service import BrainService
    from contextunity.brain.service.interceptors import BrainPermissionInterceptor
    from contextunity.brain.storage.sqlite import SqliteBrainStore
    from contextunity.core import brain_pb2_grpc
    from contextunity.router.core.config import get_core_config, reset_core_config

    calls: list[str] = []

    class Observer(grpc.aio.ServerInterceptor):
        async def intercept_service[_Request, _Response](
            self,
            continuation: Callable[
                [grpc.HandlerCallDetails], Awaitable[grpc.RpcMethodHandler[_Request, _Response] | None]
            ],
            handler_call_details: grpc.HandlerCallDetails,
        ) -> grpc.RpcMethodHandler[_Request, _Response] | None:
            calls.append(handler_call_details.method)
            return await continuation(handler_call_details)

    config = brain_permission_config
    config.embeddings.provider, config.embeddings.dimension = "deterministic", 8
    config.engrams = config.engrams.model_copy(update={"enabled": True})
    config.cell_edges = config.cell_edges.model_copy(update={"enabled": True})
    set_brain_core_config(config)
    storage = SqliteBrainStore(db_path=str(tmp_path / "cache.sqlite3"), vector_dim=8)
    server = grpc.aio.server(interceptors=[Observer(), BrainPermissionInterceptor(shield_url="", config=config)])
    brain_pb2_grpc.add_BrainServiceServicer_to_server(BrainService(storage=storage), server)
    port = server.add_insecure_port("127.0.0.1:0")
    token_a = token_builder.mint_root(
        user_ctx={},
        permissions=("brain:read", "brain:write", "admin:write", "memory:read", "memory:write", "router:execute"),
        project_binding=ProjectBound("test-project"),
        allowed_tenants=("tenant-a",),
        user_id="user-a",
        ttl_s=3600.0,
    )
    token_b = token_builder.mint_root(
        user_ctx={},
        permissions=("brain:read", "memory:read", "memory:write", "router:execute"),
        project_binding=ProjectBound("test-project"),
        allowed_tenants=("tenant-a",),
        user_id="user-b",
        ttl_s=3600.0,
    )
    tenant_b_token = token_builder.mint_root(
        user_ctx={},
        permissions=("brain:read", "memory:read", "memory:write", "router:execute"),
        project_binding=ProjectBound("test-project"),
        allowed_tenants=("tenant-b",),
        user_id="user-a",
        ttl_s=3600.0,
    )
    try:
        await server.start()
        host = f"127.0.0.1:{port}"
        monkeypatch.setenv("ROUTER_MEMORY_GRAPH_FIRST_RETRIEVAL_ENABLED", "true")
        reset_core_config()
        monkeypatch.setattr(get_core_config(), "brain_url", host)
        await _seed_engram(
            host,
            token_a,
            tenant_id="tenant-a",
            marker="cache identity marker",
            markdown="# cache identity marker",
            visibility="user",
        )
        graph = _compiled_graph()
        calls.clear()
        original_state, original = await _run(
            graph,
            token_a,
            tenant_id="tenant-a",
            query="cache identity marker",
            trace_id="00000000-0000-0000-0000-000000000001",
        )
        assert "cache identity marker" in _prompt(original_state, original)
        assert is_object_dict(original)
        memory = original.get("memory")
        assert is_object_dict(memory)
        cache = memory.get("_memory_read_cache")
        assert is_object_dict(cache) and cache
        _assert_composite_only(calls)
        calls.clear()
        cached_state, cached_update = await _run(
            graph,
            token_a,
            tenant_id="tenant-a",
            query="cache identity marker",
            trace_id="00000000-0000-0000-0000-000000000001",
            cache=cache,
        )
        assert "cache identity marker" in _prompt(cached_state, cached_update)
        assert is_object_dict(cached_update)
        cached_memory = cached_update.get("memory")
        assert is_object_dict(cached_memory)
        assert cached_memory.get("cache_hit") is True
        assert not any(
            method.endswith(f"/{name}") for method in calls for name in ("RetrieveContext", *_LEGACY_RETRIEVAL)
        )
        poisoned_cache = {
            key: ({**value, "engram_markdown": ["TRACE-POISON-MARKER"]} if is_object_dict(value) else value)
            for key, value in cache.items()
        }
        for token, tenant, trace, session, foreign_marker, copied_cache in (
            (
                token_a,
                "tenant-a",
                "00000000-0000-0000-0000-000000000002",
                "cache-trace-two",
                "TRACE-POISON-MARKER",
                poisoned_cache,
            ),
            (
                token_b,
                "tenant-a",
                "00000000-0000-0000-0000-000000000001",
                "cache-subject-b",
                "cache identity marker",
                cache,
            ),
            (
                tenant_b_token,
                "tenant-b",
                "00000000-0000-0000-0000-000000000001",
                "cache-tenant-b",
                "cache identity marker",
                cache,
            ),
        ):
            calls.clear()
            state, update = await _run(
                graph,
                token,
                tenant_id=tenant,
                query="cache identity marker",
                trace_id=trace,
                session_id=session,
                cache=copied_cache,
            )
            assert is_object_dict(update)
            updated_memory = update.get("memory")
            assert is_object_dict(updated_memory)
            assert updated_memory.get("cache_hit") is False
            prompt = _prompt(state, update)
            assert foreign_marker not in prompt
            if trace.endswith("2"):
                assert "cache identity marker" in prompt
            _assert_composite_only(calls)
    finally:
        await server.stop(5.0)
        reset_core_config()
        reset_brain_core_config()


@pytest.mark.asyncio
async def test_graph_first_gateoff_uses_real_brain_gate_without_legacy_retrieval(
    tmp_path: Path, brain_permission_config: BrainConfig, token_builder: TokenBuilder, monkeypatch: pytest.MonkeyPatch
) -> None:
    """The Brain-owned gate terminates the graph-first cascade with its typed error."""
    from contextunity.brain.core.config import reset_core_config as reset_brain_core_config
    from contextunity.brain.core.config import set_core_config as set_brain_core_config
    from contextunity.brain.service.brain_service import BrainService
    from contextunity.brain.service.interceptors import BrainPermissionInterceptor
    from contextunity.brain.storage.sqlite import SqliteBrainStore
    from contextunity.core import brain_pb2_grpc
    from contextunity.core.exceptions import PlatformServiceError
    from contextunity.core.search_cells import SearchCellsGateOffError
    from contextunity.router.core.config import get_core_config, reset_core_config

    calls: list[str] = []

    class Observer(grpc.aio.ServerInterceptor):
        async def intercept_service[_Request, _Response](
            self,
            continuation: Callable[
                [grpc.HandlerCallDetails], Awaitable[grpc.RpcMethodHandler[_Request, _Response] | None]
            ],
            handler_call_details: grpc.HandlerCallDetails,
        ) -> grpc.RpcMethodHandler[_Request, _Response] | None:
            calls.append(handler_call_details.method)
            return await continuation(handler_call_details)

    config = brain_permission_config
    config.search_cells = config.search_cells.model_copy(update={"enabled": False})
    set_brain_core_config(config)
    storage = SqliteBrainStore(db_path=str(tmp_path / "gateoff.sqlite3"), vector_dim=8)
    server = grpc.aio.server(interceptors=[Observer(), BrainPermissionInterceptor(shield_url="", config=config)])
    brain_pb2_grpc.add_BrainServiceServicer_to_server(BrainService(storage=storage), server)
    port = server.add_insecure_port("127.0.0.1:0")
    token = token_builder.mint_root(
        user_ctx={},
        permissions=("brain:read", "memory:read", "memory:write", "router:execute"),
        project_binding=ProjectBound("test-project"),
        allowed_tenants=("tenant-a",),
        user_id="user-a",
        ttl_s=3600,
    )
    try:
        await server.start()
        monkeypatch.setenv("ROUTER_MEMORY_GRAPH_FIRST_RETRIEVAL_ENABLED", "true")
        reset_core_config()
        monkeypatch.setattr(get_core_config(), "brain_url", f"127.0.0.1:{port}")
        with pytest.raises(PlatformServiceError) as raised:
            await _run(_compiled_graph(), token, tenant_id="tenant-a", query="gate-off marker")
        assert isinstance(raised.value.__cause__, SearchCellsGateOffError)
        _assert_composite_only(calls)
    finally:
        await server.stop(5.0)
        reset_core_config()
        reset_brain_core_config()


@pytest.mark.asyncio
async def test_graph_first_composite_byte_cap_cannot_be_restored_by_router_prompt(
    tmp_path: Path, brain_permission_config: BrainConfig, token_builder: TokenBuilder, monkeypatch: pytest.MonkeyPatch
) -> None:
    """The fixed 65,536-byte Router request leaves a late UTF-8 marker unavailable to its prompt."""
    from contextunity.brain.core.config import reset_core_config as reset_brain_core_config
    from contextunity.brain.core.config import set_core_config as set_brain_core_config
    from contextunity.brain.service.brain_service import BrainService
    from contextunity.brain.service.interceptors import BrainPermissionInterceptor
    from contextunity.brain.storage.sqlite import SqliteBrainStore
    from contextunity.core import brain_pb2_grpc
    from contextunity.router.core.config import get_core_config, reset_core_config

    config = brain_permission_config
    config.embeddings.provider, config.embeddings.dimension = "deterministic", 8
    config.engrams = config.engrams.model_copy(update={"enabled": True})
    config.cell_edges = config.cell_edges.model_copy(update={"enabled": True})
    set_brain_core_config(config)
    storage = SqliteBrainStore(db_path=str(tmp_path / "byte-cap.sqlite3"), vector_dim=8)
    server = grpc.aio.server(interceptors=[BrainPermissionInterceptor(shield_url="", config=config)])
    brain_pb2_grpc.add_BrainServiceServicer_to_server(BrainService(storage=storage), server)
    port = server.add_insecure_port("127.0.0.1:0")
    token = token_builder.mint_root(
        user_ctx={},
        permissions=("brain:read", "brain:write", "admin:write", "memory:read", "memory:write", "router:execute"),
        project_binding=ProjectBound("test-project"),
        allowed_tenants=("tenant-a",),
        user_id="user-a",
        ttl_s=3600,
    )
    late_marker = "LATE-CAP-MARKER-\u7d42"
    oversized = ("escaped \\u2603 non-ascii \u043a\u043e\u043d\u0442\u0435\u043a\u0441\u0442 ") * 3_000 + late_marker
    fitting_marker = "LATE-FITTING-CANDIDATE"
    assert len(oversized.encode()) > 65_536
    try:
        await server.start()
        host = f"127.0.0.1:{port}"
        monkeypatch.setenv("ROUTER_MEMORY_GRAPH_FIRST_RETRIEVAL_ENABLED", "true")
        reset_core_config()
        monkeypatch.setattr(get_core_config(), "brain_url", host)
        await _seed_engram(
            host,
            token,
            tenant_id="tenant-a",
            marker="byte cap marker ranked-first",
            markdown=oversized,
            seed_id="oversized",
        )
        await _seed_engram(
            host,
            token,
            tenant_id="tenant-a",
            marker="byte cap marker ranked-late",
            markdown=f"# {fitting_marker}",
            seed_id="fitting",
        )
        state, update = await _run(_compiled_graph(), token, tenant_id="tenant-a", query="byte cap marker")
        prompt = _prompt(state, update)
        assert late_marker not in prompt
        assert fitting_marker in prompt
        assert len(prompt.encode()) <= 65_536
        assert is_object_dict(update)
        memory = update.get("memory")
        assert is_object_dict(memory)
        explanation = memory.get("_graph_first_retrieval_explanation")
        assert is_object_dict(explanation)
        assert explanation.get("outcome") == "degraded"
    finally:
        await server.stop(5.0)
        reset_core_config()
        reset_brain_core_config()
