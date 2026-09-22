"""Golden in-process retrieval runbook proof through public Phase 5 seams."""

from __future__ import annotations

from collections.abc import AsyncGenerator, Awaitable, Callable
from contextlib import asynccontextmanager
from operator import methodcaller
from pathlib import Path
from typing import Protocol, TypeGuard, runtime_checkable
from uuid import UUID, uuid4

import grpc
import pytest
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
from contextunity.core.cell_edges import (
    CellEdgeReviewInput,
    CellRelation,
    CreateCellEdgeMutation,
    CreateCellEdgesInput,
    TraverseCellGraphInput,
)
from contextunity.core.cell_source import (
    CellSourceCommand,
    CellSourceRecord,
    CellSourceSubject,
    DocumentationPresentation,
    DocumentSourceRef,
    NormalizationProfile,
)
from contextunity.core.consolidation import ConsolidationRequest
from contextunity.core.engrams import EngramEvidenceUuidRef
from contextunity.core.permissions import Permissions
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
from contextunity.worker.config import (
    ConsolidationCycleConfig,
    WorkerConfig,
)
from contextunity.worker.config import (
    reset_config as reset_worker_config,
)
from contextunity.worker.config import (
    set_config as set_worker_config,
)
from contextunity.worker.engines.huey_engine import HueyEngine

from tests.integration.brain.engram_test_support import DeterministicEmbedder

pytestmark = [pytest.mark.integration, pytest.mark.inproc]

_CELL_MARKER = "phase5 golden source marker"
_EDGE_MARKER = "phase5 golden supporting marker"
_SUCCESS_RUNBOOK_CONTENT = (
    "Terminal status: committed; reason: none. "
    "Operator action: read the committed Engram and parent-pinned View through RetrieveContext."
)
_NO_EVIDENCE_RUNBOOK_CONTENT = (
    "Terminal status: no_change; reason: no_evidence. "
    "Operator action: record the terminal receipt and supply current authorized evidence; "
    "do not create an Engram directly."
)
_RUNBOOK_SCOPE = "docs.runbooks.phase5_golden_retrieval"
_NO_EVIDENCE_SCOPE = "project.consolidation.no_evidence"
_PROJECT_ID = "test-project"
_SCOPE = "project.consolidation"
_TENANT_ID = "tenant-a"
_USER_ID = "user-a"
_RUNBOOK_PATH = "docs/runbooks/phase5-golden-retrieval.md"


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
        "session_id": "phase5-golden",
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


def _state_with_update(state: GraphState, update: object) -> GraphState:
    if not is_object_dict(update):
        raise AssertionError("compiled graph must return an object update")
    return require_graph_state({**state, **update})


@asynccontextmanager
async def _huey_worker_server(config: WorkerConfig) -> AsyncGenerator[str, None]:
    """Serve Worker PATH L through the production Huey engine."""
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


def _documentation_command(
    *,
    expected_revision_id: UUID | None,
    records: tuple[CellSourceRecord, ...],
) -> CellSourceCommand:
    return CellSourceCommand(
        operation_id=uuid4(),
        subject=CellSourceSubject(tenant_id="_doc", user_id=_USER_ID),
        expected_revision_id=expected_revision_id,
        reactivate_deleted=False,
        source=DocumentSourceRef(source_path=_RUNBOOK_PATH),
        scope_path=_RUNBOOK_SCOPE,
        visibility="tenant",
        normalization_profile=NormalizationProfile(
            profile_id="documentation-symbols",
            profile_version="1.0.0",
        ),
        records=records,
    )


def _runbook_record(*, record_key: str, content: str, symbol: str) -> CellSourceRecord:
    return CellSourceRecord(
        record_key=record_key,
        search_text=content,
        presentation=DocumentationPresentation(
            source_path=_RUNBOOK_PATH,
            symbol=symbol,
            doc_type="runbook",
        ),
    )


