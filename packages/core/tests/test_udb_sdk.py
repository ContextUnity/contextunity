"""Typed Brain SDK coverage for the live UDB RPC subset."""

from __future__ import annotations

from collections.abc import AsyncIterator
from dataclasses import dataclass, field
from datetime import UTC, datetime
from typing import Literal, Protocol
from uuid import uuid4

import pytest
from contextunity.core import contextunit_pb2
from contextunity.core.sdk.clients import BrainClient
from contextunity.core.sdk.contextunit import ContextUnit
from contextunity.core.trace_inspection import TraceInspection
from contextunity.core.types import ContextUnitPayload, JsonDict, is_json_dict
from contextunity.core.udb import (
    DebugCase,
    DebugCaseDetail,
    DebugCaseMitigationView,
    DebugCaseOccurrenceView,
    DebugCaseQuery,
    DebugCaseRecoveryView,
    DebugCaseTransitionView,
    FaultOccurrence,
    UdbComparisonKey,
)
from google.protobuf.json_format import MessageToDict


class _UnaryRpc(Protocol):
    async def __call__(
        self,
        request: contextunit_pb2.ContextUnit,
        metadata: object = None,
    ) -> contextunit_pb2.ContextUnit: ...


class _StreamingRpc(Protocol):
    def __call__(
        self,
        request: contextunit_pb2.ContextUnit,
        metadata: object = None,
    ) -> AsyncIterator[contextunit_pb2.ContextUnit]: ...


@dataclass
class _RpcCapture:
    payload: JsonDict = field(default_factory=dict)
    provenance: tuple[str, ...] = ()
    rpc_name: str | None = None


class _RecordingChannel:
    """External transport boundary driven by the generated BrainServiceStub."""

    def __init__(
        self,
        *,
        capture: _RpcCapture,
        unary: dict[str, ContextUnitPayload],
        streams: dict[str, list[ContextUnitPayload]],
    ) -> None:
        self._capture = capture
        self._unary = unary
        self._streams = streams

    def _record(self, path: str, request: contextunit_pb2.ContextUnit) -> str:
        rpc_name = path.rsplit("/", maxsplit=1)[-1]
        self._capture.rpc_name = rpc_name
        self._capture.payload = _as_payload(MessageToDict(request.payload))
        self._capture.provenance = tuple(request.provenance)
        return rpc_name

    def unary_unary(self, path: str, **_options: object) -> _UnaryRpc:
        async def invoke(
            request: contextunit_pb2.ContextUnit,
            metadata: object = None,
        ) -> contextunit_pb2.ContextUnit:
            _ = metadata
            rpc_name = self._record(path, request)
            return _unit(self._unary[rpc_name])

        return invoke

    def unary_stream(self, path: str, **_options: object) -> _StreamingRpc:
        async def invoke(
            request: contextunit_pb2.ContextUnit,
            metadata: object = None,
        ) -> AsyncIterator[contextunit_pb2.ContextUnit]:
            _ = metadata
            rpc_name = self._record(path, request)
            for item in self._streams[rpc_name]:
                yield _unit(item)

        return invoke

    async def close(self) -> None:
        return None


def _bearer() -> str:
    return "test-token"


def _as_payload(value: object) -> JsonDict:
    if not is_json_dict(value):
        raise TypeError("expected JSON object payload")
    return dict(value)


def _unit(payload: ContextUnitPayload) -> contextunit_pb2.ContextUnit:
    return ContextUnit(payload=payload).to_protobuf(contextunit_pb2)


def _connect(
    monkeypatch: pytest.MonkeyPatch,
    *,
    unary: dict[str, ContextUnitPayload] | None = None,
    streams: dict[str, list[ContextUnitPayload]] | None = None,
) -> tuple[BrainClient, _RpcCapture]:
    capture = _RpcCapture()
    channel = _RecordingChannel(
        capture=capture,
        unary=unary or {},
        streams=streams or {},
    )

    def create_recording_channel(target: str) -> _RecordingChannel:
        _ = target
        return channel

    monkeypatch.setattr("contextunity.core.grpc_utils.create_channel", create_recording_channel)
    return BrainClient(host="localhost:9", token=_bearer), capture


