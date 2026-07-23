"""Production-caller tests for Router Brain-search UDB fault and recovery evidence."""

from __future__ import annotations

from uuid import UUID

import pytest
from contextunity.core.search_cells import (
    SearchCell,
    SearchCellsGateOffError,
    SearchCellsResult,
    SearchCellsSummary,
    SearchScope,
)
from contextunity.core.udb import DebugCase, FaultOccurrence, RecoveryEvidence

from contextunity.router.core.config.main import RouterConfig, reset_core_config, set_core_config
from contextunity.router.cortex.fault_spool import (
    get_router_fault_spool,
    reset_router_fault_spool,
)
from contextunity.router.cortex.fault_spool_store import FaultSpoolOccurrenceDelivery
from contextunity.router.cortex.udb_reporter import (
    brain_search_with_udb_recovery,
    report_brain_read_fault,
    report_model_invocation_failure,
    report_model_invocation_failure_evidence,
    report_tool_invocation_failure,
)
from contextunity.router.modules.observability.run_evidence import ExecutionIdentity, FaultRef


def _cell_result() -> SearchCell:
    return SearchCell(
        id="cell-1",
        tenant_id="tenant-a",
        cell_kind="chunk",
        content="bounded",
        score=0.8,
        source_type="document",
    )


class _Client:
    def __init__(self, *, recover: bool, gate_off_recovery: bool = False) -> None:
        self.recover = recover
        self.gate_off_recovery = gate_off_recovery
        self.search_calls = 0
        self.occurrence: FaultOccurrence | None = None
        self.occurrences: list[FaultOccurrence] = []
        self.recovery: RecoveryEvidence | None = None

    async def search_cells(
        self,
        *,
        tenant_id: str,
        query_text: str,
        scope: SearchScope,
        source_types: tuple[str, ...] = (),
        limit: int = 10,
    ) -> SearchCellsResult:
        del tenant_id, query_text, limit, source_types
        self.search_calls += 1
        if self.search_calls == 1:
            raise ConnectionError("brain unavailable")
        if not self.recover:
            raise ConnectionError("brain unavailable")
        if self.gate_off_recovery:
            return SearchCellsResult(
                cells=(),
                summary=SearchCellsSummary(decision="gate_off"),
            )
        return SearchCellsResult(
            cells=(_cell_result(),),
            summary=SearchCellsSummary(decision="applied", effective_scope=scope),
        )

    async def report_fault_occurrence(self, occurrence: FaultOccurrence) -> DebugCase:
        self.occurrence = occurrence
        self.occurrences.append(occurrence)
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

    async def report_recovery_evidence(self, evidence: RecoveryEvidence) -> DebugCase:
        self.recovery = evidence
        assert self.occurrence is not None
        occurrence = self.occurrence
        return DebugCase(
            case_id=evidence.case_id,
            tenant_id=occurrence.tenant_id,
            fingerprint_version=occurrence.fingerprint_version,
            fingerprint=occurrence.fingerprint,
            fault_class=occurrence.fault_class,
            operation_kind=occurrence.operation_kind,
            policy_version=occurrence.policy_version,
            comparison_key=occurrence.comparison_key,
            state="open",
            fault_count=1,
            success_count=1,
            q_error=0.5,
            case_revision=2,
            first_occurred_at=occurrence.occurred_at,
            last_occurred_at=occurrence.occurred_at,
        )


@pytest.fixture(autouse=True)
def _reset_config() -> None:
    reset_core_config()
    reset_router_fault_spool()
    yield
    reset_router_fault_spool()
    reset_core_config()


@pytest.mark.asyncio
async def test_gate_off_preserves_one_call_and_no_udb_write() -> None:
    set_core_config(RouterConfig(memory={"udb": {"enabled": False}}))
    client = _Client(recover=True)

    with pytest.raises(ConnectionError):
        await brain_search_with_udb_recovery(
            client=client,
            tenant_id="acme",
            query_text="query",
            limit=5,
            source_types=[],
            scope=SearchScope(mode="tenant"),
            trace_id=None,
            node_id="search",
        )

    assert client.search_calls == 1
    assert client.occurrence is None


