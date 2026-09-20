"""Public Router injection seam for Brain-created consolidation Engrams."""

from __future__ import annotations

from collections.abc import AsyncGenerator, Awaitable, Callable
from contextlib import asynccontextmanager
from dataclasses import dataclass, field
from hashlib import sha256
from operator import methodcaller
from pathlib import Path
from typing import Protocol, TypeGuard, cast, runtime_checkable
from uuid import UUID, uuid4

import grpc
import pytest
from contextunity.brain.consolidation import WorkerDispatchReceipt
from contextunity.brain.core.config import (
    BrainConfig,
    ConsolidationConfig,
)
from contextunity.brain.core.config import (
    reset_core_config as reset_brain_config,
)
from contextunity.brain.core.config import (
    set_core_config as set_brain_config,
)
from contextunity.brain.service.brain_service import BrainService
from contextunity.brain.service.interceptors import BrainPermissionInterceptor
from contextunity.brain.storage.sqlite import SqliteBrainStore
from contextunity.core import ContextToken, TokenBuilder, brain_pb2_grpc
from contextunity.core.cell_source import (
    CellSourceCommand,
    CellSourceRecord,
    CellSourceSubject,
    DocumentationPresentation,
    DocumentSourceRef,
    NormalizationProfile,
)
from contextunity.core.consolidation import (
    CONSOLIDATION_ACTIVITY_SLOTS,
    ConsolidationActivityResult,
    ConsolidationDraft,
    ConsolidationJob,
    ConsolidationRequest,
    ConsolidationWorkerResult,
)
from contextunity.core.engram_view import EngramViewRequest
from contextunity.core.engrams import EngramEvidenceUuidRef
from contextunity.core.sdk import BrainClient
from contextunity.core.search_cells import SearchScope
from contextunity.core.tokens import ProjectBound
from contextunity.core.types import is_object_dict
from contextunity.router.cortex.compiler.types import (
    CompilerEdgeSpec,
    CompilerNodeSpec,
    ProjectManifest,
)
from contextunity.router.cortex.types import GraphState, require_graph_state
from contextunity.worker.config import ConsolidationCycleConfig, WorkerConfig
from contextunity.worker.config import reset_config as reset_worker_config
from contextunity.worker.config import set_config as set_worker_config
from contextunity.worker.engines.huey_engine import HueyEngine

from tests.integration.brain.engram_test_support import DeterministicEmbedder
from tests.integration_inproc.trace_terminal_harness import terminal_trace

pytestmark = [pytest.mark.integration, pytest.mark.inproc]

_DRAFT_MARKDOWN = "# Consolidated router context\nBrain-created synthesis for automatic injection."
_CELL_MARKER = "consolidation graph-first source marker"
_TENANT_ID = "tenant-a"
_PROJECT_ID = "test-project"
_USER_ID = "user-a"
_SCOPE = "project.consolidation"


@runtime_checkable
class _CompiledGraph(Protocol):
    async def ainvoke(self, state: GraphState) -> object: ...


def _is_compiled_graph(value: object) -> TypeGuard[_CompiledGraph]:
    return isinstance(value, _CompiledGraph)


def _graph_state(token: ContextToken) -> GraphState:
    return {
        "messages": [],
        "metadata": {
            "project_id": _PROJECT_ID,
            "project_config": {"allowed_tenants": [_TENANT_ID], "graph": {}},
        },
        "tenant_id": _TENANT_ID,
        "session_id": "consolidation-graph-first",
        "platform": "inproc",
        "access_token": token,
        "iteration": 0,
        "max_iterations": 1,
        "allowed_tools": [],
        "denied_tools": [],
        "trace_id": None,
        "_start_ts": 0.0,
        "final_output": {},
        "structured_output": "",
        "intermediate_results": {},
        "_last_node": "",
        "_raw_output": "",
        "dynamic": {},
        "__token__": token,
    }


