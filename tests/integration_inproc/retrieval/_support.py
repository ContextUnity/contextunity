"""Shared typed BrainHarness and compiled-Router builders for graph-first retrieval tests."""

from __future__ import annotations

from collections.abc import Generator
from contextlib import contextmanager
from dataclasses import dataclass
from operator import methodcaller
from pathlib import Path
from typing import Protocol, TypeGuard, runtime_checkable
from uuid import UUID, uuid4

import pytest
from contextunity.brain.core.config import EmbeddingEnrichmentConfig, EmbeddingProviderConfig
from contextunity.brain.core.config.main import CellEdgesConfig, EngramsConfig
from contextunity.brain.engrams.view import EngramViewPolicySettings, build_engram_view
from contextunity.core import ContextToken, SearchScope
from contextunity.core.cell_source import (
    CellSourceCommand,
    CellSourceRecord,
    CellSourceRef,
    CellSourceSubject,
    NormalizationProfile,
)
from contextunity.core.config import get_core_config as get_shared_core_config
from contextunity.core.engram_view import EngramViewIndex
from contextunity.core.engrams import EngramCommand, EngramEvidenceUuidRef, EngramKind, EngramRecord
from contextunity.core.sdk.payload import get_required_str
from contextunity.core.sdk.types import ContextUnitPayload
from contextunity.core.types import is_object_dict
from contextunity.router.core.config import RouterConfig
from contextunity.router.core.config import get_core_config as get_router_core_config
from contextunity.router.core.config import reset_core_config as reset_router_core_config
from contextunity.router.core.config import set_core_config as set_router_core_config
from contextunity.router.core.context import reset_current_access_token, set_current_access_token
from contextunity.router.cortex.compiler.builder import build_local_graph
from contextunity.router.cortex.compiler.types import CompilerEdgeSpec, CompilerNodeSpec, ProjectManifest
from contextunity.router.cortex.fault_spool import reset_router_fault_spool
from contextunity.router.cortex.types import GraphState
from langchain_core.messages import HumanMessage

from tests.integration_inproc.brain.harness import BrainHarness, RecordingBoundaryInterceptor

TENANT_ID = "tenant-a"
USER_ID = "user-a"
PROJECT_ID = "test-project"
RESOLVER_MARKER = "graph-first resolver marker"
RESOLVER_ENGRAM_MARKDOWN = "# Graph-first resolver evidence\n" * 80
RETRIEVAL_PRIMITIVE_RPCS = ("SearchCells", "QueryEngrams", "TraverseCellGraph", "ResolveEngramsByEvidenceRefs")
UDB_FAULT_RPCS = ("ReportFaultOccurrence", "ReportMitigationAttempt", "ReportRecoveryEvidence")
RETRIEVAL_FAMILY_RPCS = frozenset({"RetrieveContext", *RETRIEVAL_PRIMITIVE_RPCS, "QueryCells"})
FULL_ACCESS_PERMISSIONS = ("brain:read", "brain:write", "admin:write", "memory:read", "memory:write", "router:execute")


@runtime_checkable
class CompiledGraph(Protocol):
    async def ainvoke(self, state: GraphState) -> object: ...


def _is_compiled_graph(value: object) -> TypeGuard[CompiledGraph]:
    return isinstance(value, CompiledGraph)


@dataclass(frozen=True)
class SeededResolverEngram:
    ingest_outcome: str
    seeded_cell_count: int
    cell_id: UUID
    curated: EngramRecord
    view: EngramViewIndex | None


@dataclass(frozen=True)
class MaterializedPair:
    ingest_outcomes: tuple[str, ...]
    keyword_cell_id: str
    semantic_cell_id: str
    keyword_content_hash: str | None
    semantic_content_hash: str | None
    capability: ContextUnitPayload
    enqueue_receipts: tuple[ContextUnitPayload, ...]
    claimed_count: int
    embed_receipts: tuple[ContextUnitPayload, ...]
    embedding_statuses: tuple[ContextUnitPayload, ...]


