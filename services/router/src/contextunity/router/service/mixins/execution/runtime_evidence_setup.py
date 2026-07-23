"""Central gate and request context for Router runtime evidence."""

from __future__ import annotations

from contextvars import ContextVar, Token
from dataclasses import dataclass, replace
from uuid import UUID

from contextunity.core import ContextToken
from contextunity.core.exceptions import SecurityError
from contextunity.core.manifest.models import ModelIOEvidenceConfig
from contextunity.core.types import is_object_dict
from langchain_core.callbacks.base import BaseCallbackHandler

from contextunity.router.core.config import get_core_config
from contextunity.router.cortex.brain_reads.run_cache import (
    BrainReadRunCache,
    install_brain_read_run_cache,
    reset_brain_read_run_cache,
)
from contextunity.router.cortex.router_censor_config import resolve_graph_run_control_policy
from contextunity.router.cortex.router_censor_runtime import RouterCensorRuntime
from contextunity.router.cortex.router_chronos import RouterChronos
from contextunity.router.cortex.types import RegisteredProjectConfig
from contextunity.router.modules.models.model_io_capture import (
    ModelIOCaptureSelection,
    ModelIOProjectionBuffer,
)
from contextunity.router.modules.observability.auto_tracer import BrainAutoTracer
from contextunity.router.modules.observability.external_telemetry import (
    OssDirectExporterEnvelope,
    TelemetryTransportSelection,
    resolve_oss_direct_selection,
    resolve_transport_selection,
)
from contextunity.router.modules.observability.run_evidence import EvidenceHash, ExecutionIdentity
from contextunity.router.modules.observability.run_recorder_port import RunRecorder
from contextunity.router.modules.observability.runtime_run_recorder import (
    RuntimeRunRecorder,
)
from contextunity.router.service.mixins.execution.runtime_evidence_identity import (
    resolve_runtime_evidence_identity,
)
from contextunity.router.service.mixins.execution.types import ExecutionMetadata

_active_run_recorder: ContextVar[RunRecorder | None] = ContextVar(
    "runtime_evidence_run_recorder",
    default=None,
)
_active_runtime_evidence_identity: ContextVar[ExecutionIdentity | None] = ContextVar(
    "runtime_evidence_identity",
    default=None,
)
_active_task_dag_lifecycle: ContextVar[bool] = ContextVar(
    "runtime_evidence_task_dag_lifecycle",
    default=False,
)
_active_router_chronos: ContextVar[RouterChronos | None] = ContextVar(
    "runtime_evidence_router_chronos",
    default=None,
)
_active_router_censor: ContextVar[RouterCensorRuntime | None] = ContextVar(
    "runtime_evidence_router_censor",
    default=None,
)
_active_model_io_capture: ContextVar[ModelIOCaptureSelection] = ContextVar(
    "runtime_evidence_model_io_capture",
    default=ModelIOCaptureSelection(),
)
_active_model_io_projection_buffer: ContextVar[ModelIOProjectionBuffer | None] = ContextVar(
    "runtime_evidence_model_io_projection_buffer",
    default=None,
)
_active_secured_node_attempt: ContextVar[UUID | None] = ContextVar(
    "runtime_evidence_secured_node_attempt",
    default=None,
)


@dataclass(frozen=True, slots=True)
class RuntimeEvidenceSetup:
    """Resolved callback, metadata, and request-context state for one run."""

    metadata: ExecutionMetadata
    callbacks: list[BaseCallbackHandler]
    auto_tracer: BrainAutoTracer
    run_recorder: RuntimeRunRecorder | None
    context_token: Token[RunRecorder | None] | None
    brain_read_cache: BrainReadRunCache | None = None
    brain_read_cache_token: Token[BrainReadRunCache | None] | None = None
    identity_context_token: Token[ExecutionIdentity | None] | None = None
    task_dag_context_token: Token[bool] | None = None
    chronos_context_token: Token[RouterChronos | None] | None = None
    router_censor: RouterCensorRuntime | None = None
    censor_context_token: Token[RouterCensorRuntime | None] | None = None
    model_io_context_token: Token[ModelIOCaptureSelection] | None = None
    model_io_projection_context_token: Token[ModelIOProjectionBuffer | None] | None = None
    model_io_projection_buffer: ModelIOProjectionBuffer | None = None
    telemetry_selection: TelemetryTransportSelection | None = None


