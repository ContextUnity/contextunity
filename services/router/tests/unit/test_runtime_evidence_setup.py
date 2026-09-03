"""Tests for central runtime-evidence gate and request setup."""

from __future__ import annotations

from uuid import UUID

import pytest
from contextunity.core import ContextToken, ProjectBound
from contextunity.core.exceptions import SecurityError
from contextunity.core.sdk.execution_trace_artifacts import (
    ExecutionTraceArtifactLifecycleProfile,
    ProtectedModelIOSettings,
)
from langchain_core.callbacks.base import BaseCallbackHandler

from contextunity.router.core.config import (
    ExporterProfile,
    ObservabilityExportSettings,
    RouterConfig,
    VerdictSettings,
)
from contextunity.router.cortex.brain_reads.run_cache import get_active_brain_read_run_cache
from contextunity.router.cortex.types import RegisteredProjectConfig
from contextunity.router.modules.observability.auto_tracer import BrainAutoTracer
from contextunity.router.modules.observability.run_evidence import TerminalReason
from contextunity.router.modules.observability.runtime_run_recorder import (
    RuntimeRunRecorder,
)
from contextunity.router.service.mixins.execution import runtime_evidence_setup
from contextunity.router.service.mixins.execution.runtime_evidence_setup import (
    get_active_model_io_capture,
    get_active_model_io_projection_buffer,
    get_active_router_censor,
    get_active_router_chronos,
    get_active_run_recorder,
    get_active_runtime_evidence_identity,
    reset_runtime_evidence,
    setup_runtime_evidence,
    task_dag_lifecycle_enabled,
)
from contextunity.router.service.mixins.execution.types import ExecutionMetadata

TRACE_ID = UUID("aaaaaaaa-aaaa-4aaa-8aaa-aaaaaaaaaaaa")


def _token() -> ContextToken:
    return ContextToken(
        token_id="token-1",
        user_id="user-1",
        project_binding=ProjectBound("project-1"),
        allowed_tenants=("tenant-1",),
    )


def _project_config() -> RegisteredProjectConfig:
    return {"project_id": "project-1", "registration_hash": "c" * 64}


def _set_gate(
    monkeypatch: pytest.MonkeyPatch,
    *,
    enabled: bool,
    task_dag_enabled: bool = False,
) -> None:
    config = RouterConfig(
        runtime_evidence_v1=enabled,
        task_dag_lifecycle_v1=task_dag_enabled,
    )
    monkeypatch.setattr(runtime_evidence_setup, "get_core_config", lambda: config)


def test_gate_off_preserves_legacy_objects(monkeypatch: pytest.MonkeyPatch) -> None:
    _set_gate(monkeypatch, enabled=False)
    tracer = BrainAutoTracer()
    callbacks: list[BaseCallbackHandler] = [tracer]
    metadata: ExecutionMetadata = {"project_id": "spoofed"}

    setup = setup_runtime_evidence(
        token=_token(),
        tenant_id="tenant-1",
        graph_id="project:project-1:graph-1",
        trace_id=TRACE_ID,
        project_config={},
        metadata=metadata,
        callbacks=callbacks,
        baseline_tracer=tracer,
    )

    assert setup.callbacks is callbacks
    assert setup.auto_tracer is tracer
    assert setup.metadata is metadata
    assert setup.run_recorder is None
    assert setup.context_token is None
    assert setup.identity_context_token is None
    assert get_active_run_recorder() is None
    assert get_active_runtime_evidence_identity() is None
    assert task_dag_lifecycle_enabled() is False
    assert get_active_router_chronos() is None
    assert get_active_brain_read_run_cache() is None
    reset_runtime_evidence(setup)
    assert get_active_brain_read_run_cache() is None


