"""C0-owned external telemetry exporter profiles and resource bounds."""

from __future__ import annotations

from ipaddress import ip_address
from typing import ClassVar, Literal
from urllib.parse import urlsplit

from contextunity.core.sdk.execution_trace_artifacts import (
    ExecutionTraceArtifactLifecycleProfile,
    ProtectedModelIOSettings,
)
from pydantic import BaseModel, ConfigDict, Field, model_validator


class ExporterProfile(BaseModel):
    """Immutable allowlisted external exporter destination."""

    model_config: ClassVar[ConfigDict] = ConfigDict(extra="forbid", frozen=True)

    profile_id: str = Field(min_length=1, max_length=64, pattern=r"^[a-z][a-z0-9_-]*$")
    transport: Literal["otlp_http"]
    endpoint: str = Field(min_length=1, max_length=2048)
    credential_env: str | None = Field(
        default=None,
        min_length=1,
        max_length=128,
        pattern=r"^[A-Z][A-Z0-9_]*$",
        repr=False,
    )
    allowed_projects: tuple[str, ...] = Field(min_length=1, max_length=256)
    sample_ratio: float = Field(default=1.0, ge=0.0, le=1.0)
    queue_size: int = Field(default=256, ge=1, le=8192)
    batch_size: int = Field(default=32, ge=1, le=512)
    timeout_seconds: float = Field(default=5.0, gt=0, le=60)
    flush_timeout_seconds: float = Field(default=10.0, gt=0, le=120)
    max_export_attempts: int = Field(default=2, ge=1, le=5)
    circuit_failure_threshold: int = Field(default=5, ge=1, le=100)
    circuit_reset_seconds: float = Field(default=30.0, gt=0, le=3600)
    allow_insecure_localhost: bool = False
    allow_private_network: bool = False
    content_projection: Literal["none", "redacted"] = "none"
    max_content_projection_bytes: int = Field(default=32_768, ge=1, le=262_144)

    @model_validator(mode="after")
    def validate_destination(self) -> "ExporterProfile":
        parsed = urlsplit(self.endpoint)
        if parsed.username is not None or parsed.password is not None:
            raise ValueError("exporter endpoint cannot contain credentials")
        if parsed.query or parsed.fragment:
            raise ValueError("exporter endpoint cannot contain query or fragment")
        if not parsed.hostname:
            raise ValueError("exporter endpoint requires a hostname")
        local = parsed.hostname in {"localhost", "127.0.0.1", "::1"}
        if parsed.scheme != "https" and not (
            self.allow_insecure_localhost and local and parsed.scheme == "http"
        ):
            raise ValueError("exporter endpoint requires HTTPS")
        try:
            address = ip_address(parsed.hostname)
        except ValueError:
            address = None
        if (
            address is not None
            and (address.is_private or address.is_link_local or address.is_loopback)
            and not self.allow_private_network
            and not (local and self.allow_insecure_localhost)
        ):
            raise ValueError("exporter endpoint IP is outside the egress policy")
        if len(self.allowed_projects) != len(set(self.allowed_projects)):
            raise ValueError("exporter allowed_projects must be unique")
        if self.batch_size > self.queue_size:
            raise ValueError("exporter batch_size cannot exceed queue_size")
        return self


class ObservabilityExportSettings(BaseModel):
    """Process-owned exporter registry and explicit OSS-direct posture."""

    model_config: ClassVar[ConfigDict] = ConfigDict(extra="forbid", frozen=True)

    profiles: tuple[ExporterProfile, ...] = ()
    protected_model_io: ProtectedModelIOSettings = Field(default_factory=ProtectedModelIOSettings)
    single_project_oss_direct: bool = False
    single_project_id: str | None = Field(default=None, min_length=1, max_length=128)
    oss_direct_allowed_hosts: tuple[str, ...] = Field(default_factory=tuple, max_length=32)

    @model_validator(mode="after")
    def validate_registry(self) -> "ObservabilityExportSettings":
        profile_ids = tuple(profile.profile_id for profile in self.profiles)
        if len(profile_ids) != len(set(profile_ids)):
            raise ValueError("exporter profile ids must be unique")
        if self.single_project_oss_direct != (self.single_project_id is not None):
            raise ValueError("OSS-direct posture requires exactly one configured project")
        if self.single_project_oss_direct and not self.oss_direct_allowed_hosts:
            raise ValueError("OSS-direct posture requires an endpoint host allowlist")
        if len(self.oss_direct_allowed_hosts) != len(set(self.oss_direct_allowed_hosts)):
            raise ValueError("OSS-direct endpoint hosts must be unique")
        if any(
            not host or len(host) > 253 or host.lower() != host
            for host in self.oss_direct_allowed_hosts
        ):
            raise ValueError("OSS-direct endpoint host is invalid")
        return self

    def profile(self, profile_id: str) -> ExporterProfile:
        """Resolve one configured profile without fallback."""
        for profile in self.profiles:
            if profile.profile_id == profile_id:
                return profile
        raise ValueError("unknown exporter profile")


__all__ = [
    "ExecutionTraceArtifactLifecycleProfile",
    "ExporterProfile",
    "ObservabilityExportSettings",
    "ProtectedModelIOSettings",
]
