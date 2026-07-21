"""Resolved external telemetry selection and raw-content-free export records."""

from __future__ import annotations

from collections.abc import Mapping
from typing import ClassVar, Literal
from urllib.parse import urlsplit

from contextunity.core.sdk.provider_usage import ProviderUsageDetails
from contextunity.core.types import is_object_dict
from pydantic import BaseModel, ConfigDict, Field, SecretStr, model_validator

from contextunity.router.core.config.observability import (
    ExporterProfile,
    ObservabilityExportSettings,
)
from contextunity.router.modules.observability.run_evidence import TerminalTraceSnapshot


class TelemetryTransportSelection(BaseModel):
    """Immutable result of project selection under the C0 profile registry."""

    model_config: ClassVar[ConfigDict] = ConfigDict(extra="forbid", frozen=True)

    transport: Literal["disabled", "exporter_profile", "oss_direct"]
    project_id: str = Field(min_length=1, max_length=128)
    profile: ExporterProfile | None = None
    sample_ratio: float = Field(default=1.0, ge=0.0, le=1.0)
    ephemeral_credential: SecretStr | None = Field(default=None, repr=False)

    @model_validator(mode="after")
    def validate_selection(self) -> "TelemetryTransportSelection":
        profile_transport = self.transport in ("exporter_profile", "oss_direct")
        if profile_transport != (self.profile is not None):
            raise ValueError("exporter profile selection is inconsistent")
        if (self.transport == "oss_direct") != (self.ephemeral_credential is not None):
            raise ValueError("OSS-direct credential selection is inconsistent")
        return self


class OssDirectExporterEnvelope(BaseModel):
    """Authenticated connection-only OTLP destination for one-project OSS."""

    model_config: ClassVar[ConfigDict] = ConfigDict(
        extra="forbid",
        frozen=True,
        hide_input_in_errors=True,
    )

    project_id: str = Field(min_length=1, max_length=128)
    endpoint: str = Field(min_length=1, max_length=2048)
    authorization: SecretStr = Field(repr=False)


class SafeModelIOMessage(BaseModel):
    """One bounded already-redacted external model-I/O message."""

    model_config: ClassVar[ConfigDict] = ConfigDict(
        extra="forbid", frozen=True, hide_input_in_errors=True
    )

    role: Literal["system", "user", "assistant", "tool"]
    content_kind: Literal["text", "tool_arguments"]
    content: str = Field(max_length=8192, repr=False)


class SafeModelIOProjection(BaseModel):
    """Ephemeral redacted projection for one model attempt only."""

    model_config: ClassVar[ConfigDict] = ConfigDict(
        extra="forbid", frozen=True, hide_input_in_errors=True
    )

    attempt_id: str = Field(min_length=36, max_length=36)
    redaction_policy_version: Literal["contextunity.model-io-external-redaction/v1"]
    request: tuple[SafeModelIOMessage, ...] = Field(max_length=64)
    response: tuple[SafeModelIOMessage, ...] = Field(max_length=64)


class SafeExportSpan(BaseModel):
    """One bounded span record with no prompt, response, tool, or error text."""

    model_config: ClassVar[ConfigDict] = ConfigDict(
        extra="forbid", frozen=True, hide_input_in_errors=True
    )

    attempt_id: str = Field(min_length=36, max_length=36)
    parent_attempt_id: str | None = Field(default=None, min_length=36, max_length=36)
    kind: Literal["node", "model", "tool", "control"]
    name: str = Field(min_length=1, max_length=128, pattern=r"^[A-Za-z0-9][A-Za-z0-9._:@/-]*$")
    status: Literal["succeeded", "failed", "cancelled"]
    duration_ms: int = Field(ge=0)
    input_tokens: int = Field(ge=0)
    output_tokens: int = Field(ge=0)
    cost_micros: int = Field(ge=0)
    provider_details: ProviderUsageDetails | None = None
    model_io: SafeModelIOProjection | None = None
    error_code: str | None = Field(
        default=None,
        min_length=1,
        max_length=128,
        pattern=r"^[A-Za-z0-9][A-Za-z0-9._:@/-]*$",
    )

    @model_validator(mode="after")
    def validate_model_io_attempt(self) -> "SafeExportSpan":
        if self.model_io is not None and self.model_io.attempt_id != self.attempt_id:
            raise ValueError("external model-I/O projection attempt mismatch")
        if self.kind != "model" and self.model_io is not None:
            raise ValueError("external model-I/O projection requires a model span")
        return self