@pytest.mark.asyncio
async def test_model_invocation_failure_uses_trusted_runtime_identity(monkeypatch) -> None:
    set_core_config(
        RouterConfig(
            router={"tenants": ["acme"]},
            memory={"udb": {"enabled": True, "fault_spool_enabled": True}},
        )
    )
    client = _Client(recover=False)
    identity = ExecutionIdentity(
        tenant_id="acme",
        principal_id="user-1",
        project_id="project-1",
        graph_id="project:project-1:graph-1",
        run_id=UUID("10000000-0000-4000-8000-000000000001"),
        trace_id=UUID("20000000-0000-4000-8000-000000000002"),
    )

    monkeypatch.setattr(
        "contextunity.router.cortex.udb_reporter.get_router_udb_client_for_tenant",
        lambda tenant_id: client if tenant_id == "acme" else None,
    )

    occurrence_id = await report_model_invocation_failure(
        identity=identity,
        attempt_id=UUID("30000000-0000-4000-8000-000000000003"),
        model_key="provider/raw-model-name",
        error_code="provider_error",
        fault_class="upstream_fault",
    )

    assert occurrence_id is not None
    assert client.occurrence is not None
    assert client.occurrence.operation_kind == "model_invocation"
    assert client.occurrence.trace_id == identity.trace_id
    assert client.occurrence.graph_run_id == identity.run_id
    assert client.occurrence.step_id == UUID("30000000-0000-4000-8000-000000000003")
    assert client.occurrence.comparison_key.subject_ref is not None
    assert "raw-model-name" not in client.occurrence.comparison_key.subject_ref
    assert "raw prompt" not in repr(client.occurrence)


