"""Tenant-scoped Router model and tool UDB failure evidence."""

from __future__ import annotations

from hashlib import sha256
from json import dumps as canonical_dumps
from uuid import NAMESPACE_URL, UUID, uuid5

from contextunity.core.faults import FaultClass
from contextunity.core.udb import FaultOccurrence, UdbComparisonKey, udb_fingerprint

from contextunity.router.core.config.main import get_core_config
from contextunity.router.cortex.fault_spool import get_router_udb_client_for_tenant
from contextunity.router.cortex.udb_client import (
    TenantUdbFaultReporterFactory,
    UdbFaultOccurrenceReporter,
)
from contextunity.router.cortex.udb_delivery import (
    fault_ref_from_delivery,
    report_or_spool_occurrence_delivery,
)
from contextunity.router.modules.observability.run_evidence import ExecutionIdentity, FaultRef


def _tenant_reporter(
    *,
    tenant_id: str,
    client_for_tenant: TenantUdbFaultReporterFactory | None,
) -> UdbFaultOccurrenceReporter | None:
    """Resolve the injected reporter or the Router's live tenant client."""
    factory = client_for_tenant or get_router_udb_client_for_tenant
    return factory(tenant_id)


def _model_invocation_fault_code(error_code: str) -> str:
    if error_code == "provider_error":
        return "model.invocation.provider_error"
    if error_code == "ROUTER_MODEL_ERROR":
        return "model.invocation.contract_error"
    return "model.invocation.unknown_error"


def _model_invocation_occurrence_id(
    *,
    identity: ExecutionIdentity,
    attempt_id: UUID,
    fault_code: str,
) -> UUID:
    return uuid5(
        NAMESPACE_URL,
        canonical_dumps(
            {
                "attempt_id": str(attempt_id),
                "fault_code": fault_code,
                "graph_run_id": str(identity.run_id),
                "producer_id": "router:model-invocation",
                "tenant_id": identity.tenant_id,
                "trace_id": str(identity.trace_id),
            },
            sort_keys=True,
            separators=(",", ":"),
        ),
    )


def _model_invocation_subject_ref(model_key: str) -> str:
    return f"model:{sha256(model_key.encode('utf-8')).hexdigest()}"


def _tool_invocation_occurrence_id(identity: ExecutionIdentity, attempt_id: UUID) -> UUID:
    return uuid5(
        NAMESPACE_URL,
        canonical_dumps(
            {
                "attempt_id": str(attempt_id),
                "fault_code": "tool.invocation.failed",
                "graph_run_id": str(identity.run_id),
                "producer_id": "router:tool-invocation",
                "tenant_id": identity.tenant_id,
                "trace_id": str(identity.trace_id),
            },
            sort_keys=True,
            separators=(",", ":"),
        ),
    )


def _tool_invocation_subject_ref(tool_name: str) -> str:
    return f"tool:{sha256(tool_name.encode('utf-8')).hexdigest()}"


async def report_tool_invocation_failure_evidence(
    *,
    identity: ExecutionIdentity,
    attempt_id: UUID,
    tool_name: str,
    fault_class: FaultClass,
    secured_attempt_id: UUID | None = None,
    client_for_tenant: TenantUdbFaultReporterFactory | None = None,
) -> FaultRef | None:
    """Deliver one failed tool attempt without copying inputs, result, or error text."""
    config = get_core_config()
    if not config.memory.udb.enabled or identity.tenant_id not in config.router.tenants:
        return None
    client = _tenant_reporter(
        tenant_id=identity.tenant_id,
        client_for_tenant=client_for_tenant,
    )
    occurrence_id = _tool_invocation_occurrence_id(identity, attempt_id)
    comparison_key = UdbComparisonKey(
        tenant_id=identity.tenant_id,
        operation_kind="tool_invocation",
        subject_ref=_tool_invocation_subject_ref(tool_name),
        capability_class="router:tool-invocation",
    )
    occurrence = FaultOccurrence(
        occurrence_id=occurrence_id,
        tenant_id=identity.tenant_id,
        producer_id="router:tool-invocation",
        idempotency_key=str(occurrence_id),
        fingerprint_version="contextunity.udb-fingerprint/v1",
        fingerprint=udb_fingerprint(
            fault_code="tool.invocation.failed",
            comparison_key=comparison_key,
        ),
        fault_class=fault_class,
        operation_kind="tool_invocation",
        fault_code="tool.invocation.failed",
        comparison_key=comparison_key,
        trace_id=identity.trace_id,
        graph_run_id=identity.run_id,
        step_id=attempt_id,
    )
    case, durable_reference = await report_or_spool_occurrence_delivery(client, occurrence)
    return fault_ref_from_delivery(
        occurrence_id=occurrence_id,
        case=case,
        durable=durable_reference,
        secured_attempt_id=secured_attempt_id,
    )


