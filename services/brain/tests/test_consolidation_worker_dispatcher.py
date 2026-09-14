"""WorkerClient boundary and terminal-engine composition tests for consolidation."""

from __future__ import annotations

import json
from dataclasses import dataclass
from pathlib import Path
from uuid import UUID, uuid4

import pytest
from contextunity.core.consolidation import ConsolidationJob, ConsolidationRequest
from contextunity.core.engrams import EngramEvidenceUuidRef
from contextunity.core.permissions import Permissions
from contextunity.core.search_cells import SearchScope
from contextunity.core.tokens import ContextToken, ProjectBound
from contextunity.core.types import ContextUnitPayload

import contextunity.brain.consolidation.worker_dispatch as worker_dispatch_module
from contextunity.brain.consolidation import ConsolidationCoordinator, WorkerConsolidationDispatcher
from contextunity.brain.core.config.main import ConsolidationConfig
from contextunity.brain.core.exceptions import BrainValidationError
from contextunity.brain.engrams import EngramCurator, EngramPolicySettings
from contextunity.brain.engrams.edge_evidence_receipts import EngramVerifiedSubject
from contextunity.brain.storage.sqlite import SqliteBrainStore
from contextunity.brain.udb_application import UdbApplication
from contextunity.brain.udb_reporter import BrainUdbReporter


@dataclass
class _FakeWorkerClient:
    """Record production adapter calls without issuing network traffic."""

    token: ContextToken
    calls: list[tuple[str, object]]
    status_payload: ContextUnitPayload | None = None

    async def __aenter__(self) -> _FakeWorkerClient:
        return self

    async def __aexit__(self, *_: object) -> None:
        return None

    async def get_workflow_capability(self, *, workflow_type: str) -> ContextUnitPayload:
        self.calls.append(("capability", workflow_type))
        return {"workflow_type": workflow_type, "enabled": True}

    async def start_workflow(
        self,
        *,
        workflow_type: str,
        args: list[object],
        workflow_identity: UUID,
    ) -> ContextUnitPayload:
        self.calls.append(("dispatch", (workflow_type, args, workflow_identity)))
        return {"workflow_id": "worker-workflow", "run_id": "worker-run", "status": "started"}

    async def get_task_status(self, workflow_id: str) -> ContextUnitPayload:
        self.calls.append(("status", workflow_id))
        if self.status_payload is not None:
            return self.status_payload
        return {"workflow_id": workflow_id, "status": "running"}


def _terminal_trace_request(
    store: SqliteBrainStore, subject: EngramVerifiedSubject
) -> ConsolidationRequest:
    """Persist the smallest project-owned terminal trace accepted as evidence."""
    tenant_id, user_id, project_id = subject.row_keys()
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
                tenant_id,
                "consolidation-test",
                user_id,
                json.dumps({"project_id": project_id}),
                str(uuid4()),
                "a" * 64,
                "succeeded",
                "{}",
            ),
        )
    return ConsolidationRequest(
        operation_id=uuid4(),
        scope=SearchScope(mode="tenant"),
        evidence_refs=(EngramEvidenceUuidRef(kind="execution_trace", id=trace_id),),
    )