@asynccontextmanager
async def _huey_worker_server(config: WorkerConfig) -> AsyncGenerator[str, None]:
    """Serve the production Worker transport over its PATH L runtime."""
    from contextunity.core import worker_pb2_grpc
    from contextunity.worker.interceptors import WorkerPermissionInterceptor
    from contextunity.worker.service import WorkerService

    server = grpc.aio.server(interceptors=[WorkerPermissionInterceptor(shield_url="", config=config)])
    worker_pb2_grpc.add_WorkerServiceServicer_to_server(
        WorkerService(engine_override=HueyEngine()),
        server,
    )
    port = server.add_insecure_port("127.0.0.1:0")
    await server.start()
    try:
        yield f"127.0.0.1:{port}"
    finally:
        await server.stop(5.0)


def _state_with_update(state: GraphState, update: object) -> GraphState:
    """Narrow a compiled graph update before using it as complete graph state."""
    if not is_object_dict(update):
        raise AssertionError("compiled graph must return an object update")
    return require_graph_state({**state, **update})


def _draft_ready(job: ConsolidationJob) -> ConsolidationWorkerResult:
    """Return a protocol-valid immediate Worker result at the external boundary."""
    snapshot = job.snapshot
    assert snapshot is not None
    activities = tuple(
        ConsolidationActivityResult(
            run_id=job.run_id,
            tenant_id=job.tenant_id,
            project_id=job.project_id,
            plan_digest=job.plan_digest,
            snapshot_id=snapshot.snapshot_id,
            slot_id=slot,
            payload_ref=uuid4(),
            content_hash=sha256((_DRAFT_MARKDOWN if slot == "draft" else f"{slot} output").encode("utf-8")).hexdigest(),
            redacted_output=_DRAFT_MARKDOWN if slot == "draft" else f"{slot} output",
        )
        for slot in CONSOLIDATION_ACTIVITY_SLOTS
    )
    draft = ConsolidationDraft(
        run_id=job.run_id,
        tenant_id=job.tenant_id,
        project_id=job.project_id,
        plan_digest=job.plan_digest,
        snapshot_id=snapshot.snapshot_id,
        markdown=_DRAFT_MARKDOWN,
        activity_results=activities,
        fan_in_refs=tuple(activity.fan_in_ref() for activity in activities),
    )
    return ConsolidationWorkerResult(
        run_id=job.run_id,
        plan_digest=job.plan_digest,
        status="draft_ready",
        reason="draft_compiled",
        draft=draft,
    )


@dataclass
class _ImmediateDraftWorker:
    """The only fake is the unavailable Worker boundary; Brain still curates."""

    dispatches: list[ConsolidationJob] = field(default_factory=list)

    async def is_enabled(self, *, tenant_id: str, project_id: str) -> bool:
        return (tenant_id, project_id) == (_TENANT_ID, _PROJECT_ID)

    async def dispatch(self, *, tenant_id: str, project_id: str, job: ConsolidationJob) -> WorkerDispatchReceipt:
        assert (tenant_id, project_id) == (_TENANT_ID, _PROJECT_ID)
        self.dispatches.append(job)
        return WorkerDispatchReceipt(
            workflow_id=f"{_TENANT_ID}:{_PROJECT_ID}:ConsolidationWorkflow-{job.run_id}",
            worker_run_id=f"inproc-{job.run_id}",
            immediate_result=_draft_ready(job),
        )

    async def get_task_status(self, **_: object) -> ConsolidationWorkerResult | None:
        raise AssertionError("immediate Worker results must not be polled")


