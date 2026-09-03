from __future__ import annotations

from collections.abc import Generator
from contextlib import contextmanager
from dataclasses import dataclass
from uuid import UUID

import pytest
from contextunity.core.search_cells import (
    SearchCell,
    SearchCellsGateOffError,
    SearchCellsResult,
    SearchCellsSummary,
    SearchScope,
)
from contextunity.core.tokens import ContextToken
from contextunity.core.types import ContextUnitPayload

from contextunity.router.core.context import reset_current_access_token, set_current_access_token
from contextunity.router.cortex.subagents import (
    DefaultWorkerClientFactory,
    SubAgentOrchestrator,
    SubAgentPromptGenerator,
    SubAgentSpawner,
)
from contextunity.router.cortex.subagents.types import SpawnTask


@dataclass(frozen=True)
class BrainSearch:
    tenant_id: str
    query_text: str
    source_types: tuple[str, ...]


class RecordingBrainClient:
    def __init__(
        self,
        boundary: RecordingBrainBoundary,
        *,
        host: str,
        token: ContextToken,
    ) -> None:
        self._boundary = boundary
        self.host = host
        self.token = token

    async def search_cells(
        self,
        *,
        tenant_id: str,
        query_text: str,
        scope: SearchScope,
        limit: int,
        source_types: tuple[str, ...],
    ) -> SearchCellsResult:
        if scope.mode != "tenant":
            raise AssertionError("sub-agent discovery must use tenant search scope")
        self._boundary.searches.append(BrainSearch(tenant_id, query_text, source_types))
        if self._boundary.failure is not None:
            raise self._boundary.failure
        if self._boundary.gate_off:
            return SearchCellsResult(cells=(), summary=SearchCellsSummary(decision="gate_off"))
        content = self._boundary.content_by_source[source_types[0]]
        return SearchCellsResult(
            cells=(
                SearchCell(
                    id=f"{tenant_id}-{source_types[0]}",
                    tenant_id=tenant_id,
                    cell_kind="chunk",
                    content=content,
                    score=0.9,
                    source_type=source_types[0],
                ),
            )[:limit],
            summary=SearchCellsSummary(
                decision="applied",
                effective_scope=SearchScope(mode="tenant"),
            ),
        )


class RecordingBrainBoundary:
    def __init__(
        self,
        *,
        failure: Exception | None = None,
        gate_off: bool = False,
        semantic_content: str = "semantic guidance",
        procedural_content: str = "procedural example",
    ) -> None:
        self.failure = failure
        self.gate_off = gate_off
        self.content_by_source = {
            "semantic": semantic_content,
            "procedural": procedural_content,
        }
        self.clients: list[RecordingBrainClient] = []
        self.searches: list[BrainSearch] = []

    def connect(self, *, host: str, token: ContextToken) -> RecordingBrainClient:
        client = RecordingBrainClient(self, host=host, token=token)
        self.clients.append(client)
        return client


@dataclass(frozen=True)
class WorkerStart:
    workflow_type: str
    wire: ContextUnitPayload
    provenance: list[str]
    trace_id: UUID


class RecordingWorkerBoundary:
    def __init__(self, *, failure: Exception | None = None) -> None:
        self.failure = failure
        self.client_tokens: list[ContextToken | None] = []
        self.starts: list[WorkerStart] = []

    async def create(self, *, token: ContextToken | None) -> RecordingWorkerBoundary:
        self.client_tokens.append(token)
        return self

    async def start_workflow(
        self,
        *,
        workflow_type: str,
        wire: ContextUnitPayload,
        provenance: list[str],
        trace_id: UUID,
    ) -> ContextUnitPayload:
        if self.failure is not None:
            raise self.failure
        self.starts.append(WorkerStart(workflow_type, wire, provenance, trace_id))
        return {"workflow_id": "workflow-1"}


@contextmanager
def caller_token(token: ContextToken) -> Generator[None, None, None]:
    token_ref = set_current_access_token(token)
    try:
        yield
    finally:
        reset_current_access_token(token_ref)


def token_for(tenant_id: str) -> ContextToken:
    return ContextToken(
        token_id=f"caller-{tenant_id}",
        permissions=("brain:read",),
        allowed_tenants=(tenant_id,),
    )


def _install_brain_boundary(
    monkeypatch: pytest.MonkeyPatch,
    boundary: RecordingBrainBoundary,
) -> None:
    monkeypatch.setattr(
        "contextunity.router.cortex.subagents.prompt_generator.BrainClient",
        boundary.connect,
    )


def test_spawner_defaults_preserve_process_global_dependencies() -> None:
    spawner = SubAgentSpawner()

    assert isinstance(spawner.prompt_generator, SubAgentPromptGenerator)
    assert isinstance(spawner.worker_client_factory, DefaultWorkerClientFactory)


