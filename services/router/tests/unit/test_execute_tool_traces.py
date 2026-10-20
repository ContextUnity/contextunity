"""Contract seam for standalone tool terminal evidence and failure precedence."""

from __future__ import annotations

import asyncio
from dataclasses import FrozenInstanceError, dataclass, replace
from typing import Literal
from uuid import UUID, uuid4

import grpc
import pytest
from contextunity.core import ContextToken, ContextUnit, contextunit_pb2
from contextunity.core.authz.context import (
    VerifiedAuthContext,
    reset_auth_context,
    set_auth_context,
)
from contextunity.core.permissions import Permissions
from contextunity.core.sdk.execution_trace_artifacts import (
    ExecutionTraceArtifactLifecycleProfile,
    ProtectedModelIOSettings,
)
from contextunity.core.sdk.responses import TraceFinalizationReceipt
from contextunity.core.sdk.types import USER_PROMPT_REDACTED_PREVIEW
from contextunity.core.tokens import ProjectBound

from contextunity.router.core.context import get_current_access_token
from contextunity.router.cortex.brain_reads.run_cache import get_active_brain_read_run_cache
from contextunity.router.cortex.compiler.node_executors.platform import get_platform_registry
from contextunity.router.modules.models.budget import get_active_budget_manager
from contextunity.router.modules.observability.run_evidence import TerminalTraceSnapshot
from contextunity.router.service.dispatcher_service import DispatcherService
from contextunity.router.service.execution_ports import default_dispatcher_execution_ports
from contextunity.router.service.mixins.execution import (
    runtime_evidence_finalizer,
    runtime_evidence_setup,
)
from contextunity.router.service.mixins.execution.preparation import BrainAutoTracer
from contextunity.router.service.mixins.execution.runtime_evidence_setup import (
    get_active_model_io_capture,
    get_active_run_recorder,
    get_active_runtime_evidence_identity,
    reset_runtime_evidence,
    setup_runtime_evidence,
)
from contextunity.router.service.mixins.execution.runtime_scope import (
    reset_execution_scope,
    setup_execution_scope,
)
from contextunity.router.service.mixins.execution.tool import ToolExecutionMixin
from contextunity.router.service.mixins.execution.types import ExecutionMetadata
from contextunity.router.service.payloads import ExecuteAgentPayload, ExecuteToolPayload

from .runtime_evidence_production_support import BrainCapture
from .test_execute_tool import RecordingServicerContext
from .test_execute_tool import (
    project_config as project_config,
)
from .test_execute_tool import (
    servicer as servicer,
)

TRACE_ID = UUID("50000000-0000-4000-8000-000000000005")
SECRET_CANARY = "standalone-tool-private-subject"


@dataclass(frozen=True, slots=True)
class TraceCase:
    """Describe one observable outcome through the same ExecuteTool seam."""

    gate: bool = True
    malformed: bool = False
    cancelled: bool = False
    nested_contexts: bool = False
    persistence: Literal["ok", "unavailable", "mismatched"] = "ok"
    export_failure: bool = False
    denied: Literal["permission", "tenant", "project"] | None = None
    user_id: str | None = "tool-trace-user"
    capture: Literal["disabled", "required", "best_effort"] = "disabled"
    outer_capture: bool = False