def get_active_run_recorder() -> RunRecorder | None:
    """Return the active typed recorder for nested runtime adapters."""
    return _active_run_recorder.get()


def get_active_runtime_evidence_identity() -> ExecutionIdentity | None:
    """Return the ingress-resolved identity for trusted nested evidence adapters."""
    return _active_runtime_evidence_identity.get()


def get_active_model_io_capture() -> ModelIOCaptureSelection:
    """Return the once-per-run protected model-I/O capture decision."""
    return _active_model_io_capture.get()


def get_active_model_io_projection_buffer() -> ModelIOProjectionBuffer | None:
    """Return the request-scoped redacted external projection buffer."""
    return _active_model_io_projection_buffer.get()


def task_dag_lifecycle_enabled() -> bool:
    """Return the once-per-run C0 Task-DAG enrichment decision."""
    return _active_task_dag_lifecycle.get()


def get_active_router_chronos() -> RouterChronos | None:
    """Return the one ingress-resolved RouterChronos projection for this run."""
    return _active_router_chronos.get()


def get_active_router_censor() -> RouterCensorRuntime | None:
    """Return the one ingress-resolved RouterCensor runtime for this run."""
    return _active_router_censor.get()


def get_active_secured_node_attempt() -> UUID | None:
    """Return the secured node attempt that owns nested model/tool callbacks."""
    return _active_secured_node_attempt.get()


def set_active_secured_node_attempt(attempt_id: UUID) -> Token[UUID | None]:
    """Scope nested callbacks to one Router-owned node attempt."""
    return _active_secured_node_attempt.set(attempt_id)


def reset_active_secured_node_attempt(token: Token[UUID | None]) -> None:
    """Restore the enclosing secured node-attempt scope."""
    _active_secured_node_attempt.reset(token)


def _baseline_tracer_index(
    callbacks: list[BaseCallbackHandler],
    baseline_tracer: BrainAutoTracer,
) -> int:
    if any(isinstance(callback, RuntimeRunRecorder) for callback in callbacks):
        raise SecurityError("Runtime evidence callbacks already contain a run recorder")
    matches = [index for index, callback in enumerate(callbacks) if callback is baseline_tracer]
    if len(matches) != 1:
        raise SecurityError("Runtime evidence setup requires exactly one baseline tracer callback")
    if any(
        isinstance(callback, BrainAutoTracer) and callback is not baseline_tracer
        for callback in callbacks
    ):
        raise SecurityError("Runtime evidence setup rejects a second baseline tracer callback")
    return matches[0]


def _trusted_registration_hash(value: object) -> EvidenceHash:
    if value is None:
        raise SecurityError("Runtime evidence requires a trusted registration hash")
    if not isinstance(value, str):
        raise SecurityError("Runtime evidence requires a trusted registration hash")
    try:
        return EvidenceHash(value)
    except ValueError as exc:
        raise SecurityError("Runtime evidence requires a trusted registration hash") from exc


