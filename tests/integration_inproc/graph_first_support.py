"""Shared state builders for graph-first Router-to-Brain retrieval tests."""

from __future__ import annotations

from collections.abc import Generator, Mapping
from contextlib import contextmanager
from operator import methodcaller
from typing import Literal, Protocol, TypeGuard, runtime_checkable
from uuid import UUID, uuid4

import pytest
from contextunity.core import BrainClient, ContextToken
from contextunity.core.cell_source import (
    CellSourceCommand,
    CellSourceRecord,
    CellSourceRef,
    CellSourceSubject,
    NormalizationProfile,
)
from contextunity.core.engrams import EngramCommand, EngramEvidenceUuidRef, EngramKind, EngramRecord
from contextunity.core.types import is_object_dict
from contextunity.router.core.config import RouterConfig, get_core_config, reset_core_config
from contextunity.router.core.context import reset_current_access_token, set_current_access_token
from contextunity.router.cortex.compiler.builder import build_local_graph
from contextunity.router.cortex.compiler.types import CompilerEdgeSpec, CompilerNodeSpec, ProjectManifest
from contextunity.router.cortex.types import GraphState

LEGACY_RETRIEVAL = ("SearchCells", "QueryEngrams", "TraverseCellGraph", "ResolveEngramsByEvidenceRefs")
RETRIEVAL_METHODS = frozenset({"RetrieveContext", *LEGACY_RETRIEVAL})

_FORMAT_NODE: CompilerNodeSpec = {
    "name": "format",
    "type": "tool",
    "tool_binding": "router_format_output",
    "pii_masking": False,
    "config": {"tool_config": {"default_format": "json"}},
}
_MEMORY_READ_NODE: CompilerNodeSpec = {
    "name": "brain_memory_read",
    "type": "tool",
    "tool_binding": "brain_memory_read",
    "pii_masking": False,
    "config": {
        "state_output_key": "memory",
        "tool_config": {"include_facts": True, "include_conversation_history": False},
    },
}


@runtime_checkable
class CompiledGraph(Protocol):
    async def ainvoke(self, state: GraphState) -> object: ...


def _is_compiled_graph(value: object) -> TypeGuard[CompiledGraph]:
    return isinstance(value, CompiledGraph)


def _compile(nodes: list[CompilerNodeSpec], *, inject: bool) -> CompiledGraph:
    names = ["__start__", *(node.get("name", "") for node in nodes), "__end__"]
    edges: list[CompilerEdgeSpec] = [
        {"from_node": source, "to_node": target} for source, target in zip(names, names[1:], strict=False)
    ]
    manifest: ProjectManifest = {"config": {"memory": {"inject": inject}}, "services": {"brain": {"enabled": True}}}
    compiled: object = methodcaller("compile")(build_local_graph(nodes, edges, manifest))
    assert _is_compiled_graph(compiled)
    return compiled


def injecting_format_graph() -> CompiledGraph:
    """One format node with Router memory injection switched on."""
    return _compile([_FORMAT_NODE], inject=True)


def memory_read_graph() -> CompiledGraph:
    """An explicit ``brain_memory_read`` node followed by the format node."""
    return _compile([_MEMORY_READ_NODE, _FORMAT_NODE], inject=False)


def graph_state(
    token: ContextToken,
    *,
    tenant_id: str,
    trace_id: str | None,
    session_id: str,
    allowed_tenants: tuple[str, ...] | None = None,
) -> GraphState:
    """One fresh Router graph state for ``tenant_id``."""
    return {
        "messages": [],
        "metadata": {
            "project_id": "test-project",
            "project_config": {"allowed_tenants": list(allowed_tenants or (tenant_id,)), "graph": {}},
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


async def invoke_as(graph: CompiledGraph, token: ContextToken, state: GraphState) -> object:
    """Invoke ``graph`` with ``token`` as the current access token."""
    reference = set_current_access_token(token)
    try:
        return await graph.ainvoke(state)
    finally:
        reset_current_access_token(reference)


def graph_first_config(brain_url: str) -> RouterConfig:
    """Local Router config with graph-first retrieval against ``brain_url``."""
    return RouterConfig.model_validate(
        {
            "local_mode": True,
            "redis": {"enabled": False},
            "shield_url": "",
            "brain_url": brain_url,
            "memory": {"graph_first_retrieval": {"enabled": True}},
        }
    )


@contextmanager
def graph_first_env(monkeypatch: pytest.MonkeyPatch, brain_url: str) -> Generator[None]:
    """Reload Router config with graph-first retrieval enabled by environment; reset it on exit."""
    monkeypatch.setenv("ROUTER_MEMORY_GRAPH_FIRST_RETRIEVAL_ENABLED", "true")
    reset_core_config()
    monkeypatch.setattr(get_core_config(), "brain_url", brain_url)
    try:
        yield
    finally:
        reset_core_config()


def documentation_command(
    *,
    tenant_id: str,
    user_id: str,
    source_path: str,
    records: Mapping[str, tuple[str, str]],
    scope_path: str | None,
    visibility: Literal["tenant", "user"] = "tenant",
) -> CellSourceCommand:
    """Ingest command for one Markdown source; ``records`` maps record key to (search text, symbol)."""
    return CellSourceCommand(
        operation_id=uuid4(),
        subject=CellSourceSubject(tenant_id=tenant_id, user_id=user_id),
        expected_revision_id=None,
        reactivate_deleted=False,
        source=CellSourceRef(kind="documentation", source_uri=f"file://{source_path}", source_key=source_path),
        scope_path=scope_path,
        visibility=visibility,
        normalization_profile=NormalizationProfile(profile_id="documentation-symbols", profile_version="1.0.0"),
        records=tuple(
            CellSourceRecord(
                record_key=record_key,
                search_text=search_text,
                title=source_path,
                payload={"source_path": source_path, "symbol": symbol, "doc_type": "markdown"},
            )
            for record_key, (search_text, symbol) in records.items()
        ),
    )


async def curate_runbook(client: BrainClient, cell_id: str, markdown: str) -> EngramRecord:
    """Curate one eligible runbook Engram backed by ``cell_id``."""
    curated = await client.curate_engram(
        EngramCommand(
            operation_id=uuid4(),
            markdown=markdown,
            kind=EngramKind.RUNBOOK,
            linked_cell_ids=(UUID(cell_id),),
            evidence_refs=(EngramEvidenceUuidRef(kind="brain_cell", id=UUID(cell_id)),),
            submitted_confidence=0.8,
        )
    )
    assert curated.eligibility.eligible is True
    return curated


def memory_of(update: object) -> dict[str, object]:
    """Narrow the ``memory`` entry of one graph update."""
    assert is_object_dict(update)
    memory = update.get("memory")
    assert is_object_dict(memory)
    return dict(memory)