@pytest.mark.asyncio
async def test_legacy_occurrence_identity_stays_distinct_from_udb_case_identity(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    set_core_config(
        RouterConfig(
            router={"tenants": ["acme"]},
            memory={"udb": {"enabled": True, "fault_spool_enabled": True}},
        )
    )
    case_id = UUID("31000000-0000-4000-8000-000000000001")
    secured_attempt_id = UUID("31000000-0000-4000-8000-000000000002")

    class _ExistingCaseClient(_Client):
        async def report_fault_occurrence(self, occurrence: FaultOccurrence) -> DebugCase:
            case = await super().report_fault_occurrence(occurrence)
            return case.model_copy(update={"case_id": case_id})

    client = _ExistingCaseClient(recover=False)
    identity = ExecutionIdentity(
        tenant_id="acme",
        principal_id="user-1",
        project_id="project-1",
        graph_id="project:project-1:graph-1",
        run_id=UUID("31000000-0000-4000-8000-000000000003"),
        trace_id=UUID("31000000-0000-4000-8000-000000000004"),
    )
    provider_attempt_id = UUID("31000000-0000-4000-8000-000000000005")
    monkeypatch.setattr(
        "contextunity.router.cortex.udb_reporter.get_router_udb_client_for_tenant",
        lambda tenant_id: client if tenant_id == "acme" else None,
    )

    occurrence_id = await report_model_invocation_failure(
        identity=identity,
        attempt_id=provider_attempt_id,
        model_key="provider/model",
        error_code="provider_error",
        fault_class="upstream_fault",
    )
    evidence_client = _ExistingCaseClient(recover=False)
    monkeypatch.setattr(
        "contextunity.router.cortex.udb_reporter.get_router_udb_client_for_tenant",
        lambda tenant_id: evidence_client if tenant_id == "acme" else None,
    )
    evidence = await report_model_invocation_failure_evidence(
        identity=identity,
        attempt_id=provider_attempt_id,
        model_key="provider/model",
        error_code="provider_error",
        fault_class="upstream_fault",
        secured_attempt_id=secured_attempt_id,
    )

    assert client.occurrence is not None
    assert occurrence_id == client.occurrence.occurrence_id
    assert occurrence_id is not None
    assert evidence == FaultRef(
        ref_id=occurrence_id,
        case_ref_id=case_id,
        attempt_id=secured_attempt_id,
    )
    assert occurrence_id != case_id


@pytest.mark.asyncio
async def test_tool_invocation_failure_uses_trusted_identity_without_raw_tool_name(
    monkeypatch,
) -> None:
    set_core_config(
        RouterConfig(
            router={"tenants": ["acme"]},
            memory={"udb": {"enabled": True, "fault_spool_enabled": True}},
        )
    )
    client = _Client(recover=False)
    identity = ExecutionIdentity(
        tenant_id="acme",
        principal_id="user-1",
        project_id="project-1",
        graph_id="project:project-1:graph-1",
        run_id=UUID("31000000-0000-4000-8000-000000000003"),
        trace_id=UUID("32000000-0000-4000-8000-000000000003"),
    )
    monkeypatch.setattr(
        "contextunity.router.cortex.udb_reporter.get_router_udb_client_for_tenant",
        lambda tenant_id: client if tenant_id == "acme" else None,
    )

    occurrence_id = await report_tool_invocation_failure(
        identity=identity,
        attempt_id=UUID("33000000-0000-4000-8000-000000000003"),
        tool_name="federated/raw-write-tool",
        fault_class="upstream_fault",
    )

    assert occurrence_id is not None
    assert client.occurrence is not None
    assert client.occurrence.operation_kind == "tool_invocation"
    assert client.occurrence.step_id == UUID("33000000-0000-4000-8000-000000000003")
    assert client.occurrence.comparison_key.subject_ref is not None
    assert "raw-write-tool" not in client.occurrence.comparison_key.subject_ref


@pytest.mark.asyncio
async def test_model_invocation_failure_is_a_noop_when_udb_gate_is_off(monkeypatch) -> None:
    set_core_config(RouterConfig(memory={"udb": {"enabled": False}}))
    identity = ExecutionIdentity(
        tenant_id="acme",
        principal_id="user-1",
        project_id="project-1",
        graph_id="project:project-1:graph-1",
        run_id=UUID("40000000-0000-4000-8000-000000000004"),
        trace_id=UUID("50000000-0000-4000-8000-000000000005"),
    )

    def _unexpected_client(tenant_id: str) -> _Client:
        _ = tenant_id
        raise AssertionError("gate-off model failure must not create a UDB client")

    monkeypatch.setattr(
        "contextunity.router.cortex.udb_reporter.get_router_udb_client_for_tenant",
        _unexpected_client,
    )

    occurrence_id = await report_model_invocation_failure(
        identity=identity,
        attempt_id=UUID("60000000-0000-4000-8000-000000000006"),
        model_key="provider/raw-model-name",
        error_code="provider_error",
        fault_class="upstream_fault",
    )

    assert occurrence_id is None


@pytest.mark.asyncio
async def test_model_invocation_failure_returns_no_reference_when_delivery_cannot_persist(
    monkeypatch,
) -> None:
    set_core_config(
        RouterConfig(
            router={"tenants": ["acme"]},
            memory={"udb": {"enabled": True, "fault_spool_enabled": True}},
        )
    )
    client = _Client(recover=False)
    identity = ExecutionIdentity(
        tenant_id="acme",
        principal_id="user-1",
        project_id="project-1",
        graph_id="project:project-1:graph-1",
        run_id=UUID("70000000-0000-4000-8000-000000000007"),
        trace_id=UUID("80000000-0000-4000-8000-000000000008"),
    )

    async def _failed_report(occurrence: FaultOccurrence) -> DebugCase:
        _ = occurrence
        raise ConnectionError("udb unavailable")

    async def _failed_spool(delivery: FaultSpoolOccurrenceDelivery) -> None:
        _ = delivery
        raise OSError("spool unavailable")

    monkeypatch.setattr(client, "report_fault_occurrence", _failed_report)
    monkeypatch.setattr(
        "contextunity.router.cortex.udb_reporter.get_router_udb_client_for_tenant",
        lambda tenant_id: client if tenant_id == "acme" else None,
    )
    monkeypatch.setattr(
        "contextunity.router.cortex.udb_reporter.append_router_fault_spool_delivery",
        _failed_spool,
    )

    occurrence_id = await report_model_invocation_failure(
        identity=identity,
        attempt_id=UUID("90000000-0000-4000-8000-000000000009"),
        model_key="provider/raw-model-name",
        error_code="provider_error",
        fault_class="upstream_fault",
    )

    assert occurrence_id is None


@pytest.mark.asyncio
async def test_model_invocation_failure_rejects_unconfigured_tenant_before_udb_client(
    monkeypatch,
) -> None:
    set_core_config(
        RouterConfig(
            router={"tenants": ["allowed-tenant"]},
            memory={"udb": {"enabled": True, "fault_spool_enabled": True}},
        )
    )
    identity = ExecutionIdentity(
        tenant_id="other-tenant",
        principal_id="user-1",
        project_id="project-1",
        graph_id="project:project-1:graph-1",
        run_id=UUID("a0000000-0000-4000-8000-00000000000a"),
        trace_id=UUID("b0000000-0000-4000-8000-00000000000b"),
    )

    def _unexpected_client(tenant_id: str) -> _Client:
        _ = tenant_id
        raise AssertionError("unconfigured tenant must not create a UDB client")

    monkeypatch.setattr(
        "contextunity.router.cortex.udb_reporter.get_router_udb_client_for_tenant",
        _unexpected_client,
    )

    occurrence_id = await report_model_invocation_failure(
        identity=identity,
        attempt_id=UUID("c0000000-0000-4000-8000-00000000000c"),
        model_key="provider/raw-model-name",
        error_code="provider_error",
        fault_class="upstream_fault",
    )

    assert occurrence_id is None


def test_enabled_udb_rejects_the_legacy_mutable_jsonl_fallback() -> None:
    with pytest.raises(ValueError, match="requires the local FaultSpool"):
        RouterConfig(memory={"udb": {"enabled": True, "fault_spool_enabled": False}})


@pytest.mark.asyncio
async def test_direct_delivery_failure_uses_router_local_spool_when_c0_enabled(
    tmp_path, monkeypatch
) -> None:
    set_core_config(
        RouterConfig(
            memory={
                "udb": {
                    "enabled": True,
                    "fault_spool_enabled": True,
                    "fault_spool": {"root": str(tmp_path / "fault-spool")},
                }
            }
        )
    )
    client = _Client(recover=False)

    async def _failed_report(occurrence: FaultOccurrence) -> DebugCase:
        del occurrence
        raise ConnectionError("udb unavailable")

    monkeypatch.setattr(client, "report_fault_occurrence", _failed_report)

    with pytest.raises(ConnectionError, match="brain unavailable"):
        await brain_search_with_udb_recovery(
            client=client,
            tenant_id="acme",
            query_text="secret query text",
            limit=5,
            source_types=[],
            scope=SearchScope(mode="tenant"),
            trace_id=None,
            node_id="search",
        )

    records = get_router_fault_spool().inspect(limit=10)
    assert len(records) == 1
    assert records[0].delivery.kind == "occurrence"
    assert "secret query text" not in str(records[0])


@pytest.mark.asyncio
async def test_brain_read_fault_uses_spool_when_udb_client_is_unavailable(
    tmp_path, monkeypatch: pytest.MonkeyPatch
) -> None:
    set_core_config(
        RouterConfig(
            router={"tenants": ["acme"]},
            memory={
                "udb": {
                    "enabled": True,
                    "fault_spool_enabled": True,
                    "fault_spool": {"root": str(tmp_path / "fault-spool")},
                }
            },
        )
    )
    monkeypatch.setattr(
        "contextunity.router.cortex.udb_reporter.get_router_udb_client_for_tenant",
        lambda tenant_id: None,
    )

    occurrence_id = await report_brain_read_fault(
        tenant_id="acme",
        query_kind="memory_read",
        fault_code="brain.read.degraded",
        fault_class="infra_fault",
        trace_id="10000000-0000-4000-8000-000000000001",
        graph_run_id=UUID("20000000-0000-4000-8000-000000000002"),
        node_id="memory-node",
    )

    assert occurrence_id is not None
    records = get_router_fault_spool().inspect(limit=10)
    assert len(records) == 1
    assert records[0].delivery.kind == "occurrence"


@pytest.mark.asyncio
async def test_correlated_router_failure_uses_deterministic_occurrence_identity() -> None:
    set_core_config(RouterConfig(memory={"udb": {"enabled": True, "fault_spool_enabled": True}}))
    client = _Client(recover=False)

    for _ in range(2):
        with pytest.raises(ConnectionError, match="brain unavailable"):
            await brain_search_with_udb_recovery(
                client=client,
                tenant_id="acme",
                query_text="query",
                limit=5,
                source_types=[],
                scope=SearchScope(mode="tenant"),
                trace_id="12345678123456781234567812345678",
                node_id="search",
            )

    assert len(client.occurrences) == 2
    assert client.occurrences[0].occurrence_id == client.occurrences[1].occurrence_id
    assert client.occurrences[0].idempotency_key == client.occurrences[1].idempotency_key


@pytest.mark.asyncio
async def test_gate_on_reports_fault_then_comparable_recovery() -> None:
    set_core_config(
        RouterConfig(
            memory={
                "udb": {
                    "enabled": True,
                    "comparable_retry_enabled": True,
                    "fault_spool_enabled": True,
                }
            }
        )
    )
    client = _Client(recover=True)

    result = await brain_search_with_udb_recovery(
        client=client,
        tenant_id="acme",
        query_text="query",
        limit=5,
        source_types=[],
        scope=SearchScope(mode="tenant"),
        trace_id=None,
        node_id="search",
    )

    assert result.cells == (_cell_result(),)
    assert client.search_calls == 2
    assert client.occurrence is not None
    assert client.occurrence.fault_class == "infra_fault"
    assert client.recovery is not None
    assert client.recovery.comparison_key == client.occurrence.comparison_key


@pytest.mark.asyncio
async def test_gate_off_retry_is_not_reported_as_comparable_recovery() -> None:
    set_core_config(
        RouterConfig(
            memory={
                "udb": {
                    "enabled": True,
                    "comparable_retry_enabled": True,
                    "fault_spool_enabled": True,
                }
            }
        )
    )
    client = _Client(recover=True, gate_off_recovery=True)

    with pytest.raises(SearchCellsGateOffError, match="search_cells_gate_off"):
        await brain_search_with_udb_recovery(
            client=client,
            tenant_id="acme",
            query_text="query",
            limit=5,
            source_types=[],
            scope=SearchScope(mode="tenant"),
            trace_id=None,
            node_id="search",
        )

    assert client.search_calls == 2
    assert client.occurrence is not None
    assert client.recovery is None


@pytest.mark.asyncio
async def test_recovery_delivery_failure_uses_router_local_recovery_spool(
    tmp_path, monkeypatch
) -> None:
    set_core_config(
        RouterConfig(
            memory={
                "udb": {
                    "enabled": True,
                    "comparable_retry_enabled": True,
                    "fault_spool_enabled": True,
                    "fault_spool": {"root": str(tmp_path / "fault-spool")},
                }
            }
        )
    )
    client = _Client(recover=True)

    async def _failed_recovery(_: RecoveryEvidence) -> DebugCase:
        raise ConnectionError("udb unavailable")

    monkeypatch.setattr(client, "report_recovery_evidence", _failed_recovery)

    result = await brain_search_with_udb_recovery(
        client=client,
        tenant_id="acme",
        query_text="secret query text",
        limit=5,
        source_types=[],
        scope=SearchScope(mode="tenant"),
        trace_id=None,
        node_id="search",
    )

    records = get_router_fault_spool().inspect(limit=10)
    assert result.cells == (_cell_result(),)
    assert len(records) == 1
    assert records[0].delivery.kind == "recovery"
    assert "secret query text" not in str(records[0])