@pytest.mark.asyncio
async def test_worker_dispatcher_uses_separate_minimal_project_bound_tokens(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Worker receives only read or execute authority, never a Curator token."""
    clients: list[_FakeWorkerClient] = []
    status_payload: ContextUnitPayload | None = None

    def fake_client(*, host: str | None, token: ContextToken) -> _FakeWorkerClient:
        assert host == "worker.test:50052"
        client = _FakeWorkerClient(token=token, calls=[], status_payload=status_payload)
        clients.append(client)
        return client

    monkeypatch.setattr(worker_dispatch_module, "WorkerClient", fake_client)
    dispatcher = WorkerConsolidationDispatcher(host="worker.test:50052")
    request = ConsolidationRequest(operation_id=uuid4(), scope=SearchScope(mode="tenant"))
    job = ConsolidationJob(
        run_id=uuid4(),
        tenant_id="tenant-a",
        project_id="project-a",
        request=request,
        plan_digest=request.canonical_digest(),
    )

    assert await dispatcher.is_enabled(tenant_id="tenant-a", project_id="project-a") is True
    receipt = await dispatcher.dispatch(tenant_id="tenant-a", project_id="project-a", job=job)
    status = await dispatcher.get_task_status(
        tenant_id="tenant-a",
        project_id="project-a",
        workflow_id=receipt.workflow_id,
        job=job,
    )

    assert receipt.workflow_id == "worker-workflow"
    assert receipt.worker_run_id == "worker-run"
    assert status is None
    assert len(clients) == 3
    assert clients[0].token.permissions == (Permissions.WORKER_READ,)
    assert clients[1].token.permissions == (Permissions.WORKER_EXECUTE,)
    assert clients[0].token.allowed_tenants == clients[1].token.allowed_tenants == ("tenant-a",)
    assert (
        clients[0].token.project_binding
        == clients[1].token.project_binding
        == ProjectBound("project-a")
    )
    assert clients[0].calls == [("capability", "ConsolidationWorkflow")]
    assert clients[1].calls == [
        (
            "dispatch",
            (
                "ConsolidationWorkflow",
                [job.model_dump(mode="json")],
                job.run_id,
            ),
        )
    ]
    assert clients[2].token.permissions == (Permissions.WORKER_READ,)
    assert clients[2].calls == [("status", "worker-workflow")]
    status_payload = {
        "workflow_id": "worker-workflow",
        "status": "running",
        "result": {
            "run_id": str(job.run_id),
            "plan_digest": job.plan_digest,
            "status": "no_change",
            "reason": "insufficient_evidence",
        },
    }
    with pytest.raises(BrainValidationError, match="result status is invalid"):
        await dispatcher.get_task_status(
            tenant_id="tenant-a",
            project_id="project-a",
            workflow_id=receipt.workflow_id,
            job=job,
        )
    status_payload = {
        "workflow_id": receipt.workflow_id,
        "status": "no_change",
        "result": {
            "run_id": str(job.run_id),
            "plan_digest": job.plan_digest,
            "status": "no_change",
            "reason": "raw Worker stack trace: secret",
        },
    }
    with pytest.raises(BrainValidationError, match="result is invalid") as rejected:
        await dispatcher.get_task_status(
            tenant_id="tenant-a",
            project_id="project-a",
            workflow_id=receipt.workflow_id,
            job=job,
        )
    assert "secret" not in str(rejected.value)
    status_payload = {
        "workflow_id": receipt.workflow_id,
        "status": "failed",
        "error": "raw Worker failure must not cross into Brain",
    }

    failed = await dispatcher.get_task_status(
        tenant_id="tenant-a",
        project_id="project-a",
        workflow_id=receipt.workflow_id,
        job=job,
    )

    assert failed is not None
    assert (failed.run_id, failed.plan_digest, failed.status, failed.reason) == (
        job.run_id,
        job.plan_digest,
        "failed",
        "worker_execution_failed",
    )
    with pytest.raises(BrainValidationError, match="project does not match"):
        await dispatcher.dispatch(
            tenant_id="tenant-a",
            project_id="project-b",
            job=job,
        )
    with pytest.raises(BrainValidationError, match="project does not match"):
        await dispatcher.get_task_status(
            tenant_id="tenant-a",
            project_id="project-b",
            workflow_id=receipt.workflow_id,
            job=job,
        )


@pytest.mark.asyncio
@pytest.mark.parametrize("terminal_status", ("canceled", "terminated"))
async def test_terminal_worker_engine_status_closes_the_brain_run(
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
    engram_subject: EngramVerifiedSubject,
    terminal_status: str,
) -> None:
    """Raw terminal engine statuses become one redacted Brain failure and case."""
    raw_engine_detail = "engine detail must not reach Brain or UDB"
    status_payload: ContextUnitPayload = {
        "workflow_id": "worker-workflow",
        "status": terminal_status,
        "error": raw_engine_detail,
    }

    def fake_client(*, host: str | None, token: ContextToken) -> _FakeWorkerClient:
        return _FakeWorkerClient(token=token, calls=[], status_payload=status_payload)

    monkeypatch.setattr(worker_dispatch_module, "WorkerClient", fake_client)
    store = SqliteBrainStore(str(tmp_path / f"{terminal_status}-worker.sqlite3"))
    reporter = BrainUdbReporter(application=UdbApplication(storage=store, enabled=True))
    coordinator = ConsolidationCoordinator(
        storage=store,
        settings=ConsolidationConfig(enabled=True),
        worker=WorkerConsolidationDispatcher(host="worker.test:50052"),
        curator=EngramCurator(
            storage=store,
            settings=EngramPolicySettings(enabled=True, policy_version="test"),
        ),
        reporter=reporter,
    )
    request = _terminal_trace_request(store, engram_subject)

    running = await coordinator.start(subject=engram_subject, request=request)
    failed = await coordinator.start(subject=engram_subject, request=request)

    with store.get_sqlite_connection() as db:
        occurrence_count = db.execute("SELECT COUNT(*) FROM debug_case_occurrences").fetchone()[0]
    assert (running.status, failed.status, failed.reason) == (
        "running",
        "failed",
        "worker_execution_failed",
    )
    assert failed.udb_case_id is not None
    assert failed.lifecycle is not None
    assert {activity.failure for activity in failed.lifecycle.activities} == {"execution_failed"}
    assert occurrence_count == 1
    assert raw_engine_detail not in failed.model_dump_json()
