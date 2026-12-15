"""Public Router Engram consolidation persistence and timer-scope contracts."""

from __future__ import annotations

import logging
from uuid import UUID, uuid4

import pytest
from contextunity.core.engram_audience import ProjectEngramAudience, TenantEngramAudience
from contextunity.core.engram_operations import EngramOperationReceipt
from contextunity.core.sdk.payload import get_str
from contextunity.router.core.config import RouterConfig
from contextunity.router.cortex.consolidation.models import EngramConsolidationRequest, EngramOperationRef
from contextunity.router.cortex.consolidation.service import ConsolidationTarget, ConsolidationTimer
from contextunity.router.service.dispatcher_service import DispatcherService
from contextunity.router.service.server import start_consolidation_timer_if_enabled

from tests.integration_inproc.router.engram._support import (
    PROJECT_ID,
    TENANT_ID,
    BrainStub,
    ReceiptInput,
    enable_consolidation,
    engram_harness,
    engram_token,
    make_receipt,
    make_service,
    project_request,
    registered_engram_projects,
)

pytestmark = [pytest.mark.integration, pytest.mark.inproc]

_COMPLETED_LOG = "Router Engram consolidation completed operation_id=%s status=%s"
_FAILED_LOG = "Router Engram consolidation failed operation_id=%s"


class _RejectFirstTenantProducer:
    """Runner double failing the first tenant-audience producer attempt."""

    def __init__(self) -> None:
        self.calls: list[tuple[EngramConsolidationRequest, str]] = []
        self.tenant_attempts = 0

    async def run(
        self,
        request: EngramConsolidationRequest,
        *,
        initiator_user_id: str | None,
        producer_project_id: str,
    ) -> EngramOperationReceipt:
        _ = initiator_user_id
        self.calls.append((request, producer_project_id))
        if isinstance(request.audience, TenantEngramAudience):
            self.tenant_attempts += 1
            if self.tenant_attempts == 1:
                raise RuntimeError("tenant authority rejected producer")
        return make_receipt(ReceiptInput(request.operation_id, request.audience, "d" * 64), "no_change")


class _ForeignThenRejectedRunner:
    """Runner double returning a mismatched receipt first, then a rejected receipt."""

    def __init__(self, *, audience: ProjectEngramAudience, mismatch: str) -> None:
        self._audience = audience
        self._mismatch = mismatch
        self.operation_ids: list[UUID] = []

    async def run(
        self,
        request: EngramConsolidationRequest,
        *,
        initiator_user_id: str | None,
        producer_project_id: str,
    ) -> EngramOperationReceipt:
        _ = initiator_user_id, producer_project_id
        self.operation_ids.append(request.operation_id)
        if len(self.operation_ids) == 1:
            foreign_id = uuid4() if self._mismatch == "operation_id" else request.operation_id
            foreign_audience = (
                ProjectEngramAudience(kind="project", tenant_id=TENANT_ID, project_id="foreign-project")
                if self._mismatch == "audience"
                else self._audience
            )
            return make_receipt(ReceiptInput(foreign_id, foreign_audience, "d" * 64), "no_change")
        return make_receipt(
            ReceiptInput(request.operation_id, self._audience, "d" * 64),
            "rejected",
            failure_code="invalid_output",
        )


async def test_status_and_explain_read_from_brain(
    router_permission_config: RouterConfig,
) -> None:
    config = enable_consolidation(router_permission_config)
    brain = BrainStub(has_source=False)
    request = project_request()
    assert isinstance(request.audience, ProjectEngramAudience)
    brain.receipt = make_receipt(ReceiptInput(request.operation_id, request.audience, "d" * 64), "no_change")
    reference = EngramOperationRef(kind="operation", operation_id=request.operation_id, audience=request.audience)
    ref_payload = reference.model_dump(mode="json")
    async with engram_harness(config, make_service(config, brain)) as harness:
        reader = engram_token(harness, "router:engram:read")
        status = await harness.invoke_engram_rpc("GetEngramConsolidationStatus", ref_payload, token=reader)
        explain = await harness.invoke_engram_rpc("ExplainEngramConsolidation", ref_payload, token=reader)
    assert status.status == explain.status == "no_change"
    assert brain.receipt_calls == 2


