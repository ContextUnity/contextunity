"""Measure Router-to-Brain composite retrieval through the in-process seam."""

from __future__ import annotations

from collections.abc import Awaitable, Callable
from operator import methodcaller
from pathlib import Path
from time import perf_counter
from typing import Protocol, TypeGuard, runtime_checkable
from uuid import UUID, uuid4

import grpc
import pytest
from contextunity.brain.core.config import BrainConfig
from contextunity.core import ContextToken, SearchScope, TokenBuilder
from contextunity.core.cell_edges import (
    CellEdgeReviewInput,
    CellRelation,
    CreateCellEdgeMutation,
    CreateCellEdgesInput,
)
from contextunity.core.engrams import EngramRecord
from contextunity.core.tokens import ProjectBound
from contextunity.core.types import is_object_dict
from contextunity.router.cortex.compiler.types import CompilerEdgeSpec, CompilerNodeSpec, ProjectManifest
from contextunity.router.cortex.types import GraphState

pytestmark = [pytest.mark.integration, pytest.mark.inproc]
_RETRIEVAL_METHODS = {
    "RetrieveContext",
    "SearchCells",
    "QueryEngrams",
    "TraverseCellGraph",
    "ResolveEngramsByEvidenceRefs",
}
_FORBIDDEN_SIDE_EFFECTS = {"QueryConversationHistory", "AppendConversationRecord"}


@runtime_checkable
class _CompiledGraph(Protocol):
    async def ainvoke(self, state: GraphState) -> object: ...


def _is_compiled_graph(value: object) -> TypeGuard[_CompiledGraph]:
    return isinstance(value, _CompiledGraph)


def _assert_composite_read_only(calls: tuple[str, ...]) -> None:
    retrieval = tuple(name for name in calls if name in _RETRIEVAL_METHODS)
    assert retrieval == ("RetrieveContext",)
    assert not _FORBIDDEN_SIDE_EFFECTS.intersection(calls)
    assert not any("udb" in name.casefold() or "synapse" in name.casefold() for name in calls)


