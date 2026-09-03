"""Router Brain-read evidence and comparable-recovery behavior."""

from __future__ import annotations

from collections.abc import Callable
from datetime import UTC, datetime
from json import dumps as canonical_dumps
from uuid import NAMESPACE_URL, UUID, uuid4, uuid5

from contextunity.core.faults import FaultClass, classify_exception
from contextunity.core.search_cells import SearchCellsResult, SearchScope
from contextunity.core.udb import (
    FaultOccurrence,
    RecoveryEvidence,
    UdbComparisonKey,
    udb_fingerprint,
)

from contextunity.router.core.config.main import get_core_config
from contextunity.router.cortex.fault_spool import get_router_udb_client_for_tenant
from contextunity.router.cortex.udb_client import (
    TenantUdbFaultReporterFactory,
    UdbBrainClient,
)
from contextunity.router.cortex.udb_delivery import (
    fault_ref_from_delivery,
    report_or_spool_occurrence_delivery,
    report_recovery_or_spool,
)
from contextunity.router.modules.observability.run_evidence import FaultRef


def _optional_uuid(value: str | None) -> UUID | None:
    if not value:
        return None
    try:
        return UUID(value)
    except ValueError:
        return None


def _occurrence_identity(
    *,
    tenant_id: str,
    trace_id: str | None,
    node_id: str | None,
    fault_code: str,
    producer_id: str,
) -> UUID:
    if trace_id is None:
        return uuid4()
    return uuid5(
        NAMESPACE_URL,
        canonical_dumps(
            {
                "fault_code": fault_code,
                "node_id": node_id,
                "producer_id": producer_id,
                "tenant_id": tenant_id,
                "trace_id": trace_id,
            },
            sort_keys=True,
            separators=(",", ":"),
        ),
    )


async def report_brain_read_fault_evidence(
    *,
    tenant_id: str,
    query_kind: str,
    fault_code: str,
    fault_class: FaultClass,
    trace_id: str | None,
    graph_run_id: UUID | None,
    node_id: str | None,
    secured_attempt_id: UUID | None = None,
    client_for_tenant: TenantUdbFaultReporterFactory | None = None,
) -> FaultRef | None:
    """Persist one bounded Brain-read control failure/degradation occurrence."""
    config = get_core_config()
    if not config.memory.udb.enabled or tenant_id not in config.router.tenants:
        return None
    factory = client_for_tenant or get_router_udb_client_for_tenant
    client = factory(tenant_id)
    producer_id = "router:brain-read"
    occurrence_id = _occurrence_identity(
        tenant_id=tenant_id,
        trace_id=trace_id,
        node_id=node_id,
        fault_code=fault_code,
        producer_id=producer_id,
    )
    comparison_key = UdbComparisonKey(
        tenant_id=tenant_id,
        operation_kind="brain_read",
        subject_ref=f"brain_read:{query_kind}",
        capability_class="router:brain-read",
    )
    occurrence = FaultOccurrence(
        occurrence_id=occurrence_id,
        tenant_id=tenant_id,
        producer_id=producer_id,
        idempotency_key=str(occurrence_id),
        fingerprint_version="contextunity.udb-fingerprint/v1",
        fingerprint=udb_fingerprint(fault_code=fault_code, comparison_key=comparison_key),
        fault_class=fault_class,
        operation_kind="brain_read",
        fault_code=fault_code,
        comparison_key=comparison_key,
        trace_id=_optional_uuid(trace_id),
        graph_run_id=graph_run_id,
        node_id=node_id,
    )
    case, durable = await report_or_spool_occurrence_delivery(client, occurrence)
    return fault_ref_from_delivery(
        occurrence_id=occurrence_id,
        case=case,
        durable=durable,
        secured_attempt_id=secured_attempt_id,
    )


async def report_brain_read_fault(
    *,
    tenant_id: str,
    query_kind: str,
    fault_code: str,
    fault_class: FaultClass,
    trace_id: str | None,
    graph_run_id: UUID | None,
    node_id: str | None,
    client_for_tenant: TenantUdbFaultReporterFactory | None = None,
) -> UUID | None:
    """Preserve the legacy occurrence-id return contract."""
    evidence = await report_brain_read_fault_evidence(
        tenant_id=tenant_id,
        query_kind=query_kind,
        fault_code=fault_code,
        fault_class=fault_class,
        trace_id=trace_id,
        graph_run_id=graph_run_id,
        node_id=node_id,
        client_for_tenant=client_for_tenant,
    )
    return evidence.ref_id if evidence is not None else None


async def brain_search_with_udb_recovery(
    *,
    client: UdbBrainClient,
    tenant_id: str,
    query_text: str,
    limit: int,
    source_types: list[str],
    trace_id: str | None,
    node_id: str | None,
    scope: SearchScope,
    on_fault: Callable[[FaultRef], None] | None = None,
) -> SearchCellsResult:
    """Run a real Brain search and optionally prove one comparable retry."""
    config = get_core_config().memory.udb
    try:
        return await client.search_cells(
            tenant_id=tenant_id,
            query_text=query_text,
            scope=scope,
            limit=limit,
            source_types=tuple(source_types),
        )
    except Exception as exc:
        if not config.enabled:
            raise
        fault_class = classify_exception(exc)
        if fault_class not in {"infra_fault", "upstream_fault"}:
            raise
        comparison_key = UdbComparisonKey(
            tenant_id=tenant_id,
            operation_kind="brain_search",
            subject_ref="brain:search",
            capability_class="brain:search",
        )
        occurrence_id = _occurrence_identity(
            tenant_id=tenant_id,
            trace_id=trace_id,
            node_id=node_id,
            fault_code="brain.search.unavailable",
            producer_id="router:brain-search",
        )
        occurrence = FaultOccurrence(
            occurrence_id=occurrence_id,
            tenant_id=tenant_id,
            producer_id="router:brain-search",
            idempotency_key=str(occurrence_id),
            fingerprint_version="contextunity.udb-fingerprint/v1",
            fingerprint=udb_fingerprint(
                fault_code="brain.search.unavailable",
                comparison_key=comparison_key,
            ),
            fault_class=fault_class,
            operation_kind="brain_search",
            fault_code="brain.search.unavailable",
            comparison_key=comparison_key,
            trace_id=_optional_uuid(trace_id),
            node_id=node_id,
        )
        case, durable = await report_or_spool_occurrence_delivery(client, occurrence)
        if durable and on_fault is not None:
            fault_ref = fault_ref_from_delivery(
                occurrence_id=occurrence_id,
                case=case,
                durable=durable,
                secured_attempt_id=None,
            )
            if fault_ref is not None:
                on_fault(fault_ref)
        if not config.comparable_retry_enabled or case is None:
            raise
        result = await client.search_cells(
            tenant_id=tenant_id,
            query_text=query_text,
            scope=scope,
            limit=limit,
            source_types=tuple(source_types),
        )
        result.require_applied()
        evidence = RecoveryEvidence(
            recovery_id=uuid5(NAMESPACE_URL, f"{occurrence.occurrence_id}:recovery"),
            case_id=case.case_id,
            policy_version=case.policy_version,
            comparison_key=case.comparison_key,
            expected_case_revision=case.case_revision,
            exposure_id=str(uuid5(NAMESPACE_URL, f"{occurrence.occurrence_id}:retry")),
            kind="comparable_success",
            verified_at=datetime.now(UTC),
        )
        await report_recovery_or_spool(client, occurrence, evidence)
        return result


__all__ = [
    "brain_search_with_udb_recovery",
    "report_brain_read_fault",
    "report_brain_read_fault_evidence",
]