def graph_first_harness(
    *,
    recorder: RecordingBoundaryInterceptor | None = None,
    materialized: bool = False,
) -> BrainHarness:
    """Create a zero-disk BrainHarness configured for graph-first retrieval."""
    interceptors = (recorder,) if recorder is not None else ()
    embeddings = (
        EmbeddingProviderConfig(provider="deterministic", dimension=8, space_id="w0b-materialized-v1")
        if materialized
        else None
    )
    enrichment = EmbeddingEnrichmentConfig(enabled=True) if materialized else None
    return BrainHarness(
        embeddings=embeddings,
        embedding_enrichment=enrichment,
        engrams=EngramsConfig(enabled=True),
        cell_edges=CellEdgesConfig(enabled=True),
        extra_interceptors=interceptors,
    )


def document_command(*, source_path: str, record_key: str, search_text: str) -> CellSourceCommand:
    return CellSourceCommand(
        operation_id=uuid4(),
        subject=CellSourceSubject(tenant_id=TENANT_ID, user_id=USER_ID),
        expected_revision_id=None,
        reactivate_deleted=False,
        source=CellSourceRef(kind="documentation", source_uri=f"file://{source_path}", source_key=source_path),
        scope_path=None,
        visibility="tenant",
        normalization_profile=NormalizationProfile(profile_id="documentation-symbols", profile_version="1.0.0"),
        records=(
            CellSourceRecord(
                record_key=record_key,
                search_text=search_text,
                title=source_path,
                payload={"source_path": source_path, "symbol": record_key, "doc_type": "markdown"},
            ),
        ),
    )


def engram_command(*, cell_id: UUID, markdown: str) -> EngramCommand:
    return EngramCommand(
        operation_id=uuid4(),
        markdown=markdown,
        kind=EngramKind.RUNBOOK,
        linked_cell_ids=(cell_id,),
        evidence_refs=(EngramEvidenceUuidRef(kind="brain_cell", id=cell_id),),
        submitted_confidence=0.8,
    )