def _reject_authority_metadata_overrides(
    metadata: ExecutionMetadata,
    *,
    tenant_id: str,
    project_id: str,
    graph_id: str,
    trace_id: UUID,
) -> None:
    trusted_values = (
        ("tenant_id", metadata.get("tenant_id"), tenant_id),
        ("project_id", metadata.get("project_id"), project_id),
        ("graph_name", metadata.get("graph_name"), graph_id),
        ("trace_id", metadata.get("trace_id"), str(trace_id)),
    )
    for field_name, supplied, trusted in trusted_values:
        if supplied is not None and supplied != trusted:
            raise SecurityError(f"Runtime evidence rejects conflicting {field_name} metadata")
    if metadata.get("run_id") is not None:
        raise SecurityError("Runtime evidence rejects caller-supplied run_id metadata")
    if metadata.get("registration_hash") is not None:
        raise SecurityError("Runtime evidence rejects caller-supplied registration_hash metadata")
    for field_name in ("verdict", "control_policy", "verifier_ref", "mid_exec_enabled"):
        if metadata.get(field_name) is not None:
            raise SecurityError(f"Runtime evidence rejects caller-supplied {field_name} metadata")


def _resolve_telemetry_selection(
    *,
    project_id: str,
    project_config: RegisteredProjectConfig,
    metadata: ExecutionMetadata,
) -> TelemetryTransportSelection:
    settings = get_core_config().observability_export
    observability = project_config.get("observability", {})
    tracing = observability.get("tracing")
    transport = tracing.get("transport", "disabled") if is_object_dict(tracing) else "disabled"
    envelope_raw = metadata.get("oss_direct_exporter")
    if transport == "oss_direct":
        if envelope_raw is None:
            raise SecurityError(
                "OSS-direct telemetry requires an authenticated connection envelope"
            )
        try:
            envelope = OssDirectExporterEnvelope.model_validate(envelope_raw)
            return resolve_oss_direct_selection(
                authenticated_project_id=project_id,
                envelope=envelope,
                settings=settings,
            )
        except ValueError as exc:
            raise SecurityError("OSS-direct telemetry envelope is rejected") from exc
    if envelope_raw is not None:
        raise SecurityError("OSS-direct telemetry envelope requires OSS-direct project transport")
    try:
        return resolve_transport_selection(
            project_id=project_id,
            project_config=project_config,
            settings=settings,
        )
    except ValueError as exc:
        raise SecurityError("project telemetry selection is rejected") from exc


def _resolve_model_io_capture(
    project_config: RegisteredProjectConfig,
) -> ModelIOCaptureSelection:
    observability = project_config.get("observability", {})
    tracing = observability.get("tracing") if is_object_dict(observability) else None
    model_io = tracing.get("model_io") if is_object_dict(tracing) else None
    try:
        policy = ModelIOEvidenceConfig.model_validate(model_io if is_object_dict(model_io) else {})
    except ValueError as exc:
        raise SecurityError("project model-I/O capture policy is rejected") from exc
    if policy.capture == "disabled":
        return ModelIOCaptureSelection()
    settings = get_core_config().observability_export.protected_model_io
    try:
        _ = settings.lifecycle_profile(policy.lifecycle_profile_id)
    except ValueError as exc:
        raise SecurityError("project artifact lifecycle profile is rejected") from exc
    available = settings.protector == "shield_rpc"
    if policy.failure_policy == "required" and not available:
        raise SecurityError("required model-I/O protector is unavailable")
    return ModelIOCaptureSelection(
        capture="brain_protected",
        failure_policy=policy.failure_policy,
        lifecycle_profile_id=policy.lifecycle_profile_id,
        available=available,
        max_part_bytes=settings.max_part_bytes,
        max_total_bytes=settings.max_total_bytes,
        max_parts=settings.max_parts,
        external_projection=policy.external_projection,
    )


