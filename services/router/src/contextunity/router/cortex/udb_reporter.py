"""Router adapter for direct UDB delivery with bounded DLQ-0 fallback."""

from __future__ import annotations

from collections.abc import Callable
from datetime import UTC, datetime
from hashlib import sha256
from json import dumps as canonical_dumps
from typing import Protocol
from uuid import NAMESPACE_URL, UUID, uuid4, uuid5

from contextunity.core import get_contextunit_logger
from contextunity.core.faults import FaultClass, classify_exception
from contextunity.core.sdk.models import CellSearchResult, CellSearchResultSet, ScopeMatch
from contextunity.core.udb import (
    DebugCase,
    FaultOccurrence,
    RecoveryEvidence,
    UdbComparisonKey,
    udb_fingerprint,
)

from contextunity.router.core.config.main import get_core_config
from contextunity.router.cortex.fault_spool import (
    append_router_fault_spool_delivery,
    get_router_udb_client_for_tenant,
)
from contextunity.router.cortex.fault_spool_store import (
    FaultSpoolOccurrenceDelivery,
    FaultSpoolRecoveryDelivery,
)
from contextunity.router.modules.observability.run_evidence import ExecutionIdentity, FaultRef

logger = get_contextunit_logger(__name__)


class UdbBrainClient(Protocol):
    """Narrow SDK surface required by the Router UDB adapter."""

    async def search_cells(
        self,
        *,
        tenant_id: str,
        query_text: str,
        limit: int,
        source_types: list[str] | None = None,
        user_id: str | None = None,
    ) -> list[CellSearchResult]: ...

    async def search_cells_with_policy(
        self,
        *,
        tenant_id: str,
        query_text: str,
        limit: int,
        source_types: list[str] | None = None,
        user_id: str | None = None,
        scope_path: str | None = None,
        scope_match: ScopeMatch | None = None,
        max_depth: int | None = None,
    ) -> CellSearchResultSet: ...

    async def report_fault_occurrence(self, occurrence: FaultOccurrence) -> DebugCase: ...

    async def report_recovery_evidence(self, evidence: RecoveryEvidence) -> DebugCase: ...


class UdbFaultOccurrenceReporter(Protocol):
    """Minimum capability needed to persist one model-invocation failure."""

    async def report_fault_occurrence(self, occurrence: FaultOccurrence) -> DebugCase: ...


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
    """Derive a stable source-event identity when correlation is available.

    The UUID is stored as both occurrence ID and idempotency key. A missing
    trace has no durable source event to correlate, so it intentionally gets a
    distinct ID rather than collapsing unrelated untraced failures.
    """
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


async def _report_or_spool_occurrence_delivery(
    client: UdbFaultOccurrenceReporter | None,
    occurrence: FaultOccurrence,
) -> tuple[DebugCase | None, bool]:
    """Return the direct case and whether UDB now has a durable occurrence reference."""
    if client is not None:
        try:
            return await client.report_fault_occurrence(occurrence), True
        except Exception:  # graceful-degrade: fall back to durable local FaultSpool.
            pass
    if get_core_config().memory.udb.fault_spool_enabled:
        try:
            await append_router_fault_spool_delivery(
                FaultSpoolOccurrenceDelivery(occurrence=occurrence)
            )
            return None, True
        except Exception:  # graceful-degrade: preserve the original operation failure.
            logger.warning("Router FaultSpool could not preserve UDB occurrence delivery")
    return None, False


def _fault_ref_from_delivery(
    *,
    occurrence_id: UUID,
    case: DebugCase | None,
    durable: bool,
    secured_attempt_id: UUID | None,
) -> FaultRef | None:
    if not durable:
        return None
    return FaultRef(
        ref_id=occurrence_id,
        case_ref_id=case.case_id if case is not None else None,
        attempt_id=secured_attempt_id,
    )


async def _report_recovery_or_spool(
    client: UdbBrainClient,
    occurrence: FaultOccurrence,
    evidence: RecoveryEvidence,
) -> None:
    """Preserve a successful retry when its observation delivery is unavailable."""
    try:
        await client.report_recovery_evidence(evidence)
    except Exception:
        if get_core_config().memory.udb.fault_spool_enabled:
            try:
                await append_router_fault_spool_delivery(
                    FaultSpoolRecoveryDelivery(
                        tenant_id=occurrence.tenant_id,
                        producer_id=occurrence.producer_id,
                        evidence=evidence,
                    )
                )
            except Exception:  # graceful-degrade: preserve successful user-visible recovery.
                logger.warning("Router FaultSpool could not preserve UDB recovery delivery")


def _model_invocation_fault_code(error_code: str) -> str:
    """Map gateway-safe codes to the fixed UDB vocabulary without copying provider text."""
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
    """Derive a stable occurrence identity from trusted run and attempt lineage."""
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
    """Derive a bounded provider/model discriminator without exporting its raw value."""
    return f"model:{sha256(model_key.encode('utf-8')).hexdigest()}"


