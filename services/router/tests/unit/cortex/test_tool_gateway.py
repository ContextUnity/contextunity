"""Tool Gateway receipts, bounded recorder evidence, and retry-safety contracts."""

from __future__ import annotations

from uuid import UUID, uuid4

import pytest

from contextunity.router.cortex.tool_gateway import ToolEffectPolicy, ToolInvocationGateway
from contextunity.router.modules.observability.run_evidence import (
    MAX_EVIDENCE_REFS,
    CorrelationContext,
    EvidenceHash,
    ExecutionIdentity,
    FaultRef,
)
from contextunity.router.modules.observability.run_recorder import InMemoryRunRecorder
from contextunity.router.modules.observability.tool_effects import (
    ToolAdapterOutcome,
    ToolAdapterTerminalError,
    ToolAdapterTerminalEvidence,
    ToolEffectReceipt,
)


class _Recorder:
    def __init__(self) -> None:
        self.started: list[tuple[UUID, str]] = []
        self.ended: list[tuple[UUID, str]] = []
        self.receipts: list[ToolEffectReceipt] = []
        self.faults: list[FaultRef] = []

    def record_tool_start(
        self,
        attempt_id: UUID,
        *,
        tool_name: str,
        parent_attempt_id: UUID | None = None,
    ) -> None:
        _ = parent_attempt_id
        self.started.append((attempt_id, tool_name))

    def record_tool_end(
        self,
        attempt_id: UUID,
        *,
        status: str,
        duration_ms: int = 0,
    ) -> None:
        _ = duration_ms
        self.ended.append((attempt_id, status))

    def reserve_tool_receipt(self, *, operation_id: UUID) -> None:
        _ = operation_id

    def release_tool_receipt_reservation(self, *, operation_id: UUID) -> None:
        _ = operation_id

    def record_tool_receipt(self, receipt: ToolEffectReceipt) -> None:
        self.receipts.append(receipt)

    def record_fault(self, *, fault_ref: FaultRef) -> None:
        self.faults.append(fault_ref)


def _identity() -> ExecutionIdentity:
    return ExecutionIdentity(
        tenant_id="tenant-1",
        principal_id="user:1",
        project_id="project-1",
        graph_id="graph-1",
        run_id=UUID("00000000-0000-4000-8000-000000000001"),
        trace_id=UUID("00000000-0000-4000-8000-000000000002"),
        registration_hash=EvidenceHash("a" * 64),
    )


