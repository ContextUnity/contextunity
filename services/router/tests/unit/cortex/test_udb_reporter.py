"""Production-seam tests for Router UDB fault and recovery evidence."""

from __future__ import annotations

from pathlib import Path
from typing import Iterator, Literal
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
from contextunity.router.cortex.fault_spool import get_router_fault_spool, reset_router_fault_spool
from contextunity.router.cortex.fault_spool_store import FaultSpoolOccurrenceDelivery
from contextunity.router.cortex.udb_reporter import (
    TenantUdbFaultReporterFactory,
    UdbBrainClient,
    UdbFaultOccurrenceReporter,
    brain_search_with_udb_recovery,
    report_brain_read_fault,
    report_model_invocation_failure_evidence,
    report_tool_invocation_failure_evidence,
)
from contextunity.router.modules.observability.run_evidence import ExecutionIdentity

_CASE_ID = UUID("40000000-0000-4000-8000-000000000004")


def _cell_result() -> SearchCell:
    return SearchCell(
        id="cell-1",
        tenant_id="tenant-a",
        cell_kind="chunk",
        content="bounded",
        score=0.8,
        source_type="document",
    )


class _UdbClient(UdbBrainClient):
    def __init__(
        self,
        *,
        recover: bool = False,
        gate_off_recovery: bool = False,
        fail_occurrence_delivery: bool = False,
        fail_recovery_delivery: bool = False,
    ) -> None:
        self.recover = recover
        self.gate_off_recovery = gate_off_recovery
        self.fail_occurrence_delivery = fail_occurrence_delivery
        self.fail_recovery_delivery = fail_recovery_delivery
        self.search_calls = 0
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
        if self.search_calls == 1 or not self.recover:
            raise ConnectionError("brain unavailable")
        if self.gate_off_recovery:
            return SearchCellsResult(cells=(), summary=SearchCellsSummary(decision="gate_off"))
        return SearchCellsResult(
            cells=(_cell_result(),),
            summary=SearchCellsSummary(decision="applied", effective_scope=scope),
        )

    async def report_fault_occurrence(self, occurrence: FaultOccurrence) -> DebugCase:
        if self.fail_occurrence_delivery:
            raise ConnectionError("udb unavailable")
        self.occurrences.append(occurrence)
        return DebugCase(
            case_id=_CASE_ID,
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
        if self.fail_recovery_delivery:
            raise ConnectionError("udb unavailable")
        self.recovery = evidence
        occurrence = self.occurrences[-1]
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


def _identity() -> ExecutionIdentity:
    return ExecutionIdentity(
        tenant_id="acme",
        principal_id="user-1",
        project_id="project-1",
        graph_id="project:project-1:graph-1",
        run_id=UUID("10000000-0000-4000-8000-000000000001"),
        trace_id=UUID("20000000-0000-4000-8000-000000000002"),
    )


def _tenant_client_factory(
    client: UdbFaultOccurrenceReporter | None,
) -> TenantUdbFaultReporterFactory:
    def client_for_tenant(tenant_id: str) -> UdbFaultOccurrenceReporter | None:
        return client if tenant_id == "acme" else None

    return client_for_tenant


def _config(
    *,
    enabled: bool,
    tenants: tuple[str, ...] = (),
    comparable_retry_enabled: bool = False,
    spool_root: Path | None = None,
) -> RouterConfig:
    config = RouterConfig()
    fault_spool = config.memory.udb.fault_spool
    if spool_root is not None:
        fault_spool = fault_spool.model_copy(update={"root": spool_root})
    udb = config.memory.udb.model_copy(
        update={
            "enabled": enabled,
            "comparable_retry_enabled": comparable_retry_enabled,
            "fault_spool_enabled": enabled,
            "fault_spool": fault_spool,
        }
    )
    return config.model_copy(
        update={
            "router": config.router.model_copy(update={"tenants": list(tenants)}),
            "memory": config.memory.model_copy(update={"udb": udb}),
        }
    )


@pytest.fixture(autouse=True)
def reset_config() -> Iterator[None]:
    reset_core_config()
    reset_router_fault_spool()
    yield
    reset_router_fault_spool()
    reset_core_config()


@pytest.mark.asyncio
async def test_gate_off_preserves_one_call_and_no_udb_write() -> None:
    set_core_config(_config(enabled=False))
    client = _UdbClient(recover=True)

    with pytest.raises(ConnectionError, match="brain unavailable"):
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
    assert client.occurrences == []


@pytest.mark.asyncio
@pytest.mark.parametrize("kind", ["model", "tool"])
async def test_invocation_failure_uses_trusted_identity_and_redacted_subject(
    kind: Literal["model", "tool"],
) -> None:
    set_core_config(_config(enabled=True, tenants=("acme",)))
    client = _UdbClient()
    client_for_tenant = _tenant_client_factory(client)
    attempt_id = UUID("30000000-0000-4000-8000-000000000003")

    if kind == "model":
        fault_ref = await report_model_invocation_failure_evidence(
            identity=_identity(),
            attempt_id=attempt_id,
            model_key="provider/raw-model-name",
            error_code="provider_error",
            fault_class="upstream_fault",
            client_for_tenant=client_for_tenant,
        )
        expected_operation = "model_invocation"
        raw_subject = "raw-model-name"
    else:
        fault_ref = await report_tool_invocation_failure_evidence(
            identity=_identity(),
            attempt_id=attempt_id,
            tool_name="federated/raw-write-tool",
            fault_class="upstream_fault",
            client_for_tenant=client_for_tenant,
        )
        expected_operation = "tool_invocation"
        raw_subject = "raw-write-tool"

    occurrence = client.occurrences[0]
    assert fault_ref is not None
    assert fault_ref.ref_id == occurrence.occurrence_id
    assert fault_ref.case_ref_id == _CASE_ID
    assert fault_ref.case_ref_id != fault_ref.ref_id
    assert fault_ref.attempt_id is None
    assert occurrence.occurrence_id != _CASE_ID
    assert occurrence.operation_kind == expected_operation
    assert occurrence.trace_id == _identity().trace_id
    assert occurrence.graph_run_id == _identity().run_id
    assert occurrence.step_id == attempt_id
    assert occurrence.comparison_key.subject_ref is not None
    assert raw_subject not in occurrence.comparison_key.subject_ref


@pytest.mark.asyncio
@pytest.mark.parametrize("kind", ["model", "tool"])
async def test_invocation_failure_spools_when_injected_tenant_client_is_unavailable(
    kind: Literal["model", "tool"],
    tmp_path: Path,
) -> None:
    set_core_config(
        _config(
            enabled=True,
            tenants=("acme",),
            spool_root=tmp_path / "fault-spool",
        )
    )
    client_for_tenant = _tenant_client_factory(None)

    if kind == "model":
        fault_ref = await report_model_invocation_failure_evidence(
            identity=_identity(),
            attempt_id=UUID("50000000-0000-4000-8000-000000000005"),
            model_key="provider/raw-model-name",
            error_code="provider_error",
            fault_class="upstream_fault",
            client_for_tenant=client_for_tenant,
        )
    else:
        fault_ref = await report_tool_invocation_failure_evidence(
            identity=_identity(),
            attempt_id=UUID("70000000-0000-4000-8000-000000000007"),
            tool_name="federated/raw-write-tool",
            fault_class="upstream_fault",
            client_for_tenant=client_for_tenant,
        )

    assert fault_ref is not None
    records = get_router_fault_spool().inspect(limit=10)
    assert len(records) == 1
    delivery = records[0].delivery
    assert isinstance(delivery, FaultSpoolOccurrenceDelivery)
    assert delivery.occurrence.operation_kind == f"{kind}_invocation"


@pytest.mark.asyncio
async def test_model_invocation_failure_is_a_noop_when_udb_gate_is_off() -> None:
    set_core_config(_config(enabled=False))
    client = _UdbClient()

    fault_ref = await report_model_invocation_failure_evidence(
        identity=_identity(),
        attempt_id=UUID("60000000-0000-4000-8000-000000000006"),
        model_key="provider/raw-model-name",
        error_code="provider_error",
        fault_class="upstream_fault",
        client_for_tenant=_tenant_client_factory(client),
    )

    assert fault_ref is None
    assert client.occurrences == []


@pytest.mark.asyncio
async def test_model_invocation_failure_returns_no_reference_when_delivery_cannot_persist(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    set_core_config(_config(enabled=True, tenants=("acme",)))
    client_for_tenant = _tenant_client_factory(_UdbClient(fail_occurrence_delivery=True))

    async def failed_spool(delivery: FaultSpoolOccurrenceDelivery) -> None:
        del delivery
        raise OSError("spool unavailable")

    monkeypatch.setattr(
        "contextunity.router.cortex.udb_delivery.append_router_fault_spool_delivery",
        failed_spool,
    )

    fault_ref = await report_model_invocation_failure_evidence(
        identity=_identity(),
        attempt_id=UUID("90000000-0000-4000-8000-000000000009"),
        model_key="provider/raw-model-name",
        error_code="provider_error",
        fault_class="upstream_fault",
        client_for_tenant=client_for_tenant,
    )

    assert fault_ref is None


@pytest.mark.asyncio
async def test_model_invocation_failure_rejects_unconfigured_tenant_before_udb_client() -> None:
    set_core_config(_config(enabled=True, tenants=("allowed-tenant",)))
    client = _UdbClient()

    fault_ref = await report_model_invocation_failure_evidence(
        identity=_identity(),
        attempt_id=UUID("c0000000-0000-4000-8000-00000000000c"),
        model_key="provider/raw-model-name",
        error_code="provider_error",
        fault_class="upstream_fault",
        client_for_tenant=_tenant_client_factory(client),
    )

    assert fault_ref is None
    assert client.occurrences == []


@pytest.mark.asyncio
async def test_direct_delivery_failure_uses_router_local_spool_when_c0_enabled(
    tmp_path: Path,
) -> None:
    set_core_config(_config(enabled=True, spool_root=tmp_path / "fault-spool"))
    client = _UdbClient(fail_occurrence_delivery=True)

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
    tmp_path: Path,
) -> None:
    set_core_config(_config(enabled=True, tenants=("acme",), spool_root=tmp_path / "fault-spool"))

    occurrence_id = await report_brain_read_fault(
        tenant_id="acme",
        query_kind="memory_read",
        fault_code="brain.read.degraded",
        fault_class="infra_fault",
        trace_id="10000000-0000-4000-8000-000000000001",
        graph_run_id=UUID("20000000-0000-4000-8000-000000000002"),
        node_id="memory-node",
        client_for_tenant=_tenant_client_factory(None),
    )

    assert occurrence_id is not None
    records = get_router_fault_spool().inspect(limit=10)
    assert len(records) == 1
    assert records[0].delivery.kind == "occurrence"


@pytest.mark.asyncio
async def test_correlated_router_failure_uses_deterministic_occurrence_identity() -> None:
    set_core_config(_config(enabled=True))
    client = _UdbClient()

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

    assert client.occurrences[0].occurrence_id == client.occurrences[1].occurrence_id
    assert client.occurrences[0].idempotency_key == client.occurrences[1].idempotency_key


@pytest.mark.asyncio
async def test_gate_on_reports_fault_then_comparable_recovery() -> None:
    set_core_config(_config(enabled=True, comparable_retry_enabled=True))
    client = _UdbClient(recover=True)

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
    assert client.recovery is not None
    assert client.recovery.comparison_key == client.occurrences[0].comparison_key


@pytest.mark.asyncio
async def test_gate_off_retry_is_not_reported_as_comparable_recovery() -> None:
    set_core_config(_config(enabled=True, comparable_retry_enabled=True))
    client = _UdbClient(recover=True, gate_off_recovery=True)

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
    assert client.occurrences
    assert client.recovery is None


@pytest.mark.asyncio
async def test_recovery_delivery_failure_uses_router_local_recovery_spool(tmp_path: Path) -> None:
    set_core_config(
        _config(
            enabled=True,
            comparable_retry_enabled=True,
            spool_root=tmp_path / "fault-spool",
        )
    )
    client = _UdbClient(recover=True, fail_recovery_delivery=True)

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


pytestmark = pytest.mark.ordinary