@pytest.mark.asyncio
async def test_phase5_golden_real_huey_chain_traverses_edges_and_publishes_doc_runbook(
    tmp_path: Path,
    brain_permission_config: BrainConfig,
    token_builder: TokenBuilder,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Prove the bounded public chain and its no-evidence runbook explanation."""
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
    application_token = token_builder.mint_root(
        user_ctx={},
        permissions=(
            Permissions.BRAIN_READ,
            Permissions.BRAIN_WRITE,
            Permissions.ADMIN_WRITE,
            Permissions.MEMORY_READ,
            Permissions.MEMORY_WRITE,
            Permissions.ROUTER_EXECUTE,
        ),
        project_binding=ProjectBound(_PROJECT_ID),
        allowed_tenants=(_TENANT_ID,),
        user_id=_USER_ID,
        ttl_s=3600.0,
    )
    documentation_token = token_builder.mint_root(
        user_ctx={},
        permissions=(
            Permissions.BRAIN_READ,
            Permissions.BRAIN_WRITE,
            Permissions.DOCS_READ,
            Permissions.DOCS_WRITE,
        ),
        project_binding=ProjectBound(_PROJECT_ID),
        allowed_tenants=("_doc",),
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
    storage = SqliteBrainStore(db_path=str(tmp_path / "phase5-golden.sqlite3"), vector_dim=8)
    server = grpc.aio.server(
        interceptors=[
            RecordingBoundaryInterceptor(),
            BrainPermissionInterceptor(shield_url="", config=config),
        ]
    )
    set_worker_config(worker_config)
    monkeypatch.setenv("ROUTER_MEMORY_GRAPH_FIRST_RETRIEVAL_ENABLED", "true")
    reset_router_config()
    try:
        async with _huey_worker_server(worker_config) as worker_addr:
            config.worker_url = worker_addr
            set_brain_config(config)
            brain_pb2_grpc.add_BrainServiceServicer_to_server(
                BrainService(storage=storage, embedder=DeterministicEmbedder()),
                server,
            )
            port = server.add_insecure_port("127.0.0.1:0")
            await server.start()
            router_config = get_router_config()
            monkeypatch.setattr(router_config, "brain_url", f"127.0.0.1:{port}")
            compiled: object = methodcaller("compile")(build_local_graph(nodes, edges, manifest))
            assert _is_compiled_graph(compiled)

            async with BrainClient(
                host=f"127.0.0.1:{port}",
                token=application_token,
                tenant_id=_TENANT_ID,
            ) as client:
                no_evidence = await client.start_consolidation(
                    ConsolidationRequest(
                        operation_id=uuid4(),
                        scope=SearchScope(mode="exact", path=_NO_EVIDENCE_SCOPE),
                    )
                )
                no_evidence_explanation = await client.get_consolidation_run(no_evidence.run_id)
                assert (no_evidence.status, no_evidence.reason, no_evidence.engram) == (
                    "no_change",
                    "no_evidence",
                    None,
                )
                assert no_evidence_explanation is not None
                assert (no_evidence_explanation.run, no_evidence_explanation.next_action) == (
                    no_evidence,
                    "none",
                )
                source = await client.ingest_document(
                    command=CellSourceCommand(
                        operation_id=uuid4(),
                        subject=CellSourceSubject(tenant_id=_TENANT_ID, user_id=_USER_ID),
                        expected_revision_id=None,
                        reactivate_deleted=False,
                        source=DocumentSourceRef(source_path=_RUNBOOK_PATH),
                        scope_path=_SCOPE,
                        visibility="user",
                        normalization_profile=NormalizationProfile(
                            profile_id="documentation-symbols",
                            profile_version="1.0.0",
                        ),
                        records=(
                            _runbook_record(
                                record_key="phase5-golden-primary",
                                content=_CELL_MARKER,
                                symbol="golden-primary",
                            ),
                            _runbook_record(
                                record_key="phase5-golden-edge",
                                content=_EDGE_MARKER,
                                symbol="golden-edge",
                            ),
                        ),
                    )
                )
                assert (source.outcome, source.record_count) == ("created", 2)
                primary = await client.search_cells(
                    tenant_id=_TENANT_ID,
                    query_text=_CELL_MARKER,
                    scope=SearchScope(mode="exact", path=_SCOPE),
                    limit=1,
                    retrieval_strategy="keyword",
                )
                supporting = await client.search_cells(
                    tenant_id=_TENANT_ID,
                    query_text=_EDGE_MARKER,
                    scope=SearchScope(mode="exact", path=_SCOPE),
                    limit=1,
                    retrieval_strategy="keyword",
                )
                assert primary.summary.decision == supporting.summary.decision == "applied"
                assert (
                    primary.summary.effective_scope
                    == supporting.summary.effective_scope
                    == SearchScope(
                        mode="exact",
                        path=_SCOPE,
                    )
                )
                [primary_cell] = primary.require_applied()
                [supporting_cell] = supporting.require_applied()
                created = await client.create_cell_edges(
                    CreateCellEdgesInput(
                        tenant_id=_TENANT_ID,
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
                assert created.decision == "applied"
                traversal = await client.traverse_cell_graph(
                    TraverseCellGraphInput(
                        tenant_id=_TENANT_ID,
                        entrypoint_ids=(UUID(primary_cell.id),),
                        relations=(CellRelation.SUPPORTS,),
                        scope=SearchScope(mode="exact", path=_SCOPE),
                        max_hops=1,
                        limit=1,
                    )
                )
                assert tuple(edge.target_cell_id for edge in traversal.edges) == (UUID(supporting_cell.id),)
                request = ConsolidationRequest(
                    operation_id=uuid4(),
                    scope=SearchScope(mode="exact", path=_SCOPE),
                    evidence_refs=(EngramEvidenceUuidRef(kind="brain_cell", id=UUID(primary_cell.id)),),
                )
                run = await client.start_consolidation(request)
                durable = await client.get_engram(
                    engram_id=str(run.engram.engram_id) if run.engram is not None else "",
                    scope=request.scope,
                )

            assert (run.status, run.reason) == ("committed", None)
            assert run.engram is not None
            assert run.projection is not None
            assert run.projection.parent == run.engram
            assert durable is not None
            calls.clear()
            state = _graph_state(application_token)
            state["messages"] = [HumanMessage(content=_CELL_MARKER)]
            token_ref = set_current_access_token(application_token)
            try:
                update = await compiled.ainvoke(state)
            finally:
                reset_current_access_token(token_ref)
            assert is_object_dict(update)
            prompt = format_memory_context_for_prompt(_state_with_update(state, update))
            assert prompt is not None
            assert "# Consolidation draft" in prompt
            assert _CELL_MARKER not in prompt
            retrieval_calls = tuple(
                method
                for method in calls
                if method.rsplit("/", 1)[-1]
                in {
                    "RetrieveContext",
                    "SearchCells",
                    "QueryEngrams",
                    "TraverseCellGraph",
                    "ResolveEngramsByEvidenceRefs",
                }
            )
            assert retrieval_calls == ("/contextunity.brain.BrainService/RetrieveContext",)

            async with BrainClient(
                host=f"127.0.0.1:{port}",
                token=documentation_token,
                tenant_id="_doc",
            ) as docs:
                published = await docs.ingest_document(
                    command=_documentation_command(
                        expected_revision_id=None,
                        records=(
                            _runbook_record(
                                record_key="phase5-golden-success",
                                content=_SUCCESS_RUNBOOK_CONTENT,
                                symbol="phase5-golden-success",
                            ),
                        ),
                    )
                )
                replaced = await docs.ingest_document(
                    command=_documentation_command(
                        expected_revision_id=published.revision_id,
                        records=(
                            _runbook_record(
                                record_key="phase5-golden-success",
                                content=_SUCCESS_RUNBOOK_CONTENT,
                                symbol="phase5-golden-success",
                            ),
                            _runbook_record(
                                record_key="phase5-golden-no-evidence",
                                content=_NO_EVIDENCE_RUNBOOK_CONTENT,
                                symbol="phase5-golden-no-evidence",
                            ),
                        ),
                    )
                )
                visible = await docs.query_cells(scope_path=_RUNBOOK_SCOPE, user_id=_USER_ID)

            assert (published.outcome, published.record_count) == ("created", 1)
            assert (replaced.outcome, replaced.record_count, replaced.source_id) == (
                "replaced",
                2,
                published.source_id,
            )
            assert {(cell["tenant_id"], cell["scope_path"], cell["content"]) for cell in visible} == {
                ("_doc", _RUNBOOK_SCOPE, _SUCCESS_RUNBOOK_CONTENT),
                ("_doc", _RUNBOOK_SCOPE, _NO_EVIDENCE_RUNBOOK_CONTENT),
            }
    finally:
        await server.stop(5.0)
        reset_worker_config()
        reset_brain_config()
        reset_router_config()