@pytest.mark.asyncio
async def test_committed_consolidation_engram_is_injected_through_public_graph_first(
    tmp_path: Path,
    brain_permission_config: BrainConfig,
    token_builder: TokenBuilder,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """A public consolidation commit needs no Router-side materialization to inject.

    Accepted claim -> public Brain consolidation -> compiled Router graph ->
    localhost Brain ``RetrieveContext`` -> injected committed Engram Markdown.
    Mutation detected: bypassing the composite read, skipping evidence-to-Engram
    resolution, or adding Router materialization/storage causes this test to fail.
    """
    from contextunity.router.core.config import (
        get_core_config as get_router_config,
    )
    from contextunity.router.core.config import (
        reset_core_config as reset_router_config,
    )
    from contextunity.router.core.context import (
        reset_current_access_token,
        set_current_access_token,
    )
    from contextunity.router.cortex.compiler.builder import build_local_graph
    from contextunity.router.cortex.compiler.memory_injection.prompt import (
        format_memory_context_for_prompt,
    )
    from langchain_core.messages import HumanMessage

    calls: list[str] = []

    class RecordingBoundaryInterceptor(grpc.aio.ServerInterceptor):
        async def intercept_service[_TRequest, _TResponse](
            self,
            continuation: Callable[
                [grpc.HandlerCallDetails],
                Awaitable[grpc.RpcMethodHandler[_TRequest, _TResponse] | None],
            ],
            handler_call_details: grpc.HandlerCallDetails,
        ) -> grpc.RpcMethodHandler[_TRequest, _TResponse] | None:
            calls.append(handler_call_details.method)
            return await continuation(handler_call_details)

    config = brain_permission_config
    config.embeddings.provider = "deterministic"
    config.embeddings.dimension = 8
    config.engrams = config.engrams.model_copy(update={"enabled": True})
    config.cell_edges = config.cell_edges.model_copy(update={"enabled": True})
    config.consolidation = ConsolidationConfig(enabled=True)
    set_brain_config(config)
    monkeypatch.setenv("ROUTER_MEMORY_GRAPH_FIRST_RETRIEVAL_ENABLED", "true")
    reset_router_config()
    storage = SqliteBrainStore(db_path=str(tmp_path / "consolidation-graph-first.sqlite3"), vector_dim=8)
    worker = _ImmediateDraftWorker()
    server = grpc.aio.server(
        interceptors=[
            RecordingBoundaryInterceptor(),
            BrainPermissionInterceptor(shield_url="", config=config),
        ]
    )
    brain_pb2_grpc.add_BrainServiceServicer_to_server(
        BrainService(
            storage=storage,
            embedder=DeterministicEmbedder(),
            consolidation_worker=worker,
        ),
        server,
    )
    port = server.add_insecure_port("127.0.0.1:0")
    await server.start()
    router_config = get_router_config()
    monkeypatch.setattr(router_config, "brain_url", f"127.0.0.1:{port}")
    token = token_builder.mint_root(
        user_ctx={},
        permissions=(
            "brain:read",
            "brain:write",
            "admin:write",
            "memory:read",
            "memory:write",
            "router:execute",
        ),
        project_binding=ProjectBound(_PROJECT_ID),
        allowed_tenants=(_TENANT_ID,),
        user_id=_USER_ID,
        ttl_s=3600.0,
    )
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
    manifest: ProjectManifest = {
        "config": {"memory": {"inject": True, "scope_path": _SCOPE}},
        "services": {"brain": {"enabled": True}},
    }
    compiled: object = methodcaller("compile")(build_local_graph(nodes, edges, manifest))
    assert _is_compiled_graph(compiled)
    try:
        async with BrainClient(host=f"127.0.0.1:{port}", token=token, tenant_id=_TENANT_ID) as client:
            source = await client.ingest_document(
                command=CellSourceCommand(
                    operation_id=uuid4(),
                    subject=CellSourceSubject(tenant_id=_TENANT_ID, user_id=_USER_ID),
                    expected_revision_id=None,
                    reactivate_deleted=False,
                    source=DocumentSourceRef(source_path="docs/consolidation.md"),
                    scope_path=_SCOPE,
                    visibility="user",
                    normalization_profile=NormalizationProfile(
                        profile_id="documentation-symbols", profile_version="1.0.0"
                    ),
                    records=(
                        CellSourceRecord(
                            record_key="consolidation:1",
                            search_text=_CELL_MARKER,
                            presentation=DocumentationPresentation(
                                source_path="docs/consolidation.md",
                                symbol="consolidation:1",
                                doc_type="markdown",
                            ),
                        ),
                    ),
                )
            )
            assert source.outcome == "created"
            cells = (
                await client.search_cells(
                    tenant_id=_TENANT_ID,
                    query_text=_CELL_MARKER,
                    scope=SearchScope(mode="exact", path=_SCOPE),
                    limit=1,
                )
            ).require_applied()
            assert len(cells) == 1
            cell_id = UUID(cells[0].id)
            request = ConsolidationRequest(
                operation_id=uuid4(),
                scope=SearchScope(mode="exact", path=_SCOPE),
                evidence_refs=(EngramEvidenceUuidRef(kind="brain_cell", id=cell_id),),
            )
            run = await client.start_consolidation(request)
            assert run.status == "committed"
            assert run.engram is not None
            durable = await client.get_engram(engram_id=str(run.engram.engram_id), scope=request.scope)

        assert durable is not None
        assert durable.markdown == _DRAFT_MARKDOWN
        assert len(worker.dispatches) == 1
        calls.clear()
        token_ref = set_current_access_token(token)
        try:
            state = _graph_state(token)
            state["messages"] = [HumanMessage(content=_CELL_MARKER)]
            update = await compiled.ainvoke(state)
        finally:
            reset_current_access_token(token_ref)
    finally:
        await server.stop(5.0)
        reset_brain_config()
        reset_router_config()

    assert is_object_dict(update)
    prompt = format_memory_context_for_prompt(cast(GraphState, {**state, **update}))
    assert prompt is not None
    assert _DRAFT_MARKDOWN in prompt
    assert _CELL_MARKER not in prompt
    retrieval_family = tuple(
        method
        for method in calls
        if method.rsplit("/", 1)[-1]
        in {
            "RetrieveContext",
            "SearchCells",
            "QueryEngrams",
            "TraverseCellGraph",
            "ResolveEngramsByEvidenceRefs",
            "QueryCells",
        }
    )
    assert retrieval_family == ("/contextunity.brain.BrainService/RetrieveContext",)


@pytest.mark.asyncio
async def test_real_huey_consolidation_lifecycle_commits_and_injects_through_graph_first(
    tmp_path: Path,
    brain_permission_config: BrainConfig,
    token_builder: TokenBuilder,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """The accepted public path owns Worker activity before GraphFirst injection.

    Accepted claim -> BrainDreamer plan -> production Worker RPC/Huey lifecycle
    -> Brain Curator durable Engram and parent-pinned View outcome -> SDK readback
    -> compiled Router GraphFirst injection. Sensitivity check: recompiling with
    GraphFirst disabled removes this retrieval and injection.
    """
    from contextunity.router.core.config import (
        get_core_config as get_router_config,
    )
    from contextunity.router.core.config import (
        reset_core_config as reset_router_config,
    )
    from contextunity.router.core.context import (
        reset_current_access_token,
        set_current_access_token,
    )
    from contextunity.router.cortex.compiler.builder import build_local_graph
    from contextunity.router.cortex.compiler.memory_injection.prompt import (
        format_memory_context_for_prompt,
    )
    from langchain_core.messages import HumanMessage

    calls: list[str] = []

    class RecordingBoundaryInterceptor(grpc.aio.ServerInterceptor):
        async def intercept_service[_TRequest, _TResponse](
            self,
            continuation: Callable[
                [grpc.HandlerCallDetails],
                Awaitable[grpc.RpcMethodHandler[_TRequest, _TResponse] | None],
            ],
            handler_call_details: grpc.HandlerCallDetails,
        ) -> grpc.RpcMethodHandler[_TRequest, _TResponse] | None:
            calls.append(handler_call_details.method)
            return await continuation(handler_call_details)

    config = brain_permission_config
    config.embeddings.provider = "deterministic"
    config.embeddings.dimension = 8
    config.engrams = config.engrams.model_copy(update={"enabled": True})
    config.engram_view = config.engram_view.model_copy(update={"enabled": True})
    config.cell_edges = config.cell_edges.model_copy(update={"enabled": True})
    config.consolidation = ConsolidationConfig(enabled=True)
    worker_config = WorkerConfig(
        local_mode=True,
        worker_tenants=_TENANT_ID,
        worker_engine="huey",
        redis=config.redis.model_copy(update={"enabled": False}),
        security=config.security,
        consolidation_cycle=ConsolidationCycleConfig(enabled=True),
    )
    set_worker_config(worker_config)
    monkeypatch.setenv("ROUTER_MEMORY_GRAPH_FIRST_RETRIEVAL_ENABLED", "true")
    reset_router_config()
    storage = SqliteBrainStore(db_path=str(tmp_path / "real-huey-graph-first.sqlite3"), vector_dim=8)
    token = token_builder.mint_root(
        user_ctx={},
        permissions=(
            "brain:read",
            "brain:write",
            "admin:write",
            "memory:read",
            "memory:write",
            "router:execute",
            "trace:read",
            "trace:write",
        ),
        project_binding=ProjectBound(_PROJECT_ID),
        allowed_tenants=(_TENANT_ID,),
        user_id=_USER_ID,
        ttl_s=3600.0,
    )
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
    manifest: ProjectManifest = {
        "config": {"memory": {"inject": True, "scope_path": _SCOPE}},
        "services": {"brain": {"enabled": True}},
    }
    server = grpc.aio.server(
        interceptors=[
            RecordingBoundaryInterceptor(),
            BrainPermissionInterceptor(shield_url="", config=config),
        ]
    )
    try:
        async with _huey_worker_server(worker_config) as worker_addr:
            config.worker_url = worker_addr
            set_brain_config(config)
            brain_pb2_grpc.add_BrainServiceServicer_to_server(
                BrainService(
                    storage=storage,
                    embedder=DeterministicEmbedder(),
                ),
                server,
            )
            port = server.add_insecure_port("127.0.0.1:0")
            await server.start()
            router_config = get_router_config()
            monkeypatch.setattr(router_config, "brain_url", f"127.0.0.1:{port}")
            compiled: object = methodcaller("compile")(build_local_graph(nodes, edges, manifest))
            assert _is_compiled_graph(compiled)

            async with BrainClient(host=f"127.0.0.1:{port}", token=token, tenant_id=_TENANT_ID) as client:
                source = await client.ingest_document(
                    command=CellSourceCommand(
                        operation_id=uuid4(),
                        subject=CellSourceSubject(tenant_id=_TENANT_ID, user_id=_USER_ID),
                        expected_revision_id=None,
                        reactivate_deleted=False,
                        source=DocumentSourceRef(source_path="docs/consolidation-real-worker.md"),
                        scope_path=_SCOPE,
                        visibility="user",
                        normalization_profile=NormalizationProfile(
                            profile_id="documentation-symbols", profile_version="1.0.0"
                        ),
                        records=(
                            CellSourceRecord(
                                record_key="consolidation:real-worker",
                                search_text=_CELL_MARKER,
                                presentation=DocumentationPresentation(
                                    source_path="docs/consolidation-real-worker.md",
                                    symbol="consolidation:real-worker",
                                    doc_type="markdown",
                                ),
                            ),
                        ),
                    )
                )
                assert source.outcome == "created"
                cells = (
                    await client.search_cells(
                        tenant_id=_TENANT_ID,
                        query_text=_CELL_MARKER,
                        scope=SearchScope(mode="exact", path=_SCOPE),
                        limit=1,
                    )
                ).require_applied()
                assert len(cells) == 1
                request = ConsolidationRequest(
                    operation_id=uuid4(),
                    scope=SearchScope(mode="exact", path=_SCOPE),
                    evidence_refs=(EngramEvidenceUuidRef(kind="brain_cell", id=UUID(cells[0].id)),),
                )
                run = await client.start_consolidation(request)
                durable = await client.get_engram(
                    engram_id=str(run.engram.engram_id) if run.engram is not None else "",
                    scope=request.scope,
                )
                assert run.engram is not None
                view = await client.get_engram_view(
                    EngramViewRequest(
                        engram_id=run.engram.engram_id,
                        scope=request.scope,
                        expected_revision=run.engram.revision,
                        expected_source_hash=run.engram.source_hash,
                        expected_content_hash=run.engram.content_hash,
                    )
                )
                explained = await client.get_consolidation_run(run.run_id)

            assert (run.status, run.reason) == ("committed", None)
            assert run.engram is not None
            assert run.projection is not None
            assert run.projection.parent == run.engram
            assert run.projection.pin_state in {"pin_set", "pin_refreshed"}
            assert run.lifecycle is not None
            assert tuple(activity.slot_id for activity in run.lifecycle.activities) == CONSOLIDATION_ACTIVITY_SLOTS
            assert all(activity.state == "completed" for activity in run.lifecycle.activities)
            assert durable is not None
            assert durable.markdown != ""
            assert view is not None
            assert view.codec_decision == "json"
            assert explained is not None
            assert explained.run == run

            calls.clear()
            token_ref = set_current_access_token(token)
            state = _graph_state(token)
            state["messages"] = [HumanMessage(content=_CELL_MARKER)]
            try:
                update = await compiled.ainvoke(state)
            finally:
                reset_current_access_token(token_ref)

            assert is_object_dict(update)
            prompt = format_memory_context_for_prompt(_state_with_update(state, update))
            assert prompt is not None
            assert "# Consolidation draft" in prompt
            assert "Current brain_cell verified against its active source manifest." in prompt
            assert _CELL_MARKER not in prompt
            retrieval_family = tuple(
                method
                for method in calls
                if method.rsplit("/", 1)[-1]
                in {
                    "RetrieveContext",
                    "SearchCells",
                    "QueryEngrams",
                    "TraverseCellGraph",
                    "ResolveEngramsByEvidenceRefs",
                    "QueryCells",
                }
            )
            assert retrieval_family == ("/contextunity.brain.BrainService/RetrieveContext",)

            terminal = terminal_trace(
                tenant_id=_TENANT_ID,
                user_id=_USER_ID,
                status="succeeded",
            )
            async with BrainClient(host=f"127.0.0.1:{port}", token=token, tenant_id=_TENANT_ID) as trace_client:
                receipt = await trace_client.finalize_execution_trace(terminal_trace=terminal)
                traces = await trace_client.get_traces(
                    tenant_id=_TENANT_ID,
                    user_id=_USER_ID,
                    agent_id="inproc-trace-agent",
                )
            assert receipt["outcome"] == "created"
            assert receipt["trace_id"] == terminal["trace_id"]
            assert len(traces) == 1
            assert traces[0].get("id") == terminal["trace_id"]
            assert traces[0].get("terminal_status") == "succeeded"

            monkeypatch.setenv("ROUTER_MEMORY_GRAPH_FIRST_RETRIEVAL_ENABLED", "false")
            reset_router_config()
            disabled_router_config = get_router_config()
            monkeypatch.setattr(disabled_router_config, "brain_url", f"127.0.0.1:{port}")
            disabled: object = methodcaller("compile")(build_local_graph(nodes, edges, manifest))
            assert _is_compiled_graph(disabled)
            calls.clear()
            token_ref = set_current_access_token(token)
            disabled_state = _graph_state(token)
            disabled_state["messages"] = [HumanMessage(content=_CELL_MARKER)]
            try:
                disabled_update = await disabled.ainvoke(disabled_state)
            finally:
                reset_current_access_token(token_ref)

            assert is_object_dict(disabled_update)
            disabled_prompt = format_memory_context_for_prompt(_state_with_update(disabled_state, disabled_update))
            assert disabled_prompt is not None
            assert "# Consolidation draft" not in disabled_prompt
            assert "Current brain_cell verified against its active source manifest." not in disabled_prompt
            disabled_retrieval_family = tuple(
                method
                for method in calls
                if method.rsplit("/", 1)[-1]
                in {
                    "RetrieveContext",
                    "SearchCells",
                    "QueryEngrams",
                    "TraverseCellGraph",
                    "ResolveEngramsByEvidenceRefs",
                    "QueryCells",
                }
            )
            assert disabled_retrieval_family == ("/contextunity.brain.BrainService/SearchCells",)
    finally:
        await server.stop(5.0)
        reset_worker_config()
        reset_brain_config()
        reset_router_config()