@pytest.mark.asyncio
async def test_gateway_records_one_closed_read_only_receipt(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    from contextunity.router.cortex import tool_gateway

    recorder = _Recorder()
    monkeypatch.setattr(tool_gateway, "get_active_run_recorder", lambda: recorder)
    monkeypatch.setattr(tool_gateway, "get_active_runtime_evidence_identity", _identity)

    outcome = await ToolInvocationGateway().invoke(
        tool_name="brain_search",
        policy=ToolEffectPolicy.read_only(
            adapter_id="platform:brain_search",
            capability_id="brain:read",
        ),
        operation=lambda: _success(),
    )

    assert outcome.result == {"status": "ok"}
    assert outcome.receipt.effect_state == "not_started"
    assert outcome.receipt.replay_safe is True
    assert len(recorder.started) == len(recorder.ended) == len(recorder.receipts) == 1


@pytest.mark.asyncio
async def test_gateway_marks_failed_effect_unknown_and_rethrows(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    from contextunity.router.cortex import tool_gateway

    recorder = _Recorder()
    monkeypatch.setattr(tool_gateway, "get_active_run_recorder", lambda: recorder)
    monkeypatch.setattr(tool_gateway, "get_active_runtime_evidence_identity", _identity)

    with pytest.raises(ConnectionError):
        await ToolInvocationGateway().invoke(
            tool_name="federated_write",
            policy=ToolEffectPolicy.unknown(
                adapter_id="federated:write",
                capability_id="federated:write",
            ),
            operation=lambda: _failure(),
        )

    receipt = recorder.receipts[0]
    assert receipt.effect_state == "unknown"
    assert receipt.replay_safe is False
    assert recorder.ended[0][1] == "failed"


@pytest.mark.asyncio
async def test_gateway_links_a_failed_attempt_to_one_udb_occurrence(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    from contextunity.router.cortex import tool_gateway

    recorder = _Recorder()
    identity = _identity()
    occurrence_id = UUID("00000000-0000-4000-8000-000000000099")
    monkeypatch.setattr(tool_gateway, "get_active_run_recorder", lambda: recorder)
    monkeypatch.setattr(tool_gateway, "get_active_runtime_evidence_identity", lambda: identity)

    async def _report_failure(**kwargs: object) -> FaultRef:
        assert kwargs["identity"] is identity
        assert kwargs["tool_name"] == "platform_write"
        return FaultRef(occurrence_id)

    monkeypatch.setattr(
        tool_gateway,
        "report_tool_invocation_failure_evidence",
        _report_failure,
    )

    with pytest.raises(ConnectionError):
        await ToolInvocationGateway().invoke(
            tool_name="platform_write",
            policy=ToolEffectPolicy.unknown(
                adapter_id="platform:write",
                capability_id="brain:write",
            ),
            operation=lambda: _failure(),
        )

    assert len(recorder.faults) == 1
    assert recorder.faults[0].ref_id == occurrence_id


@pytest.mark.asyncio
async def test_gateway_rejects_before_effect_when_receipt_capacity_is_reserved(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    from contextunity.router.cortex import tool_gateway

    identity = _identity()
    recorder = InMemoryRunRecorder(
        identity,
        CorrelationContext(run_id=identity.run_id, trace_id=identity.trace_id),
    )
    for _ in range(MAX_EVIDENCE_REFS):
        recorder.reserve_tool_receipt(operation_id=uuid4())
    monkeypatch.setattr(tool_gateway, "get_active_run_recorder", lambda: recorder)
    monkeypatch.setattr(tool_gateway, "get_active_runtime_evidence_identity", lambda: identity)
    calls = 0

    async def effect() -> dict[str, str]:
        nonlocal calls
        calls += 1
        return {"status": "unexpected"}

    with pytest.raises(ValueError, match="effect_receipts exceeds"):
        await ToolInvocationGateway().invoke(
            tool_name="write",
            policy=ToolEffectPolicy.unknown(
                adapter_id="platform:write",
                capability_id="brain:write",
            ),
            operation=effect,
        )
    assert calls == 0


@pytest.mark.asyncio
async def test_gateway_preserves_adapter_authoritative_delivery_receipt(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    from contextunity.router.cortex import tool_gateway

    recorder = _Recorder()
    monkeypatch.setattr(tool_gateway, "get_active_run_recorder", lambda: recorder)
    monkeypatch.setattr(tool_gateway, "get_active_runtime_evidence_identity", _identity)
    operation_id = UUID("00000000-0000-4000-8000-000000000010")
    receipt_id = UUID("00000000-0000-4000-8000-000000000011")

    async def delivered() -> ToolAdapterOutcome[dict[str, str]]:
        return ToolAdapterOutcome(
            result={"status": "stored"},
            receipt_id=receipt_id,
            operation_id=operation_id,
            idempotency_key=operation_id,
            effect_state="committed",
            replay_safe=False,
            effect_or_result_hash="b" * 64,
        )

    outcome = await ToolInvocationGateway().invoke(
        tool_name="federated_write",
        policy=ToolEffectPolicy.unknown(
            adapter_id="federated:write",
            capability_id="federated:write",
        ),
        operation=delivered,
        operation_id=operation_id,
        idempotency_key=operation_id,
    )
    assert outcome.result == {"status": "stored"}
    assert outcome.receipt.receipt_id == receipt_id
    assert outcome.receipt.effect_state == "committed"
    assert outcome.receipt.effect_or_result_hash == "b" * 64


@pytest.mark.asyncio
async def test_gateway_rejects_normal_adapter_outcome_with_foreign_identity(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    from contextunity.router.cortex import tool_gateway

    recorder = _Recorder()
    monkeypatch.setattr(tool_gateway, "get_active_run_recorder", lambda: recorder)
    monkeypatch.setattr(tool_gateway, "get_active_runtime_evidence_identity", _identity)
    operation_id = UUID("00000000-0000-4000-8000-000000000012")

    async def foreign_outcome() -> ToolAdapterOutcome[dict[str, str]]:
        return ToolAdapterOutcome(
            result={"status": "stored"},
            receipt_id=UUID("00000000-0000-4000-8000-000000000013"),
            operation_id=UUID("00000000-0000-4000-8000-000000000014"),
            idempotency_key=UUID("00000000-0000-4000-0000-000000000014"),
            effect_state="committed",
            replay_safe=False,
            effect_or_result_hash="b" * 64,
        )

    with pytest.raises(ValueError, match="outcome identity mismatch"):
        await ToolInvocationGateway().invoke(
            tool_name="federated_write",
            policy=ToolEffectPolicy.unknown(
                adapter_id="federated:write",
                capability_id="federated:write",
            ),
            operation=foreign_outcome,
            operation_id=operation_id,
            idempotency_key=operation_id,
        )

    assert recorder.receipts[0].operation_id == operation_id
    assert recorder.receipts[0].effect_state == "unknown"


@pytest.mark.asyncio
async def test_gateway_records_adapter_terminal_receipt_before_rethrow(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    from contextunity.router.cortex import tool_gateway

    recorder = _Recorder()
    monkeypatch.setattr(tool_gateway, "get_active_run_recorder", lambda: recorder)
    monkeypatch.setattr(tool_gateway, "get_active_runtime_evidence_identity", _identity)
    operation_id = UUID("00000000-0000-4000-8000-000000000020")
    receipt_id = UUID("00000000-0000-4000-8000-000000000021")

    async def terminal() -> dict[str, str]:
        raise ToolAdapterTerminalError(
            ToolAdapterTerminalEvidence(
                receipt_id=receipt_id,
                operation_id=operation_id,
                idempotency_key=operation_id,
                effect_state="unknown",
                replay_safe=False,
                effect_or_result_hash="c" * 64,
            )
        )

    with pytest.raises(ToolAdapterTerminalError):
        await ToolInvocationGateway().invoke(
            tool_name="federated_write",
            policy=ToolEffectPolicy.unknown(
                adapter_id="federated:write",
                capability_id="federated:write",
            ),
            operation=terminal,
            operation_id=operation_id,
            idempotency_key=operation_id,
        )
    assert len(recorder.receipts) == 1
    assert recorder.receipts[0].receipt_id == receipt_id
    assert recorder.receipts[0].effect_state == "unknown"
    assert recorder.receipts[0].effect_or_result_hash == "c" * 64


async def _success() -> dict[str, str]:
    return {"status": "ok"}


async def _failure() -> None:
    raise ConnectionError("network unavailable")


pytestmark = pytest.mark.ordinary