async def report_tool_invocation_failure(
    *,
    identity: ExecutionIdentity,
    attempt_id: UUID,
    tool_name: str,
    fault_class: FaultClass,
    client_for_tenant: TenantUdbFaultReporterFactory | None = None,
) -> UUID | None:
    """Preserve the legacy occurrence-id return contract."""
    evidence = await report_tool_invocation_failure_evidence(
        identity=identity,
        attempt_id=attempt_id,
        tool_name=tool_name,
        fault_class=fault_class,
        client_for_tenant=client_for_tenant,
    )
    return evidence.ref_id if evidence is not None else None


async def report_model_invocation_failure_evidence(
    *,
    identity: ExecutionIdentity,
    attempt_id: UUID,
    model_key: str,
    error_code: str,
    fault_class: FaultClass,
    secured_attempt_id: UUID | None = None,
    client_for_tenant: TenantUdbFaultReporterFactory | None = None,
) -> FaultRef | None:
    """Deliver one gateway failure using trusted correlation and tenant identity."""
    config = get_core_config()
    if not config.memory.udb.enabled or identity.tenant_id not in config.router.tenants:
        return None
    client = _tenant_reporter(
        tenant_id=identity.tenant_id,
        client_for_tenant=client_for_tenant,
    )
    fault_code = _model_invocation_fault_code(error_code)
    occurrence_id = _model_invocation_occurrence_id(
        identity=identity,
        attempt_id=attempt_id,
        fault_code=fault_code,
    )
    comparison_key = UdbComparisonKey(
        tenant_id=identity.tenant_id,
        operation_kind="model_invocation",
        subject_ref=_model_invocation_subject_ref(model_key),
        capability_class="router:model-invocation",
    )
    occurrence = FaultOccurrence(
        occurrence_id=occurrence_id,
        tenant_id=identity.tenant_id,
        producer_id="router:model-invocation",
        idempotency_key=str(occurrence_id),
        fingerprint_version="contextunity.udb-fingerprint/v1",
        fingerprint=udb_fingerprint(fault_code=fault_code, comparison_key=comparison_key),
        fault_class=fault_class,
        operation_kind="model_invocation",
        fault_code=fault_code,
        comparison_key=comparison_key,
        trace_id=identity.trace_id,
        graph_run_id=identity.run_id,
        step_id=attempt_id,
    )
    case, durable_reference = await report_or_spool_occurrence_delivery(client, occurrence)
    return fault_ref_from_delivery(
        occurrence_id=occurrence_id,
        case=case,
        durable=durable_reference,
        secured_attempt_id=secured_attempt_id,
    )


async def report_model_invocation_failure(
    *,
    identity: ExecutionIdentity,
    attempt_id: UUID,
    model_key: str,
    error_code: str,
    fault_class: FaultClass,
    client_for_tenant: TenantUdbFaultReporterFactory | None = None,
) -> UUID | None:
    """Preserve the legacy occurrence-id return contract."""
    evidence = await report_model_invocation_failure_evidence(
        identity=identity,
        attempt_id=attempt_id,
        model_key=model_key,
        error_code=error_code,
        fault_class=fault_class,
        client_for_tenant=client_for_tenant,
    )
    return evidence.ref_id if evidence is not None else None


__all__ = [
    "report_model_invocation_failure",
    "report_model_invocation_failure_evidence",
    "report_tool_invocation_failure",
    "report_tool_invocation_failure_evidence",
]