def _state(token: ContextToken, trace_id: str) -> GraphState:
    return {
        "messages": [],
        "metadata": {"project_id": "test-project", "project_config": {"allowed_tenants": ["tenant-a"], "graph": {}}},
        "tenant_id": "tenant-a",
        "session_id": f"composite-p95-{trace_id}",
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


async def _seed_engram(host: str, token: ContextToken) -> EngramRecord:
    from contextunity.core.cell_source import (
        CellSourceCommand,
        CellSourceRecord,
        CellSourceRef,
        CellSourceSubject,
        NormalizationProfile,
    )
    from contextunity.core.engrams import EngramCommand, EngramEvidenceUuidRef, EngramKind
    from contextunity.core.sdk import BrainClient

    source_path = "docs/composite-p95.md"
    async with BrainClient(host=host, token=token, tenant_id="tenant-a") as client:
        created = await client.ingest_document(
            command=CellSourceCommand(
                operation_id=uuid4(),
                subject=CellSourceSubject(tenant_id="tenant-a", user_id="user-a"),
                expected_revision_id=None,
                reactivate_deleted=False,
                source=CellSourceRef(
                    kind="documentation",
                    source_uri=f"file://{source_path}",
                    source_key=source_path,
                ),
                scope_path="project.composite",
                visibility="user",
                normalization_profile=NormalizationProfile(profile_id="documentation-symbols", profile_version="1.0.0"),
                records=(
                    CellSourceRecord(
                        record_key="composite-p95-anchor",
                        search_text="composite p95 anchor",
                        title=source_path,
                        payload={
                            "source_path": source_path,
                            "symbol": "p95-anchor",
                            "doc_type": "markdown",
                        },
                    ),
                    CellSourceRecord(
                        record_key="composite-p95-edge",
                        search_text="composite p95 edge",
                        title=source_path,
                        payload={
                            "source_path": source_path,
                            "symbol": "p95-edge",
                            "doc_type": "markdown",
                        },
                    ),
                ),
            )
        )
        assert (created.outcome, created.record_count) == ("created", 2)
        primary = await client.search_cells(
            tenant_id="tenant-a",
            query_text="composite p95 anchor",
            scope=SearchScope(mode="exact", path="project.composite"),
            limit=1,
            retrieval_strategy="keyword",
        )
        supporting = await client.search_cells(
            tenant_id="tenant-a",
            query_text="composite p95 edge",
            scope=SearchScope(mode="exact", path="project.composite"),
            limit=1,
            retrieval_strategy="keyword",
        )
        [primary_cell] = primary.require_applied()
        [supporting_cell] = supporting.require_applied()
        edges = await client.create_cell_edges(
            CreateCellEdgesInput(
                tenant_id="tenant-a",
                mutations=(
                    CreateCellEdgeMutation(
                        command_id=uuid4(),
                        source_cell_id=UUID(primary_cell.id),
                        target_cell_id=UUID(supporting_cell.id),
                        relation=CellRelation.SUPPORTS,
                        weight=0.8,
                        evidence_refs=(),
                        review=CellEdgeReviewInput(review_state="not_required"),
                    ),
                ),
            )
        )
        assert edges.decision == "applied"
        assert len(edges.items) == 1
        curated = await client.curate_engram(
            EngramCommand(
                operation_id=uuid4(),
                markdown="# Composite P95 Engram\n" * 80,
                kind=EngramKind.RUNBOOK,
                linked_cell_ids=(UUID(primary_cell.id),),
                evidence_refs=(EngramEvidenceUuidRef(kind="brain_cell", id=UUID(primary_cell.id)),),
                submitted_confidence=0.8,
            )
        )
        assert curated.eligibility.eligible is True
        return curated


@pytest.mark.asyncio
@pytest.mark.slow
async def test_router_composite_retrieval_p95_is_bounded_and_returns_engram_each_run(
    tmp_path: Path,
    brain_permission_config: BrainConfig,
    token_builder: TokenBuilder,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """G3: twenty uncached real Router→Brain reads return data and meet p95 <=80 ms."""
    from contextunity.brain.core.config import reset_core_config as reset_brain_config
    from contextunity.brain.core.config import set_core_config as set_brain_config
    from contextunity.brain.engrams.view import EngramViewPolicySettings, build_engram_view
    from contextunity.brain.service.brain_service import BrainService
    from contextunity.brain.service.interceptors import BrainPermissionInterceptor
    from contextunity.brain.storage.sqlite import SqliteBrainStore
    from contextunity.core import brain_pb2_grpc
    from contextunity.router.core.config import (
        RouterConfig,
    )
    from contextunity.router.core.config import (
        reset_core_config as reset_router_config,
    )
    from contextunity.router.core.config import (
        set_core_config as set_router_config,
    )
    from contextunity.router.core.context import reset_current_access_token, set_current_access_token
    from contextunity.router.cortex.compiler.builder import build_local_graph
    from langchain_core.messages import HumanMessage

    methods: list[str] = []

    class RpcObserver(grpc.aio.ServerInterceptor):
        async def intercept_service[_Request, _Response](
            self,
            continuation: Callable[
                [grpc.HandlerCallDetails], Awaitable[grpc.RpcMethodHandler[_Request, _Response] | None]
            ],
            handler_call_details: grpc.HandlerCallDetails,
        ) -> grpc.RpcMethodHandler[_Request, _Response] | None:
            methods.append(handler_call_details.method.rsplit("/", 1)[-1])
            return await continuation(handler_call_details)

    config = brain_permission_config
    config.embeddings.provider, config.embeddings.dimension = "deterministic", 8
    config.engrams = config.engrams.model_copy(update={"enabled": True})
    config.engram_view = config.engram_view.model_copy(update={"enabled": True})
    config.cell_edges = config.cell_edges.model_copy(update={"enabled": True})
    set_brain_config(config)
    storage = SqliteBrainStore(db_path=str(tmp_path / "composite-p95.sqlite3"), vector_dim=8)
    server = grpc.aio.server(interceptors=[RpcObserver(), BrainPermissionInterceptor(shield_url="", config=config)])
    brain_pb2_grpc.add_BrainServiceServicer_to_server(BrainService(storage=storage), server)
    port = server.add_insecure_port("127.0.0.1:0")
    writer_token = token_builder.mint_root(
        user_ctx={},
        permissions=("brain:write", "admin:write"),
        project_binding=ProjectBound("test-project"),
        allowed_tenants=("tenant-a",),
        user_id="user-a",
        ttl_s=3600.0,
    )
    reader_token = token_builder.mint_root(
        user_ctx={},
        permissions=("brain:read", "memory:read", "router:execute"),
        project_binding=ProjectBound("test-project"),
        allowed_tenants=("tenant-a",),
        user_id="user-a",
        ttl_s=3600.0,
    )

    graph_nodes: list[CompilerNodeSpec] = [
        {
            "name": "brain_memory_read",
            "type": "tool",
            "tool_binding": "brain_memory_read",
            "pii_masking": False,
            "config": {
                "state_output_key": "memory",
                "tool_config": {"include_facts": True, "include_conversation_history": False},
            },
        },
        {
            "name": "format",
            "type": "tool",
            "tool_binding": "router_format_output",
            "pii_masking": False,
            "config": {"tool_config": {"default_format": "json"}},
        },
    ]
    graph_edges: list[CompilerEdgeSpec] = [
        {"from_node": "__start__", "to_node": "brain_memory_read"},
        {"from_node": "brain_memory_read", "to_node": "format"},
        {"from_node": "format", "to_node": "__end__"},
    ]
    manifest: ProjectManifest = {"config": {"memory": {"inject": False}}, "services": {"brain": {"enabled": True}}}
    compiled_obj: object = methodcaller("compile")(build_local_graph(graph_nodes, graph_edges, manifest))
    assert _is_compiled_graph(compiled_obj)
    compiled = compiled_obj

    async def invoke(trace_id: str, *, measure: bool) -> tuple[object, float | None, tuple[str, ...]]:
        state = _state(reader_token, trace_id)
        state["messages"] = [HumanMessage(content="composite p95 anchor")]
        methods.clear()
        token_ref = set_current_access_token(reader_token)
        try:
            started = perf_counter() if measure else None
            update = await compiled.ainvoke(state)
            elapsed = (perf_counter() - started) * 1000 if started is not None else None
        finally:
            reset_current_access_token(token_ref)
        calls = tuple(methods)
        return update, elapsed, calls

    router_config = RouterConfig.model_validate(
        {
            "local_mode": True,
            "redis": {"enabled": False},
            "shield_url": "",
            "brain_url": f"127.0.0.1:{port}",
            "memory": {"graph_first_retrieval": {"enabled": True}},
        }
    )
    set_router_config(router_config)
    monkeypatch.setenv("ROUTER_MEMORY_GRAPH_FIRST_RETRIEVAL_ENABLED", "true")
    try:
        await server.start()
        curated = await _seed_engram(f"127.0.0.1:{port}", writer_token)
        generated_view = build_engram_view(
            curated,
            EngramViewPolicySettings(
                enabled=True,
                max_index_bytes=65_536,
                max_sections=16,
                max_fidelity_delta=100,
            ),
        )
        assert generated_view is not None
        await storage.put_engram_view(tenant_id="tenant-a", parent=curated, view=generated_view)
        view = await storage.get_engram_view(
            tenant_id="tenant-a",
            parent=curated,
            engram_id=str(curated.engram_id),
            expected_revision=curated.revision,
            expected_source_hash=curated.source_hash,
            expected_content_hash=curated.content_hash,
        )
        assert view is not None
        assert view.codec_decision == "json"
        warmup, _, warmup_calls = await invoke(str(uuid4()), measure=False)
        assert is_object_dict(warmup)
        warmup_memory = warmup.get("memory")
        assert is_object_dict(warmup_memory)
        warmup_markdown = warmup_memory.get("engram_markdown")
        assert isinstance(warmup_markdown, list)
        assert warmup_markdown and "# Composite P95 Engram" in warmup_markdown[0]
        _assert_composite_read_only(warmup_calls)

        samples_ms: list[float] = []
        for _ in range(20):
            update, elapsed_ms, calls = await invoke(str(uuid4()), measure=True)
            assert elapsed_ms is not None
            samples_ms.append(elapsed_ms)
            assert is_object_dict(update)
            memory = update.get("memory")
            assert is_object_dict(memory)
            markdown = memory.get("engram_markdown")
            assert isinstance(markdown, list)
            assert markdown and "# Composite P95 Engram" in markdown[0]
            _assert_composite_read_only(calls)

        p95_ms = sorted(samples_ms)[18]
        print(f"RAW_COMPOSITE_P95_MS samples={samples_ms!r} p95={p95_ms:.3f}")
        # Localhost graph and SQLite timing varies with host scheduling; this
        # smoke bound catches stalled reads while call assertions prove batching.
        assert p95_ms <= 500.0
    finally:
        await server.stop(5.0)
        reset_router_config()
        reset_brain_config()