@pytest.mark.asyncio
async def test_prompt_generator_uses_configured_or_explicit_brain_endpoint(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    from contextunity.router.core.config import RouterConfig

    configured = RouterConfig(brain_url="brain.configured:50051")
    monkeypatch.setattr(
        "contextunity.router.core.config.get_core_config",
        lambda: configured,
    )
    brain = RecordingBrainBoundary()
    _install_brain_boundary(monkeypatch, brain)

    await SubAgentPromptGenerator().generate_manifest({}, "task_executor", "tenant-a")
    await SubAgentPromptGenerator(brain_endpoint="brain.explicit:50051").generate_manifest(
        {}, "task_executor", "tenant-b"
    )

    assert [client.host for client in brain.clients] == [
        "brain.configured:50051",
        "brain.explicit:50051",
    ]


@pytest.mark.asyncio
async def test_prompt_generator_separates_tenant_clients_and_service_tokens(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    brain = RecordingBrainBoundary()
    _install_brain_boundary(monkeypatch, brain)
    generator = SubAgentPromptGenerator(brain_endpoint="brain.mesh:50051")

    await generator.generate_manifest({}, "task_executor", "tenant-a")
    await generator.generate_manifest({}, "task_executor", "tenant-a")
    await generator.generate_manifest({}, "task_executor", "tenant-b")

    assert [client.host for client in brain.clients] == ["brain.mesh:50051", "brain.mesh:50051"]
    assert [client.token.allowed_tenants for client in brain.clients] == [
        ("tenant-a",),
        ("tenant-b",),
    ]


@pytest.mark.asyncio
async def test_prompt_generation_degrades_when_brain_query_fails(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    brain = RecordingBrainBoundary(failure=ConnectionError("brain down"))
    _install_brain_boundary(monkeypatch, brain)
    generator = SubAgentPromptGenerator(brain_endpoint="brain.mesh:50051")
    manifest = await generator.generate_manifest(
        {"description": "inspect"}, "task_executor", "tenant-a"
    )

    assert "inspect" in manifest
    assert "Relevant Knowledge" not in manifest
    assert "Available Tools & Examples" not in manifest


@pytest.mark.asyncio
async def test_prompt_generation_propagates_search_gate_off(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    brain = RecordingBrainBoundary(gate_off=True)
    _install_brain_boundary(monkeypatch, brain)
    generator = SubAgentPromptGenerator(brain_endpoint="brain.mesh:50051")

    with pytest.raises(SearchCellsGateOffError, match="search_cells_gate_off"):
        await generator.generate_manifest({"description": "inspect"}, "task_executor", "tenant-a")


@pytest.mark.asyncio
async def test_orchestrator_preserves_tenant_prompt_trace_and_worker_caller_token(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    brain = RecordingBrainBoundary(
        semantic_content="tenant-a semantic guidance",
        procedural_content="tenant-a procedural example",
    )
    worker = RecordingWorkerBoundary()
    _install_brain_boundary(monkeypatch, brain)
    generator = SubAgentPromptGenerator(brain_endpoint="brain.mesh:50051")
    spawner = SubAgentSpawner(
        manifest_generator=generator,
        worker_client_factory=worker,
    )
    orchestrator = SubAgentOrchestrator()
    orchestrator.spawner = spawner
    token = token_for("tenant-a")

    with caller_token(token):
        result = await orchestrator.orchestrate_subagents(
            parent_agent_id="parent-agent",
            tasks=[SpawnTask(description="inspect", context="attached context")],
            strategy="sequential",
            tenant_id="tenant-a",
            session_id="session-a",
            trace_id="00000000-0000-0000-0000-000000000123",
        )

    assert result.get("total") == 1
    successful = result.get("successful")
    assert successful is not None
    assert successful[0].get("status") == "completed"
    assert worker.client_tokens == [token]
    start = worker.starts[0]
    assert start.workflow_type == "subagent"
    assert start.trace_id.hex == "00000000000000000000000000000123"
    assert start.provenance == [f"router:spawn:{start.wire['subagent_id']}"]
    assert start.wire["isolation_context"] == {
        "tenant_id": "tenant-a",
        "session_id": "session-a",
        "trace_id": "00000000-0000-0000-0000-000000000123",
        "parent_agent_id": "parent-agent",
        "subagent_id": start.wire["subagent_id"],
    }
    config = start.wire["config"]
    match config:
        case {"system_prompt": str() as prompt}:
            pass
        case _:
            raise AssertionError("Worker wire must contain a string system prompt")
    assert isinstance(prompt, str)
    assert "tenant-a semantic guidance" in prompt
    assert "tenant-a procedural example" in prompt
    assert [search.tenant_id for search in brain.searches] == ["tenant-a", "tenant-a"]
    assert [search.source_types for search in brain.searches] == [("semantic",), ("procedural",)]


@pytest.mark.asyncio
async def test_spawner_propagates_worker_failure_from_public_boundary(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    brain = RecordingBrainBoundary()
    worker = RecordingWorkerBoundary(failure=ConnectionError("worker down"))
    _install_brain_boundary(monkeypatch, brain)
    generator = SubAgentPromptGenerator(brain_endpoint="brain.mesh:50051")
    spawner = SubAgentSpawner(
        manifest_generator=generator,
        worker_client_factory=worker,
    )
    token = token_for("tenant-a")

    with pytest.raises(ConnectionError, match="worker down"):
        await spawner.spawn_subagent(
            parent_agent_id="parent-agent",
            task=SpawnTask(description="inspect"),
            tenant_id="tenant-a",
            token=token,
        )


pytestmark = pytest.mark.ordinary