def _occurrence() -> FaultOccurrence:
    return FaultOccurrence(
        occurrence_id=uuid4(),
        tenant_id="acme",
        producer_id="router:test",
        idempotency_key="run:1",
        fingerprint_version="contextunity.udb-fingerprint/v1",
        fingerprint="a" * 64,
        fault_class="upstream_fault",
        operation_kind="brain_search",
        fault_code="brain.search.unavailable",
        comparison_key=UdbComparisonKey(
            tenant_id="acme",
            operation_kind="brain_search",
            capability_class="brain:search",
        ),
        occurred_at=datetime(2026, 7, 16, 12, 0, tzinfo=UTC),
    )


def _case(occurrence: FaultOccurrence) -> DebugCase:
    return DebugCase(
        case_id=occurrence.occurrence_id,
        tenant_id=occurrence.tenant_id,
        fingerprint_version=occurrence.fingerprint_version,
        fingerprint=occurrence.fingerprint,
        fault_class=occurrence.fault_class,
        operation_kind=occurrence.operation_kind,
        policy_version=occurrence.policy_version,
        comparison_key=occurrence.comparison_key,
        state="open",
        fault_count=1,
        success_count=0,
        q_error=2 / 3,
        case_revision=1,
        first_occurred_at=occurrence.occurred_at,
        last_occurred_at=occurrence.occurred_at,
    )


def _detail(occurrence: FaultOccurrence, case: DebugCase) -> DebugCaseDetail:
    return DebugCaseDetail(
        case=case,
        occurrences=(
            DebugCaseOccurrenceView(
                occurrence_id=occurrence.occurrence_id,
                fault_code=occurrence.fault_code,
                trace_id=occurrence.trace_id,
                graph_run_id=occurrence.graph_run_id,
                node_id=None,
                step_id=None,
                occurred_at=occurrence.occurred_at,
            ),
        ),
        mitigations=(
            DebugCaseMitigationView(
                attempt_id=uuid4(),
                expected_case_revision=1,
                kind="retry",
                attempted_at=datetime(2026, 7, 16, 12, 1, tzinfo=UTC),
            ),
        ),
        recoveries=(
            DebugCaseRecoveryView(
                recovery_id=uuid4(),
                expected_case_revision=2,
                exposure_id="run:1:recovery",
                kind="comparable_success",
                verified_at=datetime(2026, 7, 16, 12, 2, tzinfo=UTC),
            ),
        ),
        transitions=(
            DebugCaseTransitionView(
                transition_id="run:1:resolved",
                transition_kind="resolved",
                expected_case_revision=3,
                trigger_occurrence_id=None,
                transitioned_at=datetime(2026, 7, 16, 12, 3, tzinfo=UTC),
            ),
        ),
    )


UdbRpc = Literal["report", "query", "recurring", "detail"]