def setup_runtime_evidence(
    *,
    token: ContextToken,
    tenant_id: str,
    graph_id: str,
    trace_id: UUID,
    project_config: RegisteredProjectConfig,
    metadata: ExecutionMetadata,
    callbacks: list[BaseCallbackHandler],
    baseline_tracer: BrainAutoTracer,
) -> RuntimeEvidenceSetup:
    """Preserve the baseline callback or activate the sole runtime recorder."""
    core_config = get_core_config()
    project_id = project_config.get("project_id")
    model_io_selection = _resolve_model_io_capture(project_config)
    if not core_config.runtime_evidence_v1:
        telemetry_selection = (
            _resolve_telemetry_selection(
                project_id=project_id,
                project_config=project_config,
                metadata=metadata,
            )
            if isinstance(project_id, str) and project_id
            else None
        )
        if telemetry_selection is not None and telemetry_selection.transport in (
            "exporter_profile",
            "oss_direct",
        ):
            raise SecurityError("external exporter profiles require runtime evidence")
        if model_io_selection.capture != "disabled":
            raise SecurityError("protected model-I/O capture requires runtime evidence")
        brain_read_cache, brain_read_cache_token = install_brain_read_run_cache()
        return RuntimeEvidenceSetup(
            metadata=metadata,
            callbacks=callbacks,
            auto_tracer=baseline_tracer,
            run_recorder=None,
            context_token=None,
            brain_read_cache=brain_read_cache,
            brain_read_cache_token=brain_read_cache_token,
            identity_context_token=None,
            task_dag_context_token=None,
            chronos_context_token=None,
            telemetry_selection=telemetry_selection,
        )
    if not isinstance(project_id, str) or not project_id:
        raise SecurityError("Runtime evidence requires a trusted registered project id")
    telemetry_selection = _resolve_telemetry_selection(
        project_id=project_id,
        project_config=project_config,
        metadata=metadata,
    )
    if model_io_selection.external_projection == "redacted":
        profile = telemetry_selection.profile
        if profile is None or profile.content_projection != "redacted":
            raise SecurityError("redacted model-I/O projection exceeds the C0 exporter ceiling")
        model_io_selection = replace(
            model_io_selection,
            max_projection_bytes=profile.max_content_projection_bytes,
        )
    registration_hash = _trusted_registration_hash(project_config.get("registration_hash"))
    _reject_authority_metadata_overrides(
        metadata,
        tenant_id=tenant_id,
        project_id=project_id,
        graph_id=graph_id,
        trace_id=trace_id,
    )

    tracer_index = _baseline_tracer_index(callbacks, baseline_tracer)
    identity, correlation = resolve_runtime_evidence_identity(
        token=token,
        tenant_id=tenant_id,
        project_id=project_id,
        graph_id=graph_id,
        trace_id=trace_id,
        registration_hash=registration_hash,
    )
    runtime_recorder = RuntimeRunRecorder(identity, correlation)

    runtime_callbacks = list(callbacks)
    runtime_callbacks[tracer_index] = runtime_recorder
    trusted_metadata = metadata.copy()
    trusted_metadata.pop("oss_direct_exporter", None)
    trusted_metadata["project_id"] = identity.project_id
    trusted_metadata["graph_name"] = identity.graph_id
    trusted_metadata["run_id"] = str(identity.run_id)
    trusted_metadata["trace_id"] = str(identity.trace_id)
    if identity.registration_hash is None:
        raise SecurityError("Runtime evidence requires a trusted registration hash")
    trusted_metadata["registration_hash"] = identity.registration_hash.value

    task_dag_enabled = core_config.task_dag_lifecycle_v1
    control_policy = resolve_graph_run_control_policy(
        c0=core_config.verdict,
        project_config=project_config,
        graph_id=identity.graph_id,
    )
    if control_policy is not None and not task_dag_enabled:
        raise SecurityError("mid-exec verdict requires the secured Task-DAG lifecycle")
    if core_config.verdict.final_enabled and control_policy is None:
        raise SecurityError("final verdict requires the resolved secured RouterCensor policy")
    router_censor = (
        RouterCensorRuntime(
            policy=control_policy,
            identity=identity,
            recorder=runtime_recorder,
        )
        if control_policy is not None
        else None
    )

    context_token = _active_run_recorder.set(runtime_recorder)
    identity_context_token = _active_runtime_evidence_identity.set(identity)
    model_io_context_token = _active_model_io_capture.set(model_io_selection)
    model_io_projection_buffer = (
        ModelIOProjectionBuffer() if model_io_selection.external_projection == "redacted" else None
    )
    model_io_projection_context_token = _active_model_io_projection_buffer.set(
        model_io_projection_buffer
    )
    task_dag_context_token = _active_task_dag_lifecycle.set(task_dag_enabled)
    censor_context_token = _active_router_censor.set(router_censor)
    chronos_context_token: Token[RouterChronos | None] | None = None
    if task_dag_enabled:
        chronos_settings = core_config.task_dag_chronos
        chronos_context_token = _active_router_chronos.set(
            RouterChronos(
                run_id=identity.run_id,
                max_wall_time_seconds=chronos_settings.max_wall_time_seconds,
                max_node_attempts=chronos_settings.max_node_attempts,
                max_graph_cycles=chronos_settings.max_graph_cycles,
                recorder=runtime_recorder,
            )
        )
    brain_read_cache, brain_read_cache_token = install_brain_read_run_cache()
    return RuntimeEvidenceSetup(
        metadata=trusted_metadata,
        callbacks=runtime_callbacks,
        auto_tracer=runtime_recorder,
        run_recorder=runtime_recorder,
        context_token=context_token,
        brain_read_cache=brain_read_cache,
        brain_read_cache_token=brain_read_cache_token,
        identity_context_token=identity_context_token,
        task_dag_context_token=task_dag_context_token,
        chronos_context_token=chronos_context_token,
        router_censor=router_censor,
        censor_context_token=censor_context_token,
        model_io_context_token=model_io_context_token,
        model_io_projection_context_token=model_io_projection_context_token,
        model_io_projection_buffer=model_io_projection_buffer,
        telemetry_selection=telemetry_selection,
    )