def test_disabled_gate_does_not_construct_consolidation_timer(
    router_permission_config: RouterConfig,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    dispatcher = DispatcherService(engram_consolidation=make_service(router_permission_config))

    def unexpected_timer() -> ConsolidationTimer:
        pytest.fail("disabled consolidation must not construct a timer")

    monkeypatch.setattr(dispatcher, "consolidation_timer", unexpected_timer)
    timer, task = start_consolidation_timer_if_enabled(dispatcher, enabled=False)
    assert timer is task is None


async def test_timer_covers_registered_projects_and_retries_each_tenant_once(
    router_permission_config: RouterConfig,
    caplog: pytest.LogCaptureFixture,
) -> None:
    config = enable_consolidation(router_permission_config)
    config.memory.engram_consolidation = config.memory.engram_consolidation.model_copy(
        update={"max_targets_per_tick": 20}
    )
    service = make_service(config)
    dispatcher = DispatcherService(engram_consolidation=service)
    project_ids = tuple(f"engram-project-{uuid4().hex}" for _ in range(3))
    async with registered_engram_projects(config, service, dispatcher, project_ids) as registered:
        assert all(get_str(item, "status") == "ok" for item in registered)
    targets = dispatcher.active_engram_scopes()
    tenant_targets = [t for t in targets if isinstance(t.audience, TenantEngramAudience)]
    assert sum(isinstance(t.audience, ProjectEngramAudience) for t in targets) == len(tenant_targets) == 3
    assert {t.producer_project_id for t in tenant_targets} == set(project_ids)
    runner = _RejectFirstTenantProducer()
    timer = ConsolidationTimer(runner, dispatcher.active_engram_scopes, service.settings)
    with caplog.at_level(logging.INFO, logger="contextunity.router.cortex.consolidation.service"):
        await timer.run_once()
    project_calls = [(req, prod) for req, prod in runner.calls if isinstance(req.audience, ProjectEngramAudience)]
    tenant_calls = [(req, prod) for req, prod in runner.calls if isinstance(req.audience, TenantEngramAudience)]
    assert len(project_calls) == 3 and len(tenant_calls) == 2
    assert tenant_calls[0][0].operation_id == tenant_calls[1][0].operation_id
    assert tenant_calls[0][0].audience == tenant_calls[1][0].audience
    assert tenant_calls[0][1] != tenant_calls[1][1]
    completed = [r for r in caplog.records if r.msg == _COMPLETED_LOG]
    failed = [r for r in caplog.records if r.msg == _FAILED_LOG]
    assert len(completed) == 4 and len(failed) == 1
    assert {vars(r)["operation_id"] for r in completed} == {str(req.operation_id) for req, _ in runner.calls}
    assert all(vars(r)["receipt_status"] == "no_change" for r in completed)
    assert vars(failed[0])["operation_id"] == str(tenant_calls[0][0].operation_id)
    assert vars(failed[0])["failure_type"] == "RuntimeError"
    assert "tenant authority rejected producer" not in caplog.text


@pytest.mark.parametrize("mismatch", ("operation_id", "audience"))
async def test_timer_rejects_foreign_receipt_before_emitting_completion_telemetry(
    router_permission_config: RouterConfig,
    caplog: pytest.LogCaptureFixture,
    mismatch: str,
) -> None:
    config = enable_consolidation(router_permission_config)
    audience = ProjectEngramAudience(kind="project", tenant_id=TENANT_ID, project_id=PROJECT_ID)
    runner = _ForeignThenRejectedRunner(audience=audience, mismatch=mismatch)
    timer = ConsolidationTimer(
        runner,
        lambda: (ConsolidationTarget(audience=audience, producer_project_id=PROJECT_ID),),
        lambda: config.memory.engram_consolidation,
    )
    with caplog.at_level(logging.INFO, logger="contextunity.router.cortex.consolidation.service"):
        await timer.run_once()
        await timer.run_once()
    assert runner.operation_ids[0] == runner.operation_ids[1]
    failed = [r for r in caplog.records if r.msg == _FAILED_LOG]
    completed = [r for r in caplog.records if r.msg == _COMPLETED_LOG]
    assert len(failed) == len(completed) == 1
    assert vars(failed[0])["operation_id"] == str(runner.operation_ids[0])
    assert vars(failed[0])["failure_type"] == "PlatformServiceError"
    assert vars(completed[0])["operation_id"] == str(runner.operation_ids[0])
    assert vars(completed[0])["receipt_status"] == "rejected"
    assert completed[0].levelno == logging.WARNING