def _tool_invocation_occurrence_id(identity: ExecutionIdentity, attempt_id: UUID) -> UUID:
    """Derive one idempotent UDB occurrence from trusted tool-attempt lineage."""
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
    """Hash a tool identity before it crosses the UDB boundary."""
    return f"tool:{sha256(tool_name.encode('utf-8')).hexdigest()}"


async def report_tool_invocation_failure_evidence(
    *,
    identity: ExecutionIdentity,
    attempt_id: UUID,
    tool_name: str,
    fault_class: FaultClass,
    secured_attempt_id: UUID | None = None,
) -> FaultRef | None:
    """Deliver one failed tool attempt without copying inputs, result, or error text."""
    config = get_core_config()
    if not config.memory.udb.enabled or identity.tenant_id not in config.router.tenants:
        return None
    client = get_router_udb_client_for_tenant(identity.tenant_id)
    if client is None:
        return None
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
    case, durable_reference = await _report_or_spool_occurrence_delivery(client, occurrence)
    return _fault_ref_from_delivery(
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
) -> UUID | None:
    """Preserve the legacy occurrence-id return contract."""
    evidence = await report_tool_invocation_failure_evidence(
        identity=identity,
        attempt_id=attempt_id,
        tool_name=tool_name,
        fault_class=fault_class,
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
) -> FaultRef | None:
    """Deliver one gateway failure using only ingress-resolved correlation and tenancy.

    Gate-off and missing service authority intentionally emit no external effect.
    Delivery failures use the existing Router-local typed spool; callers receive
    the occurrence reference whenever a delivery was attempted or preserved.
    """
    config = get_core_config()
    if not config.memory.udb.enabled or identity.tenant_id not in config.router.tenants:
        return None
    client = get_router_udb_client_for_tenant(identity.tenant_id)
    if client is None:
        return None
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
    case, durable_reference = await _report_or_spool_occurrence_delivery(client, occurrence)
    return _fault_ref_from_delivery(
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
) -> UUID | None:
    """Preserve the legacy occurrence-id return contract."""
    evidence = await report_model_invocation_failure_evidence(
        identity=identity,
        attempt_id=attempt_id,
        model_key=model_key,
        error_code=error_code,
        fault_class=fault_class,
    )
    return evidence.ref_id if evidence is not None else None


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
) -> FaultRef | None:
    """Persist one bounded Brain-read control failure/degradation occurrence."""
    config = get_core_config()
    if not config.memory.udb.enabled or tenant_id not in config.router.tenants:
        return None
    client = get_router_udb_client_for_tenant(tenant_id)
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
    case, durable = await _report_or_spool_occurrence_delivery(client, occurrence)
    return _fault_ref_from_delivery(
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
    user_id: str | None = None,
    scope_path: str | None = None,
    scope_match: ScopeMatch = "descendants",
    max_depth: int = 8,
    on_fault: Callable[[FaultRef], None] | None = None,
) -> CellSearchResultSet:
    """Run a real Brain search and optionally prove one comparable retry.

    Gate-off preserves one SDK call. Gate-on reports the first failure. Only an
    infra/upstream failure with a durable case receipt may perform the single
    operator-enabled retry and report its success as comparable recovery.
    """
    config = get_core_config().memory.udb
    try:
        return await client.search_cells_with_policy(
            tenant_id=tenant_id,
            query_text=query_text,
            limit=limit,
            source_types=source_types,
            user_id=user_id,
            scope_path=scope_path,
            scope_match=scope_match,
            max_depth=max_depth,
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
        case, durable = await _report_or_spool_occurrence_delivery(client, occurrence)
        if durable and on_fault is not None:
            fault_ref = _fault_ref_from_delivery(
                occurrence_id=occurrence_id,
                case=case,
                durable=durable,
                secured_attempt_id=None,
            )
            if fault_ref is not None:
                on_fault(fault_ref)
        if (
            not config.comparable_retry_enabled
            or case is None
            or fault_class not in {"infra_fault", "upstream_fault"}
        ):
            raise
        result = await client.search_cells_with_policy(
            tenant_id=tenant_id,
            query_text=query_text,
            limit=limit,
            source_types=source_types,
            user_id=user_id,
            scope_path=scope_path,
            scope_match=scope_match,
            max_depth=max_depth,
        )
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
        await _report_recovery_or_spool(client, occurrence, evidence)
        return result


__all__ = [
    "UdbBrainClient",
    "brain_search_with_udb_recovery",
    "report_brain_read_fault",
    "report_brain_read_fault_evidence",
    "report_model_invocation_failure",
    "report_model_invocation_failure_evidence",
    "report_tool_invocation_failure",
    "report_tool_invocation_failure_evidence",
]