class SafeTraceExport(BaseModel):
    """Canonical terminal trace projection consumed by callback/OTLP adapters."""

    model_config: ClassVar[ConfigDict] = ConfigDict(
        extra="forbid", frozen=True, hide_input_in_errors=True
    )

    trace_id: str = Field(min_length=36, max_length=36)
    run_id: str = Field(min_length=36, max_length=36)
    tenant_id: str = Field(min_length=1, max_length=128)
    project_id: str = Field(min_length=1, max_length=128)
    agent_id: str = Field(min_length=1, max_length=128)
    session_id: str | None = Field(
        default=None,
        min_length=1,
        max_length=128,
        pattern=r"^[A-Za-z0-9][A-Za-z0-9._:@/-]*$",
    )
    graph_name: str = Field(min_length=1, max_length=128)
    registration_hash: str | None = Field(default=None, pattern=r"^[0-9a-f]{64}$")
    terminal_status: Literal["succeeded", "failed", "cancelled"]
    terminal_reason: str = Field(min_length=1, max_length=64, pattern=r"^[a-z][a-z0-9_]*$")
    duration_ms: int = Field(ge=0)
    input_tokens: int = Field(ge=0)
    output_tokens: int = Field(ge=0)
    cost_micros: int = Field(ge=0)
    spans: tuple[SafeExportSpan, ...] = Field(max_length=4096)

    @model_validator(mode="after")
    def validate_hierarchy_and_totals(self) -> "SafeTraceExport":
        span_ids = {span.attempt_id for span in self.spans}
        if len(span_ids) != len(self.spans):
            raise ValueError("external telemetry span ids must be unique")
        if any(
            span.parent_attempt_id is not None and span.parent_attempt_id not in span_ids
            for span in self.spans
        ):
            raise ValueError("external telemetry span parent is missing")
        if sum(span.input_tokens for span in self.spans) != self.input_tokens:
            raise ValueError("external telemetry input total does not match spans")
        if sum(span.output_tokens for span in self.spans) != self.output_tokens:
            raise ValueError("external telemetry output total does not match spans")
        if sum(span.cost_micros for span in self.spans) != self.cost_micros:
            raise ValueError("external telemetry cost total does not match spans")
        for span in self.spans:
            if span.kind != "model" and span.provider_details is not None:
                raise ValueError("provider details require a model span")
            if span.status == "succeeded" and span.error_code is not None:
                raise ValueError("successful external span cannot carry an error code")
        return self


def resolve_transport_selection(
    *,
    project_id: str,
    project_config: object,
    settings: ObservabilityExportSettings,
) -> TelemetryTransportSelection:
    """Resolve project-owned selection against C0 without endpoint fallback."""
    transport: object = "disabled"
    profile_id: object = None
    sample_ratio: object = 1.0
    if is_object_dict(project_config):
        observability = project_config.get("observability")
        if is_object_dict(observability):
            tracing = observability.get("tracing")
            if is_object_dict(tracing):
                transport = tracing.get("transport", "disabled")
                profile_id = tracing.get("profile_id")
                sample_ratio = tracing.get("sample_ratio", 1.0)
    if transport == "legacy_langfuse":
        raise ValueError("legacy_langfuse is removed; use exporter_profile for OTLP or disabled")
    if transport not in ("disabled", "exporter_profile"):
        raise ValueError("unknown telemetry transport")
    if isinstance(sample_ratio, bool) or not isinstance(sample_ratio, (int, float)):
        raise ValueError("telemetry sample ratio is invalid")
    if transport != "exporter_profile":
        if profile_id is not None:
            raise ValueError("telemetry profile_id requires exporter_profile transport")
        return TelemetryTransportSelection(
            transport=transport,
            project_id=project_id,
            sample_ratio=float(sample_ratio),
        )
    if not isinstance(profile_id, str):
        raise ValueError("exporter_profile transport requires profile_id")
    profile = settings.profile(profile_id)
    if project_id not in profile.allowed_projects:
        raise ValueError("exporter profile is not allowed for project")
    resolved_ratio = float(sample_ratio)
    if resolved_ratio > profile.sample_ratio:
        raise ValueError("project telemetry sampling cannot widen the C0 profile")
    return TelemetryTransportSelection(
        transport="exporter_profile",
        project_id=project_id,
        profile=profile,
        sample_ratio=resolved_ratio,
    )


