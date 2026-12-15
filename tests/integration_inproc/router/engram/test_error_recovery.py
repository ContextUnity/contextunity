"""Public Router Engram consolidation error-recovery and shutdown contracts."""

from __future__ import annotations

import asyncio
from unittest.mock import AsyncMock

import grpc
import pytest
from contextunity.core.engram_operations import (
    EngramOperationReceipt,
    FinalizeEngramConsolidationRequest,
    FinishEngramConsolidation,
    GetEngramOperationReceiptRequest,
)
from contextunity.core.exceptions import PlatformServiceError
from contextunity.router.core.config import RouterConfig
from contextunity.router.cortex.compiler.platform_tools.brain.transport_pool import BrainTransportPool
from contextunity.router.modules.models.types import ModelBudgetExceededError, ModelRequest
from contextunity.router.service.server import close_brain_transport_after_consolidation

from tests.integration_inproc.router.engram._support import (
    VALID_OUTPUT,
    BrainStub,
    RetryBrainStub,
    enable_consolidation,
    engram_harness,
    is_exception_group,
    make_service,
    make_timer,
    project_request,
    run_consolidation_rpc,
    run_runner,
)

pytestmark = [pytest.mark.integration, pytest.mark.inproc]


class _UnavailableReceiptBrain(BrainStub):
    async def get_engram_operation_receipt(
        self,
        request: GetEngramOperationReceiptRequest,
    ) -> EngramOperationReceipt:
        _ = request
        self.receipt_calls += 1
        raise PlatformServiceError("Brain receipt read failed", upstream_error_code="BRAIN_STORAGE_UNAVAILABLE")


class _UnavailableCommitBrain(BrainStub):
    async def finalize_engram_consolidation(
        self,
        request: FinalizeEngramConsolidationRequest,
    ) -> EngramOperationReceipt:
        if request.action == "commit":
            self.finalization_requests.append(request)
            self.commit_calls += 1
            raise PlatformServiceError("Brain commit transport failed", code="UNAVAILABLE")
        return await super().finalize_engram_consolidation(request)


class _UnavailableFinishBrain(BrainStub):
    async def finalize_engram_consolidation(
        self,
        request: FinalizeEngramConsolidationRequest,
    ) -> EngramOperationReceipt:
        self.finalization_requests.append(request)
        raise LookupError("Brain finish unavailable")


async def test_unrelated_receipt_read_failure_stops_before_source_selection(
    router_permission_config: RouterConfig,
) -> None:
    config = enable_consolidation(router_permission_config)
    brain = _UnavailableReceiptBrain(has_source=False)
    async with engram_harness(config, make_service(config, brain)) as harness:
        with pytest.raises(grpc.aio.AioRpcError):
            await run_consolidation_rpc(harness, project_request())
    assert brain.receipt_calls == 1
    assert brain.selection_calls == 0
    assert brain.record_calls == 0


async def test_generation_failure_is_terminal_and_operation_replay_does_not_regenerate(
    router_permission_config: RouterConfig,
) -> None:
    config = enable_consolidation(router_permission_config)
    brain = BrainStub(has_source=True, source_content="A useful source fact")

    async def fail_generation(_: RouterConfig, __: ModelRequest) -> str:
        brain.generation_calls += 1
        raise RuntimeError("provider response must not escape into receipt metadata")

    service = make_service(config, brain, generate=fail_generation)
    request = project_request()
    first = await run_runner(service, request)
    replay = await run_runner(service, request)
    assert first.status == replay.status == "retryable_failure"
    assert first.failure_code == replay.failure_code == "provider_failed"
    assert brain.generation_calls == brain.selection_calls == brain.record_calls == 1
    assert len(brain.finalization_requests) == 1
    assert brain.commit_calls == 0


async def test_model_cost_budget_exceeded_is_rejected_without_commit(
    router_permission_config: RouterConfig,
) -> None:
    config = enable_consolidation(router_permission_config)
    brain = BrainStub(has_source=True, source_content="A useful source fact")

    async def exceed_budget(_: RouterConfig, __: ModelRequest) -> str:
        brain.generation_calls += 1
        raise ModelBudgetExceededError("Synthetic consolidation cost cap reached")

    receipt = await run_runner(make_service(config, brain, generate=exceed_budget), project_request())
    assert receipt.status == "rejected"
    assert receipt.failure_code == "budget_exceeded"
    assert brain.generation_calls == 1
    assert len(brain.finalization_requests) == 1
    assert brain.commit_calls == 0


@pytest.mark.parametrize(
    ("generated_output", "failure_code"),
    [
        pytest.param(
            '{"markdown":"A fact","kind":"summary","linked_cell_aliases":["c999"],'
            '"evidence_aliases":["c1"],"submitted_confidence":0.8}',
            "invalid_output",
            id="unknown-cell-alias",
        ),
        pytest.param("x" * 1025, "budget_exceeded", id="output-budget"),
    ],
)
async def test_invalid_or_oversized_model_output_is_rejected_without_commit(
    router_permission_config: RouterConfig,
    generated_output: str,
    failure_code: str,
) -> None:
    config = enable_consolidation(router_permission_config)
    config.memory.engram_consolidation = config.memory.engram_consolidation.model_copy(
        update={"max_output_bytes": 1024}
    )
    brain = BrainStub(has_source=True, source_content="A useful source fact")

    async def generate(_: RouterConfig, __: ModelRequest) -> str:
        brain.generation_calls += 1
        return generated_output

    receipt = await run_runner(make_service(config, brain, generate=generate), project_request())
    assert receipt.status == "rejected"
    assert receipt.failure_code == failure_code
    assert brain.generation_calls == 1
    assert len(brain.finalization_requests) == 1
    assert brain.commit_calls == 0