def build_graph_state(token: ContextToken, query_text: str) -> GraphState:
    return {
        "messages": [HumanMessage(content=query_text)],
        "metadata": {"project_id": PROJECT_ID, "project_config": {"allowed_tenants": [TENANT_ID], "graph": {}}},
        "tenant_id": TENANT_ID,
        "session_id": "graph-first-empty",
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


def compile_memory_graph() -> CompiledGraph:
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
    compiled: object = methodcaller("compile")(build_local_graph(nodes, edges, manifest))
    if not _is_compiled_graph(compiled):
        raise TypeError("Compiled graph does not satisfy CompiledGraph protocol")
    return compiled


@contextmanager
def router_graph_first_env(
    brain_url: str,
    monkeypatch: pytest.MonkeyPatch,
    *,
    fault_spool_root: Path | None = None,
) -> Generator[RouterConfig]:
    """Configure Router for graph-first retrieval and reset cleanly on exit."""
    monkeypatch.setenv("ROUTER_MEMORY_GRAPH_FIRST_RETRIEVAL_ENABLED", "true")
    reset_router_core_config()
    if fault_spool_root is None:
        router_config = RouterConfig.model_validate(
            {
                "local_mode": True,
                "redis": {"enabled": False},
                "shield_url": "",
                "brain_url": brain_url,
                "memory": {"graph_first_retrieval": {"enabled": True}},
            }
        )
        set_router_core_config(router_config)
        monkeypatch.setattr(get_shared_core_config(), "brain_url", brain_url)
    else:
        router_config = get_router_core_config()
        monkeypatch.setattr(router_config, "brain_url", brain_url)
        router_config.memory.udb.enabled = True
        router_config.memory.udb.fault_spool_enabled = True
        router_config.memory.udb.fault_spool = router_config.memory.udb.fault_spool.model_copy(
            update={"root": fault_spool_root}
        )
        reset_router_fault_spool()
    try:
        yield router_config
    finally:
        reset_router_core_config()
        reset_router_fault_spool()


async def invoke_memory_graph(compiled: CompiledGraph, token: ContextToken, query_text: str) -> GraphState:
    """Invoke the compiled Router graph under the caller's token and merge updates."""
    state = build_graph_state(token, query_text)
    token_ref = set_current_access_token(token)
    try:
        update = await compiled.ainvoke(state)
    finally:
        reset_current_access_token(token_ref)
    if not is_object_dict(update):
        raise TypeError(f"Expected dict update from compiled graph, got {type(update).__name__}")
    observable: GraphState = {**state}
    for key in ("memory", "final_output", "dynamic"):
        raw = update.get(key)
        if is_object_dict(raw):
            observable[key] = raw
    return observable


async def seed_resolver_engram_with_view(harness: BrainHarness, token: ContextToken) -> SeededResolverEngram:
    """Seed one canonical Cell, its curated Engram, and its derived EngramView."""
    async with harness.client(tenant=TENANT_ID, token=token) as seed:
        document = await seed.ingest_document(
            command=document_command(
                source_path="docs/graph-first.md", record_key="graph-first:1", search_text=RESOLVER_MARKER
            )
        )
        seeded_cells = (
            await seed.search_cells(
                tenant_id=TENANT_ID, query_text=RESOLVER_MARKER, scope=SearchScope(mode="tenant"), limit=1
            )
        ).require_applied()
        cell_id = UUID(seeded_cells[0].id)
        curated = await seed.curate_engram(engram_command(cell_id=cell_id, markdown=RESOLVER_ENGRAM_MARKDOWN))
    policy = EngramViewPolicySettings(enabled=True, max_index_bytes=65_536, max_sections=16, max_fidelity_delta=100)
    view = build_engram_view(curated, policy)
    if view is not None:
        await harness.storage.put_engram_view(tenant_id=TENANT_ID, parent=curated, view=view)
    return SeededResolverEngram(document.outcome, len(seeded_cells), cell_id, curated, view)


async def materialize_keyword_and_semantic_cells(
    harness: BrainHarness,
    *,
    keyword_text: str,
    semantic_text: str,
) -> MaterializedPair:
    """Ingest, enqueue, claim, and embed one keyword and one semantic Cell."""
    scope = SearchScope(mode="tenant")
    docs = (
        ("docs/w0b-keyword.md", "w0b-keyword", keyword_text),
        ("docs/w0b-semantic.md", "w0b-semantic", semantic_text),
    )
    async with harness.client(tenant=TENANT_ID, role="writer") as writer:
        ingest_outcomes = tuple(
            [
                (
                    await writer.ingest_document(command=document_command(source_path=p, record_key=k, search_text=t))
                ).outcome
                for p, k, t in docs
            ]
        )
    async with harness.client(tenant=TENANT_ID, role="reader") as reader:
        kw_cell = (
            await reader.search_cells(
                tenant_id=TENANT_ID, query_text=keyword_text, scope=scope, limit=1, retrieval_strategy="keyword"
            )
        ).require_applied()[0]
        sem_cell = (
            await reader.search_cells(
                tenant_id=TENANT_ID, query_text=semantic_text, scope=scope, limit=1, retrieval_strategy="keyword"
            )
        ).require_applied()[0]
        capability = await reader.get_embedding_capability(tenant_id=TENANT_ID)
    pairs = ((kw_cell.id, kw_cell.content_hash or ""), (sem_cell.id, sem_cell.content_hash or ""))
    async with harness.client(tenant=TENANT_ID, role="writer") as writer:
        enqueue_receipts = tuple(
            [
                await writer.enqueue_cell_embedding(tenant_id=TENANT_ID, cell_id=cid, content_hash=ch)
                for cid, ch in pairs
            ]
        )
    async with harness.client(tenant=TENANT_ID, role="materializer") as materializer:
        jobs = await materializer.claim_cell_embedding_jobs(tenant_id=TENANT_ID, limit=2)
        embed_receipts = tuple(
            [
                await materializer.embed_claimed_cell(
                    tenant_id=TENANT_ID,
                    job_id=get_required_str(j, "job_id"),
                    lease_id=get_required_str(j, "lease_id"),
                )
                for j in jobs
            ]
        )
    async with harness.client(tenant=TENANT_ID, role="reader") as reader:
        statuses = tuple(
            [
                await reader.get_cell_embedding_status(tenant_id=TENANT_ID, cell_id=cid, content_hash=ch)
                for cid, ch in pairs
            ]
        )
    return MaterializedPair(
        ingest_outcomes,
        kw_cell.id,
        sem_cell.id,
        kw_cell.content_hash,
        sem_cell.content_hash,
        capability,
        enqueue_receipts,
        len(jobs),
        embed_receipts,
        statuses,
    )


def retrieval_family_methods(methods: list[str]) -> tuple[str, ...]:
    return tuple(method for method in methods if method.rsplit("/", 1)[-1] in RETRIEVAL_FAMILY_RPCS)