def validate_oss_direct_registration_set(
    settings: ObservabilityExportSettings,
    project_ids: set[str],
) -> None:
    """Reject any second registered project in explicit OSS-direct posture."""
    if not settings.single_project_oss_direct:
        return
    expected = settings.single_project_id
    if expected is None or any(project_id != expected for project_id in project_ids):
        raise ValueError("OSS-direct posture cannot coexist with multiple projects")


def resolve_oss_direct_selection(
    *,
    authenticated_project_id: str,
    envelope: OssDirectExporterEnvelope,
    settings: ObservabilityExportSettings,
) -> TelemetryTransportSelection:
    """Admit a connection-only endpoint only in the exact C0 one-project posture."""
    if not settings.single_project_oss_direct:
        raise ValueError("OSS-direct telemetry posture is disabled")
    if settings.single_project_id != authenticated_project_id:
        raise ValueError("OSS-direct authenticated project does not match C0 posture")
    if envelope.project_id != authenticated_project_id:
        raise ValueError("OSS-direct envelope project does not match authentication")
    host = urlsplit(envelope.endpoint).hostname
    if host is None or host.lower() not in settings.oss_direct_allowed_hosts:
        raise ValueError("OSS-direct endpoint host is outside the C0 allowlist")
    profile = ExporterProfile(
        profile_id="oss_direct",
        transport="otlp_http",
        endpoint=envelope.endpoint,
        allowed_projects=(authenticated_project_id,),
        queue_size=64,
        batch_size=16,
        timeout_seconds=5.0,
        flush_timeout_seconds=10.0,
        circuit_failure_threshold=3,
        circuit_reset_seconds=30.0,
        allow_insecure_localhost=True,
    )
    return TelemetryTransportSelection(
        transport="oss_direct",
        project_id=authenticated_project_id,
        profile=profile,
        ephemeral_credential=envelope.authorization,
    )


def safe_trace_export(
    snapshot: TerminalTraceSnapshot,
    *,
    agent_id: str,
    session_id: str | None = None,
    model_io_projections: Mapping[str, SafeModelIOProjection] | None = None,
) -> SafeTraceExport:
    """Strip a terminal snapshot to the closed external-export contract."""
    identity = snapshot.identity
    spans = tuple(
        SafeExportSpan(
            attempt_id=str(step.attempt_id),
            parent_attempt_id=(
                str(step.parent_attempt_id) if step.parent_attempt_id is not None else None
            ),
            kind=step.kind,
            name=step.name,
            status=step.status,
            duration_ms=step.duration_ms,
            input_tokens=step.usage.input_tokens,
            output_tokens=step.usage.output_tokens,
            cost_micros=step.usage.cost_micros,
            provider_details=step.usage.provider_details,
            model_io=(
                model_io_projections.get(str(step.attempt_id))
                if model_io_projections is not None
                else None
            ),
            error_code=step.error_code,
        )
        for step in snapshot.steps
    )
    return SafeTraceExport(
        trace_id=str(identity.trace_id),
        run_id=str(identity.run_id),
        tenant_id=identity.tenant_id,
        project_id=identity.project_id,
        agent_id=agent_id,
        session_id=session_id,
        graph_name=identity.graph_id,
        registration_hash=(
            identity.registration_hash.value if identity.registration_hash is not None else None
        ),
        terminal_status=snapshot.terminal_status,
        terminal_reason=snapshot.terminal_reason.value,
        duration_ms=snapshot.duration_ms,
        input_tokens=snapshot.usage.input_tokens,
        output_tokens=snapshot.usage.output_tokens,
        cost_micros=snapshot.usage.cost_micros,
        spans=spans,
    )


__all__ = [
    "OssDirectExporterEnvelope",
    "SafeExportSpan",
    "SafeModelIOMessage",
    "SafeModelIOProjection",
    "SafeTraceExport",
    "TelemetryTransportSelection",
    "resolve_oss_direct_selection",
    "resolve_transport_selection",
    "safe_trace_export",
    "validate_oss_direct_registration_set",
]
