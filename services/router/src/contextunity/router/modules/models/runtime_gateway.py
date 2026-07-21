"""Runtime resolver for model invocations without a LangChain callback."""

from __future__ import annotations

from contextunity.router.cortex.udb_reporter import report_model_invocation_failure_evidence
from contextunity.router.service.mixins.execution.runtime_evidence_setup import (
    get_active_model_io_capture,
    get_active_model_io_projection_buffer,
    get_active_run_recorder,
    get_active_runtime_evidence_identity,
    get_active_secured_node_attempt,
)

from ..observability.run_evidence import ExecutionIdentity
from ..observability.run_recorder_port import RunRecorder
from .invocation_gateway import (
    CompositeModelInvocationObserver,
    InvocationAttempt,
    ModelInvocationGateway,
    ModelInvocationObserver,
    RunRecorderModelInvocationObserver,
    SafeModelTelemetryRecord,
)
from .model_io_capture import BrainProtectedModelIOObserver
from .types import ModelRequest, ModelResponse


class RuntimeModelInvocationUdbObserver(ModelInvocationObserver):
    """Report only trusted failed provider attempts to UDB and the sole recorder."""

    def __init__(self, *, identity: ExecutionIdentity, recorder: RunRecorder) -> None:
        self._identity = identity
        self._recorder = recorder
        self._child_invocation_ids: set[str] = set()

    async def on_started(self, attempt: InvocationAttempt, request: ModelRequest) -> None:
        _ = request
        if attempt.parent_attempt_id is not None:
            self._child_invocation_ids.add(str(attempt.invocation_id))

    async def on_succeeded(
        self,
        record: SafeModelTelemetryRecord,
        response: ModelResponse,
    ) -> None:
        _ = record, response

    async def on_failed(self, record: SafeModelTelemetryRecord) -> None:
        if record.status != "failed" or record.fault_class is None:
            return
        if (
            record.record_scope == "logical_invocation"
            and str(record.invocation_id) in self._child_invocation_ids
        ):
            return
        fault_ref = await report_model_invocation_failure_evidence(
            identity=self._identity,
            attempt_id=record.attempt_id,
            model_key=record.model_key,
            error_code=record.error_code or "provider_error",
            fault_class=record.fault_class,
            secured_attempt_id=get_active_secured_node_attempt(),
        )
        if fault_ref is not None:
            self._recorder.record_fault(fault_ref=fault_ref)

    def fallback_provider_attempt_observer(self) -> ModelInvocationObserver:
        """Fallback child failures remain UDB-visible under the same identity."""
        return self


def create_runtime_model_invocation_gateway() -> ModelInvocationGateway:
    """Pin guidance and attach the request's sole recorder when one is active."""
    from .agentic_guidance import create_agentic_guidance_policy

    guidance_policy = create_agentic_guidance_policy()
    recorder = get_active_run_recorder()
    if recorder is None:
        return ModelInvocationGateway(guidance_policy)
    identity = get_active_runtime_evidence_identity()
    recorder_observer = RunRecorderModelInvocationObserver(recorder)
    if identity is None:
        return ModelInvocationGateway(guidance_policy, recorder_observer)
    observers: list[ModelInvocationObserver] = []
    capture = get_active_model_io_capture()
    if capture.capture == "brain_protected":
        from contextunity.core.sdk.clients.brain import BrainClient

        from contextunity.router.core.brain_token import get_brain_service_token

        observers.append(
            BrainProtectedModelIOObserver(
                identity=identity,
                recorder=recorder,
                client=BrainClient(
                    token=get_brain_service_token(allowed_tenants=(identity.tenant_id,))
                ),
                selection=capture,
                projection_buffer=get_active_model_io_projection_buffer(),
            )
        )
    else:
        observers.append(recorder_observer)
    observers.append(RuntimeModelInvocationUdbObserver(identity=identity, recorder=recorder))
    return ModelInvocationGateway(
        guidance_policy,
        CompositeModelInvocationObserver(tuple(observers)),
        registration_hash=identity.registration_hash,
    )


__all__ = ["RuntimeModelInvocationUdbObserver", "create_runtime_model_invocation_gateway"]