def test_oss_direct_requires_exact_c0_project_and_strips_connection_secret(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    config = RouterConfig(
        runtime_evidence_v1=True,
        observability_export=ObservabilityExportSettings(
            single_project_oss_direct=True,
            single_project_id="project-1",
            oss_direct_allowed_hosts=("otlp.example",),
        ),
    )
    monkeypatch.setattr(runtime_evidence_setup, "get_core_config", lambda: config)
    tracer = BrainAutoTracer()
    project = _project_config()
    project["observability"] = {"tracing": {"transport": "oss_direct"}}
    secret = "Basic connection-only-secret"

    setup = setup_runtime_evidence(
        token=_token(),
        tenant_id="tenant-1",
        graph_id="project:project-1:graph-1",
        trace_id=TRACE_ID,
        project_config=project,
        metadata={
            "oss_direct_exporter": {
                "project_id": "project-1",
                "endpoint": "https://otlp.example/api/public/otel/v1/traces",
                "authorization": secret,
            }
        },
        callbacks=[tracer],
        baseline_tracer=tracer,
    )
    try:
        selection = setup.telemetry_selection
        assert selection is not None
        assert selection.model_dump(mode="json") == {
            "transport": "oss_direct",
            "project_id": "project-1",
            "profile": {
                "profile_id": "oss_direct",
                "transport": "otlp_http",
                "endpoint": "https://otlp.example/api/public/otel/v1/traces",
                "credential_env": None,
                "allowed_projects": ["project-1"],
                "sample_ratio": 1.0,
                "queue_size": 64,
                "batch_size": 16,
                "timeout_seconds": 5.0,
                "flush_timeout_seconds": 10.0,
                "max_export_attempts": 2,
                "circuit_failure_threshold": 3,
                "circuit_reset_seconds": 30.0,
                "allow_insecure_localhost": True,
                "allow_private_network": False,
                "content_projection": "none",
                "max_content_projection_bytes": 32_768,
            },
            "sample_ratio": 1.0,
            "ephemeral_credential": "**********",
        }
        assert selection.ephemeral_credential is not None
        assert selection.ephemeral_credential.get_secret_value() == secret
        assert "oss_direct_exporter" not in setup.metadata
    finally:
        reset_runtime_evidence(setup)

    denied_config = RouterConfig(runtime_evidence_v1=True)
    monkeypatch.setattr(runtime_evidence_setup, "get_core_config", lambda: denied_config)
    with pytest.raises(SecurityError, match="OSS-direct telemetry envelope is rejected"):
        setup_runtime_evidence(
            token=_token(),
            tenant_id="tenant-1",
            graph_id="project:project-1:graph-1",
            trace_id=TRACE_ID,
            project_config=project,
            metadata={
                "oss_direct_exporter": {
                    "project_id": "project-1",
                    "endpoint": "https://otlp.example/api/public/otel/v1/traces",
                    "authorization": secret,
                }
            },
            callbacks=[BrainAutoTracer()],
            baseline_tracer=BrainAutoTracer(),
        )


def test_gate_on_replaces_exact_tracer_and_sets_trusted_metadata(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    _set_gate(monkeypatch, enabled=True)
    other_callback = BaseCallbackHandler()
    tracer = BrainAutoTracer()
    callbacks: list[BaseCallbackHandler] = [other_callback, tracer]

    setup = setup_runtime_evidence(
        token=_token(),
        tenant_id="tenant-1",
        graph_id="project:project-1:graph-1",
        trace_id=TRACE_ID,
        project_config=_project_config(),
        metadata={
            "tenant_id": "tenant-1",
            "project_id": "project-1",
            "graph_name": "project:project-1:graph-1",
            "trace_id": str(TRACE_ID),
        },
        callbacks=callbacks,
        baseline_tracer=tracer,
    )
    try:
        assert setup.callbacks[0] is other_callback
        assert isinstance(setup.callbacks[1], RuntimeRunRecorder)
        assert setup.callbacks[1] is setup.auto_tracer
        assert setup.callbacks[1] is setup.run_recorder
        assert tracer not in setup.callbacks
        assert sum(isinstance(callback, RuntimeRunRecorder) for callback in setup.callbacks) == 1
        assert setup.metadata.get("project_id") == "project-1"
        assert setup.metadata.get("graph_name") == "project:project-1:graph-1"
        assert setup.metadata.get("run_id")
        assert setup.metadata.get("trace_id") == str(TRACE_ID)
        assert get_active_run_recorder() is setup.run_recorder
        identity = get_active_runtime_evidence_identity()
        assert identity is not None
        assert identity.tenant_id == "tenant-1"
        assert task_dag_lifecycle_enabled() is False
        assert get_active_router_chronos() is None
        run_recorder = setup.run_recorder
        assert run_recorder is not None
        terminal = run_recorder.close(
            terminal_status="succeeded",
            terminal_reason=TerminalReason.VERIFIED_SUCCESS,
        )
        assert terminal.identity.registration_hash is not None
        assert terminal.identity.registration_hash.value == "c" * 64
    finally:
        reset_runtime_evidence(setup)

    assert get_active_run_recorder() is None
    assert get_active_runtime_evidence_identity() is None
    assert task_dag_lifecycle_enabled() is False
    assert get_active_router_chronos() is None


def test_mid_exec_verdict_policy_is_resolved_once_and_reset(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    config = RouterConfig(
        runtime_evidence_v1=True,
        task_dag_lifecycle_v1=True,
        verdict=VerdictSettings(mid_exec_enabled=True),
    )
    monkeypatch.setattr(runtime_evidence_setup, "get_core_config", lambda: config)
    tracer = BrainAutoTracer()
    project = _project_config()
    project["graph"] = {
        "graph-1": {
            "config": {
                "verdict": {
                    "verifier_ref": "node:deterministic_verifier",
                    "max_node_attempts": 8,
                }
            },
            "nodes": [{"name": "deterministic_verifier", "type": "function"}],
        }
    }

    setup = setup_runtime_evidence(
        token=_token(),
        tenant_id="tenant-1",
        graph_id="project:project-1:graph-1",
        trace_id=TRACE_ID,
        project_config=project,
        metadata={},
        callbacks=[tracer],
        baseline_tracer=tracer,
    )
    assert setup.router_censor is not None
    assert get_active_router_censor() is setup.router_censor
    assert setup.router_censor.policy.max_node_attempts == 8
    reset_runtime_evidence(setup)
    assert get_active_router_censor() is None


def test_task_dag_gate_is_resolved_once_with_the_runtime_identity(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    _set_gate(monkeypatch, enabled=True, task_dag_enabled=True)
    tracer = BrainAutoTracer()
    setup = setup_runtime_evidence(
        token=_token(),
        tenant_id="tenant-1",
        graph_id="project:project-1:graph-1",
        trace_id=TRACE_ID,
        project_config=_project_config(),
        metadata={},
        callbacks=[tracer],
        baseline_tracer=tracer,
    )
    try:
        assert task_dag_lifecycle_enabled() is True
        chronos = get_active_router_chronos()
        assert chronos is not None
        run_recorder = setup.run_recorder
        assert run_recorder is not None
        decisions = run_recorder.control_snapshot().chronos_decisions
        assert tuple(decision.kind for decision in decisions) == (
            "run_started",
            "schedule_eligible",
        )
    finally:
        reset_runtime_evidence(setup)

    assert task_dag_lifecycle_enabled() is False
    assert get_active_router_chronos() is None


@pytest.mark.parametrize(
    "metadata",
    [
        {"tenant_id": "spoofed-tenant"},
        {"project_id": "spoofed-project"},
        {"graph_name": "spoofed-graph"},
        {"trace_id": "spoofed-trace"},
        {"run_id": "caller-run"},
        {"registration_hash": "d" * 64},
        {"verdict": {"mid_exec_enabled": True}},
        {"control_policy": "caller-policy"},
        {"verifier_ref": "node:caller"},
        {"mid_exec_enabled": True},
    ],
)
def test_gate_on_rejects_authority_metadata_overrides(
    monkeypatch: pytest.MonkeyPatch,
    metadata: ExecutionMetadata,
) -> None:
    _set_gate(monkeypatch, enabled=True)
    tracer = BrainAutoTracer()

    with pytest.raises(SecurityError, match="rejects .* metadata"):
        setup_runtime_evidence(
            token=_token(),
            tenant_id="tenant-1",
            graph_id="project:project-1:graph-1",
            trace_id=TRACE_ID,
            project_config=_project_config(),
            metadata=metadata,
            callbacks=[tracer],
            baseline_tracer=tracer,
        )


def test_runtime_evidence_context_reset_is_idempotent_and_nested_safe(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    _set_gate(monkeypatch, enabled=True)
    outer_tracer = BrainAutoTracer()
    outer = setup_runtime_evidence(
        token=_token(),
        tenant_id="tenant-1",
        graph_id="project:project-1:outer",
        trace_id=TRACE_ID,
        project_config=_project_config(),
        metadata={},
        callbacks=[outer_tracer],
        baseline_tracer=outer_tracer,
    )
    inner_tracer = BrainAutoTracer()
    inner = setup_runtime_evidence(
        token=_token(),
        tenant_id="tenant-1",
        graph_id="project:project-1:inner",
        trace_id=UUID("bbbbbbbb-bbbb-4bbb-8bbb-bbbbbbbbbbbb"),
        project_config=_project_config(),
        metadata={},
        callbacks=[inner_tracer],
        baseline_tracer=inner_tracer,
    )

    assert get_active_run_recorder() is inner.run_recorder
    assert get_active_brain_read_run_cache() is None
    inner_identity = get_active_runtime_evidence_identity()
    assert inner_identity is not None
    assert inner_identity.graph_id == "project:project-1:inner"
    reset_runtime_evidence(inner)
    reset_runtime_evidence(inner)
    assert get_active_run_recorder() is outer.run_recorder
    assert get_active_brain_read_run_cache() is None
    outer_identity = get_active_runtime_evidence_identity()
    assert outer_identity is not None
    assert outer_identity.graph_id == "project:project-1:outer"
    reset_runtime_evidence(outer)
    reset_runtime_evidence(outer)
    assert get_active_run_recorder() is None
    assert get_active_runtime_evidence_identity() is None
    assert get_active_brain_read_run_cache() is None


def test_gate_on_rejects_missing_or_duplicate_legacy_callback(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    _set_gate(monkeypatch, enabled=True)
    tracer = BrainAutoTracer()

    callback_sets: tuple[list[BaseCallbackHandler], ...] = ([], [tracer, tracer])
    for callbacks in callback_sets:
        with pytest.raises(SecurityError, match="exactly one baseline tracer"):
            setup_runtime_evidence(
                token=_token(),
                tenant_id="tenant-1",
                graph_id="project:project-1:graph-1",
                trace_id=TRACE_ID,
                project_config=_project_config(),
                metadata={},
                callbacks=callbacks,
                baseline_tracer=tracer,
            )


def test_gate_on_rejects_a_second_baseline_tracer(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    _set_gate(monkeypatch, enabled=True)
    tracer = BrainAutoTracer()

    with pytest.raises(SecurityError, match="second baseline tracer"):
        setup_runtime_evidence(
            token=_token(),
            tenant_id="tenant-1",
            graph_id="project:project-1:graph-1",
            trace_id=TRACE_ID,
            project_config=_project_config(),
            metadata={},
            callbacks=[BrainAutoTracer(), tracer],
            baseline_tracer=tracer,
        )


def test_gate_on_rejects_missing_trusted_project(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    _set_gate(monkeypatch, enabled=True)
    tracer = BrainAutoTracer()

    with pytest.raises(SecurityError, match="trusted registered project"):
        setup_runtime_evidence(
            token=_token(),
            tenant_id="tenant-1",
            graph_id="project:project-1:graph-1",
            trace_id=TRACE_ID,
            project_config={},
            metadata={},
            callbacks=[tracer],
            baseline_tracer=tracer,
        )


def test_gate_on_rejects_malformed_trusted_registration_hash(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    _set_gate(monkeypatch, enabled=True)
    tracer = BrainAutoTracer()
    project_config: RegisteredProjectConfig = {
        "project_id": "project-1",
        "registration_hash": "not-a-digest",
    }

    with pytest.raises(SecurityError, match="trusted registration hash"):
        setup_runtime_evidence(
            token=_token(),
            tenant_id="tenant-1",
            graph_id="project:project-1:graph-1",
            trace_id=TRACE_ID,
            project_config=project_config,
            metadata={},
            callbacks=[tracer],
            baseline_tracer=tracer,
        )


def test_gate_on_rejects_missing_trusted_registration_hash(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    _set_gate(monkeypatch, enabled=True)
    tracer = BrainAutoTracer()
    project_config: RegisteredProjectConfig = {"project_id": "project-1"}

    with pytest.raises(SecurityError, match="trusted registration hash"):
        setup_runtime_evidence(
            token=_token(),
            tenant_id="tenant-1",
            graph_id="project:project-1:graph-1",
            trace_id=TRACE_ID,
            project_config=project_config,
            metadata={},
            callbacks=[tracer],
            baseline_tracer=tracer,
        )


def test_gate_on_rejects_an_existing_runtime_recorder(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    _set_gate(monkeypatch, enabled=True)
    tracer = BrainAutoTracer()
    first = setup_runtime_evidence(
        token=_token(),
        tenant_id="tenant-1",
        graph_id="project:project-1:graph-1",
        trace_id=TRACE_ID,
        project_config=_project_config(),
        metadata={},
        callbacks=[tracer],
        baseline_tracer=tracer,
    )
    try:
        with pytest.raises(SecurityError, match="already contain"):
            setup_runtime_evidence(
                token=_token(),
                tenant_id="tenant-1",
                graph_id="project:project-1:graph-1",
                trace_id=TRACE_ID,
                project_config=_project_config(),
                metadata={},
                callbacks=first.callbacks,
                baseline_tracer=first.auto_tracer,
            )
    finally:
        reset_runtime_evidence(first)


def test_required_model_io_capture_rejects_missing_c0_protector(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    lifecycle = ExecutionTraceArtifactLifecycleProfile(
        profile_id="trace-artifacts-standard",
        hot_for_days=7,
        purge_after_days=365,
    )
    config = RouterConfig(
        runtime_evidence_v1=True,
        observability_export=ObservabilityExportSettings(
            protected_model_io=ProtectedModelIOSettings(
                lifecycle_profiles=(lifecycle,),
            )
        ),
    )
    monkeypatch.setattr(runtime_evidence_setup, "get_core_config", lambda: config)
    tracer = BrainAutoTracer()
    project = _project_config()
    project["observability"] = {
        "tracing": {
            "model_io": {
                "capture": "brain_protected",
                "failure_policy": "required",
                "lifecycle_profile_id": "trace-artifacts-standard",
            }
        }
    }

    with pytest.raises(SecurityError, match="protector is unavailable"):
        setup_runtime_evidence(
            token=_token(),
            tenant_id="tenant-1",
            graph_id="project:project-1:graph-1",
            trace_id=TRACE_ID,
            project_config=project,
            metadata={},
            callbacks=[tracer],
            baseline_tracer=tracer,
        )


def test_redacted_model_io_projection_requires_matching_c0_ceiling(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    lifecycle = ExecutionTraceArtifactLifecycleProfile(
        profile_id="trace-artifacts-standard",
        hot_for_days=7,
        purge_after_days=365,
    )
    profile = ExporterProfile(
        profile_id="otlp_redacted",
        transport="otlp_http",
        endpoint="https://otlp.example/v1/traces",
        allowed_projects=("project-1",),
        content_projection="none",
    )
    config = RouterConfig(
        runtime_evidence_v1=True,
        observability_export=ObservabilityExportSettings(
            profiles=(profile,),
            protected_model_io=ProtectedModelIOSettings(
                protector="shield_rpc",
                lifecycle_profiles=(lifecycle,),
            ),
        ),
    )
    monkeypatch.setattr(runtime_evidence_setup, "get_core_config", lambda: config)
    tracer = BrainAutoTracer()
    project = _project_config()
    project["observability"] = {
        "tracing": {
            "transport": "exporter_profile",
            "profile_id": "otlp_redacted",
            "model_io": {
                "capture": "brain_protected",
                "failure_policy": "required",
                "lifecycle_profile_id": "trace-artifacts-standard",
                "external_projection": "redacted",
            },
        }
    }

    with pytest.raises(SecurityError, match="exceeds the C0 exporter ceiling"):
        setup_runtime_evidence(
            token=_token(),
            tenant_id="tenant-1",
            graph_id="project:project-1:graph-1",
            trace_id=TRACE_ID,
            project_config=project,
            metadata={},
            callbacks=[tracer],
            baseline_tracer=tracer,
        )


def test_redacted_model_io_projection_buffer_is_request_scoped(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    lifecycle = ExecutionTraceArtifactLifecycleProfile(
        profile_id="trace-artifacts-standard",
        hot_for_days=7,
        purge_after_days=365,
    )
    profile = ExporterProfile(
        profile_id="otlp_redacted",
        transport="otlp_http",
        endpoint="https://otlp.example/v1/traces",
        allowed_projects=("project-1",),
        content_projection="redacted",
        max_content_projection_bytes=12_345,
    )
    config = RouterConfig(
        runtime_evidence_v1=True,
        observability_export=ObservabilityExportSettings(
            profiles=(profile,),
            protected_model_io=ProtectedModelIOSettings(
                protector="shield_rpc",
                lifecycle_profiles=(lifecycle,),
            ),
        ),
    )
    monkeypatch.setattr(runtime_evidence_setup, "get_core_config", lambda: config)
    tracer = BrainAutoTracer()
    project = _project_config()
    project["observability"] = {
        "tracing": {
            "transport": "exporter_profile",
            "profile_id": "otlp_redacted",
            "model_io": {
                "capture": "brain_protected",
                "failure_policy": "required",
                "lifecycle_profile_id": "trace-artifacts-standard",
                "external_projection": "redacted",
            },
        }
    }

    setup = setup_runtime_evidence(
        token=_token(),
        tenant_id="tenant-1",
        graph_id="project:project-1:graph-1",
        trace_id=TRACE_ID,
        project_config=project,
        metadata={},
        callbacks=[tracer],
        baseline_tracer=tracer,
    )
    assert get_active_model_io_projection_buffer() is setup.model_io_projection_buffer
    assert get_active_model_io_capture().max_projection_bytes == 12_345
    reset_runtime_evidence(setup)
    assert get_active_model_io_projection_buffer() is None


def test_model_io_capture_is_resolved_once_and_reset(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    lifecycle = ExecutionTraceArtifactLifecycleProfile(
        profile_id="trace-artifacts-standard",
        hot_for_days=7,
        purge_after_days=365,
    )
    config = RouterConfig(
        runtime_evidence_v1=True,
        observability_export=ObservabilityExportSettings(
            protected_model_io=ProtectedModelIOSettings(
                protector="shield_rpc",
                lifecycle_profiles=(lifecycle,),
            )
        ),
    )
    monkeypatch.setattr(runtime_evidence_setup, "get_core_config", lambda: config)
    tracer = BrainAutoTracer()
    project = _project_config()
    project["observability"] = {
        "tracing": {
            "model_io": {
                "capture": "brain_protected",
                "failure_policy": "best_effort",
                "lifecycle_profile_id": "trace-artifacts-standard",
            }
        }
    }

    setup = setup_runtime_evidence(
        token=_token(),
        tenant_id="tenant-1",
        graph_id="project:project-1:graph-1",
        trace_id=TRACE_ID,
        project_config=project,
        metadata={},
        callbacks=[tracer],
        baseline_tracer=tracer,
    )
    assert get_active_model_io_capture().capture == "brain_protected"
    assert get_active_model_io_capture().failure_policy == "best_effort"
    reset_runtime_evidence(setup)
    assert get_active_model_io_capture().capture == "disabled"


pytestmark = pytest.mark.ordinary
