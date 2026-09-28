"""In-process UDB vertical: SDK -> interceptor -> handler -> SQLite storage."""

from __future__ import annotations

from datetime import UTC, datetime
from uuid import uuid4

import pytest
from contextunity.core.exceptions import PlatformServiceError
from contextunity.core.sdk import BrainClient
from contextunity.core.signing import HmacBackend, get_signing_backend
from contextunity.core.token_utils import serialize_token
from contextunity.core.tokens import ContextToken, TokenBuilder
from contextunity.core.types import JsonValue
from contextunity.core.udb import (
    DebugCaseQuery,
    FaultOccurrence,
    MitigationAttempt,
    RecoveryEvidence,
    ReopenDebugCase,
    ResolveDebugCase,
    UdbComparisonKey,
)
from contextunity.forge.data.brain_admin_client import BrainAdminClient

pytestmark = pytest.mark.inproc

_EMPTY_CTX: dict[str, JsonValue] = {}


def _token(token_builder: TokenBuilder, tenant_id: str) -> ContextToken:
    return token_builder.mint_root(
        user_ctx=_EMPTY_CTX,
        permissions=("trace:read", "trace:write"),
        allowed_tenants=(tenant_id,),
        ttl_s=3600.0,
    )


def _occurrence(tenant_id: str) -> FaultOccurrence:
    return FaultOccurrence(
        occurrence_id=uuid4(),
        tenant_id=tenant_id,
        producer_id="router:brain-search",
        idempotency_key=f"inproc:{uuid4()}",
        fingerprint_version="contextunity.udb-fingerprint/v1",
        fingerprint="d" * 64,
        fault_class="upstream_fault",
        operation_kind="brain_search",
        fault_code="brain.search.unavailable",
        comparison_key=UdbComparisonKey(
            tenant_id=tenant_id,
            operation_kind="brain_search",
            capability_class="brain:search",
        ),
        occurred_at=datetime(2026, 7, 16, 12, 0, tzinfo=UTC),
    )


@pytest.mark.asyncio
async def test_udb_gate_off_rejects_real_grpc_without_storage_mutation(
    brain_grpc_addr: str,
    token_builder: TokenBuilder,
) -> None:
    async with BrainClient(host=brain_grpc_addr, token=_token(token_builder, "tenant-a")) as client:
        with pytest.raises(PlatformServiceError, match="BRAIN_UDB_DISABLED"):
            await client.report_fault_occurrence(_occurrence("tenant-a"))


@pytest.mark.asyncio
async def test_udb_live_grpc_reports_queries_recovers_and_denies_other_tenant(
    brain_grpc_addr: str,
    token_builder: TokenBuilder,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    from contextunity.brain.core.config import get_core_config

    monkeypatch.setattr(get_core_config().udb, "enabled", True)
    tenant = "tenant-a"
    token = _token(token_builder, tenant)
    occurrence = _occurrence(tenant).model_copy(update={"trace_id": uuid4(), "graph_run_id": uuid4()})
    async with BrainClient(host=brain_grpc_addr, token=token) as client:
        case = await client.report_fault_occurrence(occurrence)
        assert await client.get_debug_case(case.case_id) == case
        assert await client.query_debug_cases(DebugCaseQuery(limit=10)) == [case]
        assert await client.query_recurring_faults(DebugCaseQuery(limit=10)) == []
        attempt = MitigationAttempt(
            attempt_id=uuid4(),
            case_id=case.case_id,
            expected_case_revision=case.case_revision,
            kind="retry",
            idempotency_key="inproc:mitigation",
            attempted_at=datetime(2026, 7, 16, 12, 1, tzinfo=UTC),
        )
        mitigated = await client.report_mitigation_attempt(attempt)
        assert mitigated.case_revision == 2
        recovery = RecoveryEvidence(
            recovery_id=uuid4(),
            case_id=case.case_id,
            policy_version=case.policy_version,
            comparison_key=case.comparison_key,
            expected_case_revision=mitigated.case_revision,
            exposure_id="inproc:comparable-recovery",
            kind="comparable_success",
            verified_at=datetime(2026, 7, 16, 12, 2, tzinfo=UTC),
        )
        recovered = await client.report_recovery_evidence(recovery)
        assert recovered.success_count == 1
        assert recovered.case_revision == 3
        resolved = await client.resolve_debug_case(
            ResolveDebugCase(
                case_id=case.case_id,
                expected_case_revision=recovered.case_revision,
                resolution_id="inproc:resolve",
                resolved_at=datetime(2026, 7, 16, 12, 3, tzinfo=UTC),
            )
        )
        assert resolved.state == "resolved"
        reopened = await client.reopen_debug_case(
            ReopenDebugCase(
                case_id=case.case_id,
                expected_case_revision=resolved.case_revision,
                reopen_id="inproc:reopen",
                trigger_occurrence_id=occurrence.occurrence_id,
                reopened_at=datetime(2026, 7, 16, 12, 4, tzinfo=UTC),
            )
        )
        assert reopened.state == "open"
        detail = await client.get_debug_case_detail(case.case_id, history_limit=10)
        assert detail.case == reopened
        assert detail.occurrences[0].trace_id == occurrence.trace_id
        assert detail.occurrences[0].graph_run_id == occurrence.graph_run_id
        assert [item.attempt_id for item in detail.mitigations] == [attempt.attempt_id]
        assert [item.recovery_id for item in detail.recoveries] == [recovery.recovery_id]
        assert [item.transition_kind for item in detail.transitions] == ["resolved", "reopened"]
        assert await client.query_debug_cases(DebugCaseQuery(trace_id=occurrence.trace_id, limit=10)) == [reopened]
        assert await client.query_debug_cases(DebugCaseQuery(trace_id=uuid4(), limit=10)) == []
        signing_backend = get_signing_backend()
        assert isinstance(signing_backend, HmacBackend)
        monkeypatch.setenv(
            "CU_FORGE_BOOTSTRAP_BEARER",
            serialize_token(token, backend=signing_backend),
        )
        async with BrainAdminClient(host=brain_grpc_addr) as forge_client:
            forge_cases = await forge_client.query_debug_cases(
                tenant_id=tenant,
                query=DebugCaseQuery(trace_id=occurrence.trace_id, limit=10),
            )
            forge_detail = await forge_client.get_debug_case_detail(
                tenant_id=tenant,
                case_id=str(case.case_id),
                history_limit=10,
            )
            with pytest.raises(PlatformServiceError):
                await forge_client.query_debug_cases(
                    tenant_id="tenant-b",
                    query=DebugCaseQuery(limit=10),
                )
        assert forge_cases == [reopened]
        assert forge_detail == detail
        with pytest.raises(PlatformServiceError, match="history_limit"):
            await client.get_debug_case_detail(case.case_id, history_limit=101)
        stale = recovery.model_copy(update={"recovery_id": uuid4(), "exposure_id": "inproc:stale"})
        with pytest.raises(PlatformServiceError, match="BRAIN_VALIDATION_ERROR"):
            await client.report_recovery_evidence(stale)
    async with BrainClient(host=brain_grpc_addr, token=_token(token_builder, "tenant-b")) as other:
        assert await other.query_debug_cases(DebugCaseQuery(limit=10)) == []
        with pytest.raises(PlatformServiceError, match="BRAIN_VALIDATION_ERROR"):
            await other.get_debug_case(case.case_id)
        with pytest.raises(PlatformServiceError, match="BRAIN_VALIDATION_ERROR"):
            await other.get_debug_case_detail(case.case_id, history_limit=10)
