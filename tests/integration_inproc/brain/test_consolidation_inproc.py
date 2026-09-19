"""Public in-process transport contracts for Brain-owned consolidation runs."""

from __future__ import annotations

import asyncio
import json
from collections.abc import Awaitable, Callable, Generator
from dataclasses import dataclass, field
from hashlib import sha256
from pathlib import Path
from uuid import UUID, uuid4

import pytest
from contextunity.brain.consolidation import WorkerDispatchReceipt
from contextunity.brain.core.config import ConsolidationConfig, reset_core_config, set_core_config
from contextunity.brain.service.brain_service import BrainService
from contextunity.brain.storage.sqlite import SqliteBrainStore
from contextunity.core.cell_source import (
    CellSourceCommand,
    CellSourceRecord,
    CellSourceSubject,
    KnowledgePresentation,
    KnowledgeSourceRef,
    NormalizationProfile,
)
from contextunity.core.config import SharedSecurityConfig
from contextunity.core.config.models import RedisConfig
from contextunity.core.consolidation import (
    CONSOLIDATION_ACTIVITY_SLOTS,
    ConsolidationActivityResult,
    ConsolidationDraft,
    ConsolidationEvidenceWindow,
    ConsolidationJob,
    ConsolidationRequest,
    ConsolidationRun,
    ConsolidationWorkerResult,
)
from contextunity.core.engrams import EngramEvidenceUuidRef
from contextunity.core.exceptions import PlatformServiceError
from contextunity.core.permissions import Permissions
from contextunity.core.sdk.contextunit import ContextUnit
from contextunity.core.search_cells import SearchScope
from contextunity.core.signing import HmacBackend, reset_signing_backend, set_signing_backend
from contextunity.core.types import ContextUnitPayload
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
from contextunity.worker.engines.base import BaseTaskEngine
from typer.testing import CliRunner

from tests.integration.brain.engram_test_support import (
    DeterministicEmbedder,
    brain_client,
    brain_server,
    brain_service,
    serialized_test_token,
)
from tests.integration.brain.engram_test_support import (
    engram_config as make_engram_config,
)

pytestmark = [pytest.mark.integration, pytest.mark.inproc]


class _ConsolidationRecordingWorkerEngine(BaseTaskEngine):
    """Observe a real Worker RPC after its production authorization boundary."""

    def __init__(self) -> None:
        self.started: list[tuple[str, str, list[object], str | None]] = []

    async def start_workflow(
        self,
        unit: ContextUnit,
        workflow_type: str,
        tenant_id: str,
        task_queue: str,
        workflow_args: list[object],
        **kwargs: object,
    ) -> ContextUnitPayload:
        del unit, task_queue
        identity = kwargs.get("workflow_identity")
        assert identity is None or isinstance(identity, str)
        self.started.append((workflow_type, tenant_id, workflow_args, identity))
        return {"workflow_id": "worker-consolidation", "run_id": "worker-run", "status": "started"}

    async def get_task_status(self, workflow_id: str) -> ContextUnitPayload:
        del workflow_id
        return {"status": "running"}

    async def register_schedules(
        self,
        project_id: str,
        tenant_id: str,
        schedules: list[ContextUnitPayload],
    ) -> int:
        del project_id, tenant_id, schedules
        return 0


class _EnabledNoDispatchWorker:
    """Admit the Worker gate without allowing a no-evidence outbound job."""

    async def is_enabled(self, *, tenant_id: str, project_id: str) -> bool:
        assert (tenant_id, project_id) == ("tenant-a", "platform")
        return True

    async def dispatch(self, **_: object) -> WorkerDispatchReceipt:
        raise AssertionError("empty evidence must not dispatch to Worker")

    async def get_task_status(
        self,
        *,
        tenant_id: str,
        project_id: str,
        workflow_id: str,
        job: ConsolidationJob,
    ) -> ConsolidationWorkerResult | None:
        del tenant_id, project_id, workflow_id, job
        raise AssertionError("empty evidence must not poll Worker")