@pytest.mark.asyncio
@pytest.mark.parametrize(
    "case",
    (
        pytest.param(TraceCase(), id="success"),
        pytest.param(TraceCase(gate=False), id="gate-off"),
        pytest.param(TraceCase(export_failure=True), id="exporter-failure"),
        pytest.param(TraceCase(malformed=True), id="tool-failure"),
        pytest.param(TraceCase(cancelled=True), id="tool-cancelled"),
        pytest.param(
            TraceCase(cancelled=True, persistence="unavailable"),
            id="tool-cancelled-preserved-over-persistence-failure",
        ),
        pytest.param(TraceCase(nested_contexts=True), id="nested-contexts-restored"),
        pytest.param(TraceCase(persistence="unavailable"), id="persistence-failure"),
        pytest.param(
            TraceCase(malformed=True, persistence="unavailable"),
            id="tool-failure-preserved-over-persistence-failure",
        ),
        pytest.param(TraceCase(persistence="mismatched"), id="unacknowledged-receipt"),
        pytest.param(TraceCase(denied="permission"), id="permission-denied"),
        pytest.param(TraceCase(denied="tenant"), id="tenant-denied"),
        pytest.param(TraceCase(denied="project"), id="project-denied"),
        pytest.param(TraceCase(user_id=None), id="service-nullable-user"),
        pytest.param(TraceCase(user_id=""), id="empty-user-selector-preserved"),
        pytest.param(
            TraceCase(user_id=None, capture="required", malformed=True, nested_contexts=True),
            id="service-required-capture-denied-before-tool",
        ),
        pytest.param(
            TraceCase(user_id=None, capture="best_effort", malformed=True, nested_contexts=True),
            id="service-best-effort-capture-denied-before-tool",
        ),
        pytest.param(
            TraceCase(user_id="", capture="required", malformed=True, nested_contexts=True),
            id="empty-user-required-capture-denied-before-tool",
        ),
        pytest.param(
            TraceCase(user_id="", capture="best_effort", malformed=True, nested_contexts=True),
            id="empty-user-best-effort-capture-denied-before-tool",
        ),
        pytest.param(TraceCase(capture="required"), id="user-required-capture-admitted"),
        pytest.param(TraceCase(capture="best_effort"), id="user-best-effort-capture-admitted"),
        pytest.param(
            TraceCase(gate=False, user_id=None, nested_contexts=True, outer_capture=True),
            id="gate-off-service-preserves-outer-capture",
        ),
    ),
)
async def test_execute_tool_terminal_evidence(
    servicer: DispatcherService,
    monkeypatch: pytest.MonkeyPatch,
    case: TraceCase,
) -> None:
    """Persist authenticated tool outcomes before export and restore request contexts."""
    base_config = runtime_evidence_setup.get_core_config()
    protected_io = ProtectedModelIOSettings(
        protector="shield_rpc",
        lifecycle_profiles=(
            ExecutionTraceArtifactLifecycleProfile(
                profile_id="trace-artifacts-standard", hot_for_days=1
            ),
        ),
    )
    export_config = base_config.observability_export.model_copy(
        update={"protected_model_io": protected_io}
    )
    config = base_config.model_copy(
        update={
            "runtime_evidence_v1": case.gate or case.outer_capture,
            "observability_export": export_config,
        }
    )
    monkeypatch.setattr(runtime_evidence_setup, "get_core_config", lambda: config)
    project_configs = getattr(servicer, "_project_configs")
    monkeypatch.setitem(project_configs["tenant-test"], "registration_hash", "d" * 64)
    if case.capture != "disabled" or case.outer_capture:
        monkeypatch.setitem(
            project_configs["tenant-test"],
            "observability",
            {
                "tracing": {
                    "model_io": {
                        "capture": "brain_protected",
                        "failure_policy": "required" if case.outer_capture else case.capture,
                    }
                }
            },
        )
    capture = BrainCapture()
    attempts: list[TerminalTraceSnapshot] = []
    written_users: list[str | None] = []
    effects: list[str] = []

    async def write(
        *,
        tenant_id: str,
        params: ExecuteAgentPayload,
        metadata: ExecutionMetadata,
        effective_user_id: str | None,
        graph_name: str,
        terminal_snapshot: TerminalTraceSnapshot,
    ) -> TraceFinalizationReceipt:
        attempts.append(terminal_snapshot)
        written_users.append(effective_user_id)
        effects.append("persist")
        assert tenant_id == "tenant-test"
        assert get_active_run_recorder() is not None
        assert get_active_runtime_evidence_identity() == terminal_snapshot.identity
        if case.persistence == "unavailable":
            raise RuntimeError("Brain unavailable")
        receipt = await capture.write(
            tenant_id=tenant_id,
            params=params,
            metadata=metadata,
            effective_user_id=effective_user_id,
            graph_name=graph_name,
            terminal_snapshot=terminal_snapshot,
        )
        if case.persistence == "mismatched":
            return {**receipt, "trace_id": "different-trace"}
        effects.append("receipt")
        return receipt

    def export(snapshot: TerminalTraceSnapshot, **kwargs: object) -> None:
        _ = kwargs
        assert capture.records[-1].snapshot is snapshot
        assert effects[-1] == "receipt"
        effects.append("export")
        if case.export_failure:
            raise RuntimeError("OTLP unavailable")

    monkeypatch.setattr(runtime_evidence_finalizer, "export_terminal_trace_optional", export)
    monkeypatch.setattr(
        servicer,
        "_execution_ports",
        replace(default_dispatcher_execution_ports(), terminal_writer=write),
    )
    token = ContextToken(
        token_id="tool-trace-token",
        user_id=case.user_id,
        allowed_tenants=("foreign-tenant" if case.denied == "tenant" else "tenant-test",),
        permissions=()
        if case.denied == "permission"
        else (Permissions.ROUTER_EXECUTE_TOOL, Permissions.TRACE_WRITE),
        project_binding=ProjectBound(
            "foreign-project" if case.denied == "project" else "tenant-test"
        ),
    )
    set_auth_context(
        VerifiedAuthContext.from_token(
            token, "tool-trace-signed-token", project_binding=token.project_binding
        )
    )
    outer_access_ref = None
    outer_scope = None
    outer_runtime = None
    if case.cancelled:
        registry = get_platform_registry()
        registration = registry.get("classify")

        async def cancel_executor(state: object, config: object) -> dict[str, object]:
            _ = state, config
            raise asyncio.CancelledError

        monkeypatch.setitem(
            registry._tools,  # pyright: ignore[reportPrivateUsage]
            "classify",
            replace(registration, executor=cancel_executor),
        )
    if case.nested_contexts:
        from contextunity.router.core.context import set_current_access_token

        outer_access_ref = set_current_access_token(token)
        outer_scope = setup_execution_scope()
        project_config = project_configs["tenant-test"]
        outer_baseline = BrainAutoTracer()
        outer_runtime = setup_runtime_evidence(
            token=token,
            tenant_id="tenant-test",
            graph_id="tool:outer",
            trace_id=uuid4(),
            project_config=project_config,
            metadata={
                "agent_id": "tool:outer",
                "graph_name": "tool:outer",
                "platform": "grpc",
                "project_id": "tenant-test",
                "tenant_id": "tenant-test",
            },
            callbacks=[outer_baseline],
            baseline_tracer=outer_baseline,
        )
    if case.outer_capture:
        assert get_active_model_io_capture().capture == "brain_protected"
        monkeypatch.setitem(project_configs["tenant-test"], "observability", {})
        config = config.model_copy(update={"runtime_evidence_v1": False})
    previous_recorder = get_active_run_recorder()
    previous_identity = get_active_runtime_evidence_identity()
    previous_capture = get_active_model_io_capture()
    previous_token = get_current_access_token()
    previous_budget = get_active_budget_manager()
    previous_cache = get_active_brain_read_run_cache()
    context = RecordingServicerContext()
    request = ContextUnit(
        trace_id=TRACE_ID,
        payload=ExecuteToolPayload(
            tool_name="classify",
            project_id="tenant-test",
            payload={
                "classification_request": {
                    "subject": SECRET_CANARY,
                    "options": "invalid-options" if case.malformed else [],
                }
            },
        ).model_dump(),
    ).to_protobuf(contextunit_pb2)
    was_cancelled = False
    response: ContextUnit | None = None
    try:
        try:
            response = ContextUnit.from_protobuf(
                await ToolExecutionMixin.ExecuteTool(servicer, request, context)
            )
        except asyncio.CancelledError:
            was_cancelled = True
    finally:
        reset_auth_context()

    assert get_active_run_recorder() is previous_recorder
    assert get_active_runtime_evidence_identity() is previous_identity
    assert get_active_model_io_capture() is previous_capture
    assert get_current_access_token() is previous_token
    assert get_active_budget_manager() is previous_budget
    assert get_active_brain_read_run_cache() is previous_cache
    if outer_runtime is not None:
        reset_runtime_evidence(outer_runtime)
    if outer_scope is not None:
        reset_execution_scope(outer_scope)
    if outer_access_ref is not None:
        from contextunity.router.core.context import reset_current_access_token

        reset_current_access_token(outer_access_ref)
    if case.denied is not None or (not token.user_id and case.capture != "disabled"):
        assert context.recorded_code == grpc.StatusCode.PERMISSION_DENIED
        assert attempts == []
        assert written_users == []
        assert effects == []
        return
    if not case.gate:
        assert context.recorded_code is None
        assert response is not None
        assert "output" in response.payload
        assert attempts == []
        assert effects == []
        return

    expected_attempts = 2 if case.persistence != "ok" else 1
    assert len(attempts) == expected_attempts
    assert written_users == [token.user_id] * expected_attempts
    snapshot = attempts[0]
    assert all(item is snapshot for item in attempts)
    assert snapshot.identity.trace_id == TRACE_ID
    assert snapshot.identity.tenant_id == "tenant-test"
    assert snapshot.identity.project_id == "tenant-test"
    assert snapshot.identity.principal_id == (token.user_id or token.token_id)
    assert snapshot.identity.registration_hash is not None
    assert snapshot.identity.registration_hash.value == "d" * 64
    assert snapshot.duration_ms >= 0
    expected_status = "cancelled" if case.cancelled else "failed" if case.malformed else "succeeded"
    expected_reason = (
        "cancelled" if case.cancelled else "failed" if case.malformed else "verified_success"
    )
    assert snapshot.terminal_status == expected_status
    assert snapshot.terminal_reason.value == expected_reason
    assert "auth:verified-token" in snapshot.provenance
    assert "auth:verified" in snapshot.security_flags
    assert snapshot.prompt_evidence
    assert all(
        evidence.redacted_preview == USER_PROMPT_REDACTED_PREVIEW
        for evidence in snapshot.prompt_evidence
    )
    assert SECRET_CANARY not in repr(snapshot)
    with pytest.raises(FrozenInstanceError):
        setattr(snapshot, "duration_ms", 1)

    if case.malformed:
        assert context.recorded_code == grpc.StatusCode.UNAVAILABLE
        assert context.recorded_details is not None
        assert "Classification tool input failed validation" in context.recorded_details
    elif case.cancelled:
        assert was_cancelled
        assert context.recorded_code is None
        assert response is None
    elif case.persistence != "ok":
        assert context.recorded_code == grpc.StatusCode.INTERNAL
        assert context.recorded_details is not None
        assert "TRACE_PERSISTENCE_UNAVAILABLE" in context.recorded_details
        assert response is not None
        assert "output" not in response.payload
    else:
        assert response is not None
        assert context.recorded_code is None
        assert "output" in response.payload
    if case.persistence == "ok":
        assert effects == ["persist", "receipt", "export"]
    else:
        assert effects == ["persist", "persist"]


pytestmark = pytest.mark.ordinary