async def test_brain_commit_failure_is_terminalized_as_retryable_receipt(
    router_permission_config: RouterConfig,
) -> None:
    config = enable_consolidation(router_permission_config)
    brain = _UnavailableCommitBrain(has_source=True, source_content="A useful source fact")

    async def generate(_: RouterConfig, __: ModelRequest) -> str:
        brain.generation_calls += 1
        return VALID_OUTPUT

    receipt = await run_runner(make_service(config, brain, generate=generate), project_request())
    assert receipt.status == "retryable_failure"
    assert receipt.failure_code == "capture_unavailable"
    assert brain.generation_calls == brain.commit_calls == 1
    assert len(brain.finalization_requests) == 2


async def test_generation_failure_remains_primary_when_brain_finish_fails(
    router_permission_config: RouterConfig,
    caplog: pytest.LogCaptureFixture,
) -> None:
    config = enable_consolidation(router_permission_config)
    direct_brain = _UnavailableFinishBrain(has_source=True, source_content="A useful source fact")

    async def fail_generation(_: RouterConfig, __: ModelRequest) -> str:
        raise RuntimeError("provider failed secret=provider-token-42")

    request = project_request()
    with pytest.raises(PlatformServiceError, match="could not store") as internal:
        await run_runner(make_service(config, direct_brain, generate=fail_generation), request)
    causes = internal.value.__cause__
    assert is_exception_group(causes)
    details = repr(causes)
    assert details.index("RuntimeError('provider failed") < details.index("LookupError('Brain finish unavailable')")
    brain = _UnavailableFinishBrain(has_source=True, source_content="A useful source fact")
    async with engram_harness(config, make_service(config, brain, generate=fail_generation)) as harness:
        with pytest.raises(grpc.aio.AioRpcError) as raised:
            await run_consolidation_rpc(harness, request)
    assert raised.value.code() is grpc.StatusCode.UNAVAILABLE
    assert "provider-token-42" not in (raised.value.details() or "")
    assert "provider-token-42" not in caplog.text
    assert len(brain.finalization_requests) == 1


async def test_consolidation_timer_retries_after_brain_failure(
    router_permission_config: RouterConfig,
) -> None:
    brain = RetryBrainStub(has_source=False)
    timer = make_timer(enable_consolidation(router_permission_config), brain, project_scope=True)
    await timer.run_once()
    await timer.run_once()
    assert brain.selection_calls == 2
    assert brain.record_calls == 1
    assert len(brain.finalization_requests) == 1
    finalization = brain.finalization_requests[0]
    assert isinstance(finalization, FinishEngramConsolidation)
    assert finalization.status == "no_change"


async def test_consolidation_timer_waits_before_first_scheduled_run(
    router_permission_config: RouterConfig,
) -> None:
    config = enable_consolidation(router_permission_config)
    config.memory.engram_consolidation = config.memory.engram_consolidation.model_copy(
        update={"interval_seconds": 3600}
    )
    brain = BrainStub(has_source=False)
    timer = make_timer(config, brain, project_scope=True)
    task = asyncio.create_task(timer.run_forever())
    await asyncio.sleep(0.01)
    assert brain.selection_calls == 0
    timer.stop()
    await asyncio.wait_for(task, timeout=1)
    assert brain.selection_calls == 0


async def test_shutdown_preserves_brain_transport_when_timer_resists_cancellation(
    router_permission_config: RouterConfig,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    timer = make_timer(enable_consolidation(router_permission_config), BrainStub(has_source=False))
    pool = BrainTransportPool(
        channel_config=router_permission_config,
        configured_brain_host=router_permission_config.brain_url,
        resolved_brain_host=router_permission_config.brain_url,
    )
    begin_shutdown, close = AsyncMock(), AsyncMock()
    monkeypatch.setattr(pool, "begin_shutdown", begin_shutdown)
    monkeypatch.setattr(pool, "close", close)
    started, release = asyncio.Event(), asyncio.Event()

    async def cancellation_resistant_task() -> None:
        started.set()
        try:
            await asyncio.Event().wait()
        except asyncio.CancelledError:
            await release.wait()

    task = asyncio.create_task(cancellation_resistant_task())
    await started.wait()
    try:
        with pytest.raises(RuntimeError, match="remains active"):
            await close_brain_transport_after_consolidation(timer, task, pool, timeout_seconds=0.01)
        assert not task.done()
        begin_shutdown.assert_not_awaited()
        close.assert_not_awaited()
    finally:
        release.set()
        await asyncio.wait_for(task, timeout=1)
    await close_brain_transport_after_consolidation(timer, task, pool, timeout_seconds=0.01)
    begin_shutdown.assert_awaited_once()
    close.assert_awaited_once()