def _draft_ready(job: ConsolidationJob) -> ConsolidationWorkerResult:
    """Build the same immediate typed receipt Huey returns after local completion."""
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
            content_hash=sha256(
                ("consolidation draft" if slot == "draft" else f"{slot} output").encode("utf-8")
            ).hexdigest(),
            redacted_output="consolidation draft" if slot == "draft" else f"{slot} output",
        )
        for slot in CONSOLIDATION_ACTIVITY_SLOTS
    )
    draft = ConsolidationDraft(
        run_id=job.run_id,
        tenant_id=job.tenant_id,
        project_id=job.project_id,
        plan_digest=job.plan_digest,
        snapshot_id=snapshot.snapshot_id,
        markdown=activities[2].redacted_output,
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
    """Huey-style immediate Worker result without giving the test a Curator seam."""

    before_result: Callable[[ConsolidationJob], Awaitable[None]] | None = None
    dispatches: list[ConsolidationJob] = field(default_factory=list)

    async def is_enabled(self, *, tenant_id: str, project_id: str) -> bool:
        return (tenant_id, project_id) == ("tenant-a", "platform")

    async def dispatch(self, *, tenant_id: str, project_id: str, job: ConsolidationJob) -> WorkerDispatchReceipt:
        assert (tenant_id, project_id) == ("tenant-a", "platform")
        self.dispatches.append(job)
        if self.before_result is not None:
            await self.before_result(job)
        return WorkerDispatchReceipt(
            workflow_id=f"tenant-a:platform:ConsolidationWorkflow-{job.run_id}",
            worker_run_id=f"huey-{job.run_id}",
            immediate_result=_draft_ready(job),
        )

    async def get_task_status(self, **_: object) -> ConsolidationWorkerResult | None:
        raise AssertionError("an immediate Huey result must not be polled")


@pytest.fixture
def worker_engine(request: pytest.FixtureRequest) -> BaseTaskEngine:
    """Inject the real Huey PATH L engine only for its explicit transport proof."""
    if getattr(request, "param", None) == "huey":
        from contextunity.worker.engines.huey_engine import HueyEngine

        return HueyEngine()
    return _ConsolidationRecordingWorkerEngine()


@pytest.fixture
def worker_service_config(request: pytest.FixtureRequest) -> Generator[WorkerConfig, None, None]:
    """Enable precisely the Worker C0 gate admitted by the Brain test."""
    worker_enabled = request.param if hasattr(request, "param") else True
    config = WorkerConfig(
        local_mode=True,
        worker_tenants="tenant-a",
        redis=RedisConfig(enabled=False),
        security=SharedSecurityConfig(platform_secret="engram-curation-inproc-secret"),
        consolidation_cycle=ConsolidationCycleConfig(enabled=worker_enabled),
    )
    set_worker_config(config)
    try:
        yield config
    finally:
        reset_worker_config()


def _request() -> ConsolidationRequest:
    """Build a valid request whose empty evidence set is a no-change case."""
    return ConsolidationRequest(operation_id=uuid4(), scope=SearchScope(mode="tenant"))


def _trigger_consolidation_cli(
    *,
    input_path: Path,
    host: str,
    token: str,
):
    """Invoke the public CLI outside the asyncio loop that owns the local servers."""
    from contextunity.cli.main import app

    return CliRunner().invoke(
        app,
        [
            "brain",
            "consolidate",
            "trigger",
            "--input",
            str(input_path),
            "--url",
            host,
            "--token",
            token,
            "--json",
        ],
        terminal_width=1000,
    )


def _seed_owner_terminal_trace(store: SqliteBrainStore) -> UUID:
    """Create one persisted terminal source to exercise the public dispatch path."""
    trace_id = uuid4()
    with store.get_sqlite_connection() as db:
        db.execute(
            """
            INSERT INTO execution_traces (
                id, tenant_id, agent_id, user_id, metadata, graph_run_id,
                payload_digest, terminal_status, final_verdict
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                str(trace_id),
                "tenant-a",
                "consolidation-inproc-test",
                "user-a",
                json.dumps({"project_id": "platform"}),
                str(uuid4()),
                "a" * 64,
                "succeeded",
                "{}",
            ),
        )
    return trace_id


async def _seed_active_cell(store: SqliteBrainStore) -> tuple[UUID, UUID]:
    """Create a current owner source and return its exact Cell/revision pins."""
    created = await store.apply_cell_source_command(
        command=CellSourceCommand(
            operation_id=uuid4(),
            subject=CellSourceSubject(tenant_id="tenant-a", user_id="user-a"),
            expected_revision_id=None,
            source=KnowledgeSourceRef(source_key="consolidation-inproc-cell"),
            scope_path="project.consolidation",
            visibility="user",
            normalization_profile=NormalizationProfile(profile_id="knowledge", profile_version="1.0.0"),
            records=(
                CellSourceRecord(
                    record_key="current",
                    search_text="current owner-managed source",
                    presentation=KnowledgePresentation(filename="consolidation.md"),
                ),
            ),
        ),
        producer_source_type="manual",
    )
    with store.get_sqlite_connection() as db:
        row = db.execute("SELECT id FROM cells WHERE source_revision_id = ?", (str(created.revision_id),)).fetchone()
    assert row is not None
    return UUID(row["id"]), created.revision_id


async def _replace_active_cell(store: SqliteBrainStore, revision_id: UUID) -> None:
    """Make the snapshot's Cell non-current before Brain invokes the Curator."""
    await store.apply_cell_source_command(
        command=CellSourceCommand(
            operation_id=uuid4(),
            subject=CellSourceSubject(tenant_id="tenant-a", user_id="user-a"),
            expected_revision_id=revision_id,
            source=KnowledgeSourceRef(source_key="consolidation-inproc-cell"),
            scope_path="project.consolidation",
            visibility="user",
            normalization_profile=NormalizationProfile(profile_id="knowledge", profile_version="1.0.0"),
            records=(
                CellSourceRecord(
                    record_key="replacement",
                    search_text="replacement source",
                    presentation=KnowledgePresentation(filename="replacement.md"),
                ),
            ),
        ),
        producer_source_type="manual",
    )


@pytest.mark.asyncio
async def test_start_gate_off_is_durable_and_readable_through_public_sdk(tmp_path: Path) -> None:
    """The Brain gate records a terminal run without a Worker or Curator effect."""
    config = make_engram_config()
    config.consolidation = ConsolidationConfig(enabled=False)
    set_core_config(config)
    try:
        store = SqliteBrainStore(db_path=str(tmp_path / "gate-off.sqlite3"), vector_dim=8)
        request = _request()
        async with brain_server(brain_service(store), config) as host:
            async with brain_client(
                host, Permissions.BRAIN_WRITE, Permissions.ADMIN_WRITE, Permissions.BRAIN_READ
            ) as client:
                started = await client.start_consolidation(request)
                replayed = await client.start_consolidation(request)
                explanation = await client.get_consolidation_run(started.run_id)
                with pytest.raises(PlatformServiceError, match="conflicts with its original request"):
                    await client.start_consolidation(
                        ConsolidationRequest(
                            operation_id=request.operation_id,
                            scope=request.scope,
                            evidence_window=ConsolidationEvidenceWindow(max_candidates=1),
                        )
                    )

        assert started == replayed
        assert started.status == "gate_off"
        assert started.reason == "brain_gate_off"
        assert started.worker_workflow_id is None
        assert explanation is not None
        assert explanation.run == started
        assert explanation.next_action == "none"
        stored = await store.get_consolidation_run(
            tenant_id="tenant-a",
            user_id="user-a",
            project_id="platform",
            run_id=started.run_id,
        )
        assert stored is not None
        assert stored.run == started
    finally:
        reset_core_config()


@pytest.mark.asyncio
async def test_no_evidence_is_terminal_and_get_has_no_curation_side_effect(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    """Get is an owner-scoped read, and no-change never manufactures an Engram."""
    config = make_engram_config()
    config.consolidation = ConsolidationConfig(enabled=True)
    set_core_config(config)
    try:
        store = SqliteBrainStore(db_path=str(tmp_path / "no-evidence.sqlite3"), vector_dim=8)
        service = BrainService(
            storage=store,
            embedder=DeterministicEmbedder(),
            consolidation_worker=_EnabledNoDispatchWorker(),
        )

        async def unexpected_curation(**_: object) -> object:
            raise AssertionError("consolidation no-change must not invoke the Curator")

        monkeypatch.setattr(service.engram_curator, "curate_engram_candidate", unexpected_curation)
        monkeypatch.setattr(service.engram_curator, "curate_engram_candidate_with_outcome", unexpected_curation)
        request = _request()
        async with brain_server(service, config) as host:
            async with brain_client(
                host, Permissions.BRAIN_WRITE, Permissions.ADMIN_WRITE, Permissions.BRAIN_READ
            ) as owner:
                started = await owner.start_consolidation(request)
                explanation = await owner.get_consolidation_run(started.run_id)
            async with brain_client(host, Permissions.BRAIN_READ, user_id="other-user") as other:
                foreign_read = await other.get_consolidation_run(started.run_id)

        assert started.status == "no_change"
        assert started.reason == "no_evidence"
        assert started.engram is None
        assert explanation is not None
        assert explanation.run == started
        assert explanation.next_action == "none"
        assert foreign_read is None
    finally:
        reset_core_config()


@pytest.mark.asyncio
async def test_dual_gate_starts_real_worker_rpc_with_stable_brain_run_identity(
    tmp_path: Path,
    worker_grpc_addr: str,
    worker_engine: _ConsolidationRecordingWorkerEngine,
) -> None:
    """Both C0 gates use a project-bound Worker RPC, never a Curator credential."""
    config = make_engram_config()
    config.consolidation = ConsolidationConfig(enabled=True)
    config.worker_url = worker_grpc_addr
    set_core_config(config)
    set_signing_backend(HmacBackend("platform", "engram-curation-inproc-secret"))
    try:
        store = SqliteBrainStore(db_path=str(tmp_path / "worker-dispatch.sqlite3"), vector_dim=8)
        trace_id = _seed_owner_terminal_trace(store)
        request = ConsolidationRequest(
            operation_id=uuid4(),
            scope=SearchScope(mode="tenant"),
            evidence_refs=(EngramEvidenceUuidRef(kind="execution_trace", id=trace_id),),
        )
        async with brain_server(brain_service(store), config) as host:
            async with brain_client(
                host, Permissions.BRAIN_WRITE, Permissions.ADMIN_WRITE, Permissions.BRAIN_READ
            ) as client:
                run = await client.start_consolidation(request)

        assert run.status == "running"
        assert run.worker_workflow_id == "worker-consolidation"
        assert run.worker_run_id == "worker-run"
        assert len(worker_engine.started) == 1
        workflow_type, tenant_id, args, workflow_identity = worker_engine.started[0]
        assert (workflow_type, tenant_id, workflow_identity) == (
            "ConsolidationWorkflow",
            "tenant-a",
            str(run.run_id),
        )
        assert len(args) == 1
        job = ConsolidationJob.model_validate(args[0])
        assert job.run_id == run.run_id
        assert (job.tenant_id, job.project_id, job.request, job.plan_digest) == (
            "tenant-a",
            "platform",
            request,
            request.canonical_digest(),
        )
        assert job.snapshot is not None
        snapshot = job.snapshot
        assert snapshot.snapshot_id == snapshot.run_id == run.run_id
        assert (snapshot.tenant_id, snapshot.project_id, snapshot.request_digest) == (
            "tenant-a",
            "platform",
            request.canonical_digest(),
        )
        assert snapshot.expected_slots == ("grouping", "support_contradiction", "draft", "quality")
        assert len(snapshot.entries) == 1
        entry = snapshot.entries[0]
        assert entry.evidence_ref.model_dump(mode="json") == {
            "kind": "execution_trace",
            "id": str(trace_id),
        }
        assert entry.redacted_analysis == "execution_trace: terminal status succeeded."
        assert len(entry.source_hash) == len(entry.content_hash) == 64
    finally:
        reset_signing_backend()
        reset_core_config()


@pytest.mark.asyncio
async def test_consolidation_requires_both_writes_and_run_reads_need_only_read(
    tmp_path: Path, worker_grpc_addr: str, worker_engine: _ConsolidationRecordingWorkerEngine
) -> None:
    """Reject partial write authority before dispatch and leave run reads without effects."""
    config = make_engram_config()
    config.consolidation = ConsolidationConfig(enabled=True)
    config.worker_url = worker_grpc_addr
    set_core_config(config)
    set_signing_backend(HmacBackend("platform", "engram-curation-inproc-secret"))
    try:
        store = SqliteBrainStore(db_path=str(tmp_path / "consolidation-authority.sqlite3"), vector_dim=8)
        trace_id = _seed_owner_terminal_trace(store)
        request = ConsolidationRequest(
            operation_id=uuid4(),
            scope=SearchScope(mode="tenant"),
            evidence_refs=(EngramEvidenceUuidRef(kind="execution_trace", id=trace_id),),
        )
        async with brain_server(brain_service(store), config) as host:
            for permission in (Permissions.BRAIN_WRITE, Permissions.ADMIN_WRITE, Permissions.BRAIN_READ):
                async with brain_client(host, permission) as denied:
                    with pytest.raises(PlatformServiceError):
                        await denied.start_consolidation(request)
            assert worker_engine.started == []
            with store.get_sqlite_connection() as db:
                assert db.execute("SELECT COUNT(*) FROM consolidation_runs").fetchone()[0] == 0
            async with brain_client(host, Permissions.BRAIN_WRITE, Permissions.ADMIN_WRITE) as writer:
                started = await writer.start_consolidation(request)
            async with brain_client(host, Permissions.ADMIN_READ) as denied_reader:
                with pytest.raises(PlatformServiceError):
                    await denied_reader.get_consolidation_run(started.run_id)
            async with brain_client(host, Permissions.BRAIN_READ) as reader:
                first = await reader.get_consolidation_run(started.run_id)
                second = await reader.get_consolidation_run(started.run_id)
        assert first is not None
        assert first == second
        assert first.run == started
        assert len(worker_engine.started) == 1
        with store.get_sqlite_connection() as db:
            assert db.execute("SELECT COUNT(*) FROM consolidation_runs").fetchone()[0] == 1
    finally:
        reset_signing_backend()
        reset_core_config()


@pytest.mark.asyncio
async def test_immediate_huey_draft_curates_one_active_engram_through_public_brain_transport(
    tmp_path: Path,
) -> None:
    """Brain, not the immediate Worker result, creates the active Engram."""
    config = make_engram_config()
    config.consolidation = ConsolidationConfig(enabled=True)
    set_core_config(config)
    try:
        store = SqliteBrainStore(db_path=str(tmp_path / "immediate-draft.sqlite3"), vector_dim=8)
        cell_id, _ = await _seed_active_cell(store)
        worker = _ImmediateDraftWorker()
        service = BrainService(
            storage=store,
            embedder=DeterministicEmbedder(),
            consolidation_worker=worker,
        )
        request = ConsolidationRequest(
            operation_id=uuid4(),
            scope=SearchScope(mode="exact", path="project.consolidation"),
            evidence_refs=(EngramEvidenceUuidRef(kind="brain_cell", id=cell_id),),
        )
        async with brain_server(service, config) as host:
            async with brain_client(
                host, Permissions.BRAIN_WRITE, Permissions.ADMIN_WRITE, Permissions.BRAIN_READ
            ) as client:
                run = await client.start_consolidation(request)
                replayed = await client.start_consolidation(request)
                assert run.engram is not None
                active = await client.get_engram(engram_id=str(run.engram.engram_id), scope=request.scope)

        assert (run.status, run.reason) == ("committed", None)
        assert replayed == run
        assert active is not None
        assert active.materialization_state.value == "active"
        assert active.linked_cell_ids == (cell_id,)
        assert active.evidence_refs == request.evidence_refs
        assert worker.dispatches and len(worker.dispatches) == 1
        assert run.lifecycle is not None
        assert all(activity.state == "completed" for activity in run.lifecycle.activities)
        assert run.lifecycle.curation is not None
        assert run.lifecycle.curation.states == ("started", "written")
    finally:
        reset_core_config()


@pytest.mark.asyncio
async def test_immediate_draft_with_stale_cell_is_review_required_without_engram_write(
    tmp_path: Path,
) -> None:
    """Curator re-resolves after Worker completion and rejects a stale source pin."""
    config = make_engram_config()
    config.consolidation = ConsolidationConfig(enabled=True)
    set_core_config(config)
    try:
        store = SqliteBrainStore(db_path=str(tmp_path / "stale-draft.sqlite3"), vector_dim=8)
        cell_id, revision_id = await _seed_active_cell(store)

        async def replace_before_result(_: ConsolidationJob) -> None:
            await _replace_active_cell(store, revision_id)

        worker = _ImmediateDraftWorker(before_result=replace_before_result)
        request = ConsolidationRequest(
            operation_id=uuid4(),
            scope=SearchScope(mode="exact", path="project.consolidation"),
            evidence_refs=(EngramEvidenceUuidRef(kind="brain_cell", id=cell_id),),
        )
        service = BrainService(
            storage=store,
            embedder=DeterministicEmbedder(),
            consolidation_worker=worker,
        )
        async with brain_server(service, config) as host:
            async with brain_client(host, Permissions.BRAIN_WRITE, Permissions.ADMIN_WRITE) as client:
                run = await client.start_consolidation(request)

        assert (run.status, run.reason, run.engram) == ("review_required", "curation_rejected", None)
        assert len(worker.dispatches) == 1
        assert run.lifecycle is not None
        assert all(activity.state == "completed" for activity in run.lifecycle.activities)
        assert run.lifecycle.curation is not None
        assert run.lifecycle.curation.states == ("started", "review_required")
    finally:
        reset_core_config()


@pytest.mark.asyncio
async def test_immediate_draft_without_a_cell_anchor_never_invokes_curator(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    """A valid non-Cell snapshot cannot manufacture linked cells for curation."""
    config = make_engram_config()
    config.consolidation = ConsolidationConfig(enabled=True)
    set_core_config(config)
    try:
        store = SqliteBrainStore(db_path=str(tmp_path / "no-cell-anchor.sqlite3"), vector_dim=8)
        trace_id = _seed_owner_terminal_trace(store)
        worker = _ImmediateDraftWorker()
        service = BrainService(
            storage=store,
            embedder=DeterministicEmbedder(),
            consolidation_worker=worker,
        )

        async def unexpected_curation(**_: object) -> object:
            raise AssertionError("a draft without a BrainCell anchor must not reach Curator")

        monkeypatch.setattr(service.engram_curator, "curate_engram_candidate_with_outcome", unexpected_curation)
        request = ConsolidationRequest(
            operation_id=uuid4(),
            scope=SearchScope(mode="tenant"),
            evidence_refs=(EngramEvidenceUuidRef(kind="execution_trace", id=trace_id),),
        )
        async with brain_server(service, config) as host:
            async with brain_client(host, Permissions.BRAIN_WRITE, Permissions.ADMIN_WRITE) as client:
                run = await client.start_consolidation(request)

        assert (run.status, run.reason, run.engram) == ("no_change", "no_cell_anchor", None)
        assert len(worker.dispatches) == 1
    finally:
        reset_core_config()


@pytest.mark.parametrize("worker_engine", ["huey"], indirect=True)
@pytest.mark.asyncio
async def test_cli_huey_retries_the_shared_activity_then_records_one_redacted_terminal_failure(
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
    worker_service_config: WorkerConfig,
    worker_grpc_addr: str,
) -> None:
    """PATH L retries only its shared body; an exhausted fault fails Brain's activity and creates no Engram."""
    from contextunity.worker.jobs import consolidation_runtime

    config = make_engram_config()
    config.consolidation = ConsolidationConfig(enabled=True)
    config.udb.enabled = True
    config.worker_url = worker_grpc_addr
    set_core_config(config)
    set_signing_backend(HmacBackend("platform", "engram-curation-inproc-secret"))
    original_compile = consolidation_runtime.compile_consolidation_draft
    transient_attempts = 0
    persistent_attempts = 0

    def fail_once_then_compile(job: ConsolidationJob) -> ConsolidationDraft:
        nonlocal transient_attempts
        transient_attempts += 1
        if transient_attempts == 1:
            raise RuntimeError("path-l-transient-test-fault")
        return original_compile(job)

    def always_fail_compile(_: ConsolidationJob) -> ConsolidationDraft:
        nonlocal persistent_attempts
        persistent_attempts += 1
        raise RuntimeError("path-l-persistent-test-fault")

    try:
        store = SqliteBrainStore(db_path=str(tmp_path / "path-l-failure.sqlite3"), vector_dim=8)
        trace_id = _seed_owner_terminal_trace(store)
        token = serialized_test_token(Permissions.BRAIN_WRITE, Permissions.ADMIN_WRITE, Permissions.BRAIN_READ)
        transient_request = ConsolidationRequest(
            operation_id=uuid4(),
            scope=SearchScope(mode="tenant"),
            evidence_refs=(EngramEvidenceUuidRef(kind="execution_trace", id=trace_id),),
        )
        transient_path = tmp_path / "transient-consolidation.json"
        transient_path.write_text(transient_request.model_dump_json(), encoding="utf-8")
        persistent_request = ConsolidationRequest(
            operation_id=uuid4(),
            scope=SearchScope(mode="tenant"),
            evidence_refs=(EngramEvidenceUuidRef(kind="execution_trace", id=trace_id),),
        )
        persistent_path = tmp_path / "persistent-consolidation.json"
        persistent_path.write_text(persistent_request.model_dump_json(), encoding="utf-8")

        async with brain_server(brain_service(store), config) as host:
            monkeypatch.setattr(consolidation_runtime, "compile_consolidation_draft", fail_once_then_compile)
            transient = await asyncio.to_thread(
                _trigger_consolidation_cli,
                input_path=transient_path,
                host=host,
                token=token,
            )
            monkeypatch.setattr(consolidation_runtime, "compile_consolidation_draft", always_fail_compile)
            persistent_started = await asyncio.to_thread(
                _trigger_consolidation_cli,
                input_path=persistent_path,
                host=host,
                token=token,
            )
            persistent_failed = await asyncio.to_thread(
                _trigger_consolidation_cli,
                input_path=persistent_path,
                host=host,
                token=token,
            )

        transient_run = ConsolidationRun.model_validate(json.loads(transient.output))
        started_run = ConsolidationRun.model_validate(json.loads(persistent_started.output))
        failed_run = ConsolidationRun.model_validate(json.loads(persistent_failed.output))
        with store.get_sqlite_connection() as db:
            engram_count = db.execute("SELECT COUNT(*) FROM engrams").fetchone()[0]
            case_count = db.execute("SELECT COUNT(*) FROM debug_cases WHERE tenant_id = ?", ("tenant-a",)).fetchone()[0]

        assert transient.exit_code == 0, transient.output
        assert (transient_run.status, transient_run.reason, transient_run.engram) == (
            "no_change",
            "no_cell_anchor",
            None,
        )
        assert transient_attempts == 2
        assert transient_attempts <= worker_service_config.consolidation_cycle.max_activity_attempts
        assert transient_run.lifecycle is not None
        assert all(activity.state == "completed" for activity in transient_run.lifecycle.activities)
        assert persistent_started.exit_code == 0, persistent_started.output
        assert persistent_started.output != ""
        assert (started_run.status, started_run.reason) == ("running", None)
        assert persistent_attempts == worker_service_config.consolidation_cycle.max_activity_attempts
        assert persistent_failed.exit_code == 0, persistent_failed.output
        assert (failed_run.status, failed_run.reason, failed_run.engram, failed_run.awaiting_resume) == (
            "failed",
            "worker_execution_failed",
            None,
            False,
        )
        assert failed_run.run_id == started_run.run_id
        assert failed_run.udb_case_id is not None
        assert started_run.lifecycle is not None
        assert failed_run.lifecycle is not None
        assert failed_run.lifecycle.is_successor_of(started_run.lifecycle)
        assert {activity.states for activity in failed_run.lifecycle.activities} == {("planned", "started", "failed")}
        assert {activity.failure for activity in failed_run.lifecycle.activities} == {"execution_failed"}
        assert {activity.udb_case_id for activity in failed_run.lifecycle.activities} == {failed_run.udb_case_id}
        assert engram_count == 0
        assert case_count == 1
        assert "path-l-persistent-test-fault" not in persistent_started.output + persistent_failed.output
        assert "path-l-persistent-test-fault" not in failed_run.model_dump_json()
    finally:
        reset_signing_backend()
        reset_core_config()


@pytest.mark.parametrize("worker_service_config", [False], indirect=True)
@pytest.mark.asyncio
async def test_worker_gate_off_precedes_empty_evidence_over_real_inproc_worker_boundary(
    tmp_path: Path,
    worker_grpc_addr: str,
    worker_engine: _ConsolidationRecordingWorkerEngine,
) -> None:
    """L1 remains terminal gate-off even when Brain would otherwise see no change."""
    config = make_engram_config()
    config.consolidation = ConsolidationConfig(enabled=True)
    config.worker_url = worker_grpc_addr
    set_core_config(config)
    set_signing_backend(HmacBackend("platform", "engram-curation-inproc-secret"))
    try:
        store = SqliteBrainStore(db_path=str(tmp_path / "worker-gate-off.sqlite3"), vector_dim=8)
        request = ConsolidationRequest(operation_id=uuid4(), scope=SearchScope(mode="tenant"))
        async with brain_server(brain_service(store), config) as host:
            async with brain_client(
                host, Permissions.BRAIN_WRITE, Permissions.ADMIN_WRITE, Permissions.BRAIN_READ
            ) as client:
                run = await client.start_consolidation(request)

        assert (run.status, run.reason) == ("gate_off", "worker_gate_off")
        assert run.worker_workflow_id is None
        assert worker_engine.started == []
    finally:
        reset_signing_backend()
        reset_core_config()