@pytest.mark.asyncio
@pytest.mark.parametrize("rpc", ("report", "query", "recurring", "detail"))
async def test_brain_sdk_udb_rpcs_roundtrip_typed_payloads(
    monkeypatch: pytest.MonkeyPatch,
    rpc: UdbRpc,
) -> None:
    occurrence = _occurrence().model_copy(update={"trace_id": uuid4(), "graph_run_id": uuid4()})
    expected = _case(occurrence)
    detail = _detail(occurrence, expected)
    case_payload: ContextUnitPayload = {"case": _as_payload(expected.model_dump(mode="json"))}
    detail_payload: ContextUnitPayload = {"detail": _as_payload(detail.model_dump(mode="json"))}
    client, captured = _connect(
        monkeypatch,
        unary={
            "ReportFaultOccurrence": case_payload,
            "GetDebugCase": detail_payload,
        },
        streams={
            "QueryDebugCases": [case_payload, case_payload, case_payload],
            "QueryRecurringFaults": [case_payload, case_payload, case_payload],
        },
    )

    if rpc == "report":
        result = await client.report_fault_occurrence(occurrence)
        assert result == expected
        assert captured.rpc_name == "ReportFaultOccurrence"
        assert captured.payload == {"occurrence": occurrence.model_dump(mode="json")}
        return
    if rpc in {"query", "recurring"}:
        query = DebugCaseQuery(limit=2)
        if rpc == "query":
            cases = await client.query_debug_cases(query, tenant_id="acme")
            expected_rpc = "QueryDebugCases"
        else:
            cases = await client.query_recurring_faults(query, tenant_id="acme")
            expected_rpc = "QueryRecurringFaults"
        assert cases == [expected, expected]
        assert captured.rpc_name == expected_rpc
        assert captured.provenance == (f"sdk:brain_client:{expected_rpc.lower()}",)
        assert captured.payload == {
            "query": {
                "state": None,
                "minimum_fault_count": 1.0,
                "trace_id": None,
                "graph_run_id": None,
                "limit": 2.0,
            },
            "tenant_id": "acme",
        }
        return

    got = await client.get_debug_case_detail(expected.case_id, history_limit=5)
    assert got == detail
    assert captured.rpc_name == "GetDebugCase"
    assert captured.payload == {
        "case_id": str(expected.case_id),
        "include_history": True,
        "history_limit": 5.0,
    }


@pytest.mark.asyncio
async def test_trace_inspection_projects_closed_operator_safe_fields(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    trace_id = uuid4()
    trace_payload: ContextUnitPayload = {
        "trace": {
            "id": str(trace_id),
            "tenant_id": "acme",
            "agent_id": "agent-a",
            "graph_name": "rag",
            "timing_ms": 12,
            "terminal_status": "succeeded",
            "metadata": {"secret": "must-not-render"},
            "prompt_evidence": {"raw": "must-not-render"},
            "tool_calls": [{"arguments": "must-not-render"}],
            "steps": [{"name": "must-not-render"}],
        }
    }
    client, _captured = _connect(monkeypatch, unary={"AdminGetTraceDetails": trace_payload})

    inspected = await client.get_trace_inspection(str(trace_id))
    expected = TraceInspection(
        id=trace_id,
        tenant_id="acme",
        agent_id="agent-a",
        graph_name="rag",
        timing_ms=12,
        terminal_status="succeeded",
    )

    assert inspected == expected
    assert set(expected.model_dump(mode="json")) == {
        "id",
        "tenant_id",
        "agent_id",
        "graph_name",
        "graph_run_id",
        "timing_ms",
        "terminal_status",
        "created_at",
    }


@pytest.mark.asyncio
async def test_admin_trace_search_rejects_noncanonical_status_before_rpc(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    client, captured = _connect(monkeypatch)
    with pytest.raises(ValueError, match="terminal Trace status"):
        await client.admin_search_traces(status="")
    with pytest.raises(ValueError, match="terminal Trace status"):
        await client.admin_search_traces(status="unknown")
    assert captured.rpc_name is None
    assert captured.payload == {}
    assert captured.provenance == ()


@pytest.mark.asyncio
async def test_admin_trace_search_forwards_optional_trace_identity_filters_and_omits_none(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """The universal admin-search wire preserves server-side trace filters."""
    client, captured = _connect(monkeypatch, unary={"AdminSearchTraces": {"traces": [], "total": 0}})

    await client.admin_search_traces(
        tenant_id="acme",
        graph_name="support",
        user_id="operator-1",
        session_id="session-1",
    )

    assert captured.rpc_name == "AdminSearchTraces"
    assert captured.payload == {
        "tenant_id": "acme",
        "graph_name": "support",
        "user_id": "operator-1",
        "session_id": "session-1",
        "limit": 100,
        "offset": 0,
    }

    client, captured = _connect(monkeypatch, unary={"AdminSearchTraces": {"traces": [], "total": 0}})
    await client.admin_search_traces()

    assert captured.payload == {"limit": 100, "offset": 0}