def reset_runtime_evidence(setup: RuntimeEvidenceSetup) -> None:
    """Restore the previous nested-adapter recorder context after execution."""
    cache = setup.brain_read_cache
    cache_token = setup.brain_read_cache_token
    if cache is not None and cache_token is not None:
        reset_brain_read_run_cache(cache, cache_token)
    token = setup.context_token
    if token is None:
        return
    current = _active_run_recorder.get()
    if current is setup.run_recorder:
        _active_run_recorder.reset(token)
        identity_token = setup.identity_context_token
        if identity_token is not None:
            _active_runtime_evidence_identity.reset(identity_token)
        censor = setup.router_censor
        if censor is not None:
            censor.reset()
        censor_token = setup.censor_context_token
        if censor_token is not None:
            _active_router_censor.reset(censor_token)
        chronos_token = setup.chronos_context_token
        if chronos_token is not None:
            _active_router_chronos.reset(chronos_token)
        task_dag_token = setup.task_dag_context_token
        if task_dag_token is not None:
            _active_task_dag_lifecycle.reset(task_dag_token)
        model_io_token = setup.model_io_context_token
        if model_io_token is not None:
            _active_model_io_capture.reset(model_io_token)
        projection_token = setup.model_io_projection_context_token
        if projection_token is not None:
            _active_model_io_projection_buffer.reset(projection_token)
        return
    previous = token.old_value
    if previous is Token.MISSING:
        if current is None:
            return
    elif current is previous:
        return
    raise RuntimeError("runtime evidence context does not match current or restored recorder")


__all__ = [
    "RuntimeEvidenceSetup",
    "get_active_model_io_capture",
    "get_active_model_io_projection_buffer",
    "get_active_router_censor",
    "get_active_router_chronos",
    "get_active_secured_node_attempt",
    "get_active_runtime_evidence_identity",
    "get_active_run_recorder",
    "task_dag_lifecycle_enabled",
    "reset_active_secured_node_attempt",
    "reset_runtime_evidence",
    "set_active_secured_node_attempt",
    "setup_runtime_evidence",
]
