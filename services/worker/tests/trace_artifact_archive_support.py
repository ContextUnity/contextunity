"""Shared test data and backend double for Worker trace-artifact tests."""

from __future__ import annotations

from uuid import UUID

import boto3
import pytest
from contextunity.core import TokenBuilder
from contextunity.core.permissions import Permissions
from contextunity.core.sdk.execution_trace_artifacts import (
    ExecutionTraceArtifactIdentity,
    ProtectedExecutionTraceArtifactEnvelope,
)
from contextunity.core.tokens import ContextToken, ProjectBound
from contextunity.worker.config import TraceArtifactOffloadProfile, WorkerConfig
from contextunity.worker.trace_artifact_archive import S3TraceArtifactArchive
from pydantic import SecretStr

_ACCESS_KEY = "cu-offload-ak-9f3c"
_SECRET_KEY = "cu-offload-sk-7b21"
_PLATFORM_SECRET = "archive-test-platform-secret"
_DEFAULT_READBACK = object()


class FakeS3Body:
    def __init__(self, value: object) -> None:
        self._value = value

    def read(self) -> object:
        return self._value


class FakeS3:
    def __init__(self) -> None:
        self.objects: dict[tuple[str, str], bytes] = {}
        self.readback: object = _DEFAULT_READBACK
        self.delete_error: Exception | None = None

    def put_object(self, **kwargs: object) -> None:
        bucket = kwargs["Bucket"]
        key = kwargs["Key"]
        body = kwargs["Body"]
        assert isinstance(bucket, str) and isinstance(key, str) and isinstance(body, bytes)
        identity = (bucket, key)
        if identity in self.objects:
            raise RuntimeError("precondition")
        self.objects[identity] = body

    def get_object(self, **kwargs: object) -> dict[str, object]:
        bucket = kwargs["Bucket"]
        key = kwargs["Key"]
        assert isinstance(bucket, str) and isinstance(key, str)
        value = self.readback
        if value is _DEFAULT_READBACK:
            value = self.objects[(bucket, key)]
        return {"Body": FakeS3Body(value)}

    def delete_object(self, **kwargs: object) -> None:
        bucket = kwargs["Bucket"]
        key = kwargs["Key"]
        assert isinstance(bucket, str) and isinstance(key, str)
        if self.delete_error is not None:
            raise self.delete_error
        self.objects.pop((bucket, key), None)


def archive_profile() -> TraceArtifactOffloadProfile:
    return TraceArtifactOffloadProfile(
        profile_id="cold-a",
        endpoint="https://objects.example",
        bucket="trace-artifacts",
        region="auto",
        access_key_id=SecretStr(_ACCESS_KEY),
        secret_access_key=SecretStr(_SECRET_KEY),
    )


def archive_envelope() -> ProtectedExecutionTraceArtifactEnvelope:
    return ProtectedExecutionTraceArtifactEnvelope(
        purpose="execution_trace_artifact/model_io",
        identity=ExecutionTraceArtifactIdentity(
            tenant_id="tenant-a",
            project_id="project-a",
            user_id="user-a",
            trace_id=UUID("11111111-1111-4111-8111-111111111111"),
            graph_run_id=UUID("22222222-2222-4222-8222-222222222222"),
            invocation_id=UUID("33333333-3333-4333-8333-333333333333"),
            provider_attempt_id=UUID("44444444-4444-4444-8444-444444444444"),
            artifact_kind="model_io",
        ),
        artifact_id=UUID("55555555-5555-4555-8555-555555555555"),
        ciphertext_b64="Y2lwaGVydGV4dA==",
        content_digest="hmac-sha256:" + "a" * 64,
        algorithm="fernet-v1",
        key_epoch="epoch-a",
    )


def archive_with_fake(monkeypatch: pytest.MonkeyPatch, fake: FakeS3) -> S3TraceArtifactArchive:
    def client(*_args: object, **_kwargs: object) -> FakeS3:
        return fake

    monkeypatch.setattr(boto3, "client", client)
    return S3TraceArtifactArchive(archive_profile())


def archive_worker_config(monkeypatch: pytest.MonkeyPatch) -> WorkerConfig:
    config = WorkerConfig(trace_artifact_offload_profiles=(archive_profile(),), local_mode=True)
    monkeypatch.setattr(config.security, "platform_secret", _PLATFORM_SECRET)
    monkeypatch.setattr(config.security, "project_secret", "")
    monkeypatch.setattr(config.redis, "enabled", False)
    return config


def assert_archive_error_is_redacted(error: BaseException) -> None:
    rendered = str(error)
    for detail in (_ACCESS_KEY, _SECRET_KEY, "objects.example", "trace-artifacts"):
        assert detail not in rendered


def archive_token(
    builder: TokenBuilder,
    *,
    allowed_tenants: tuple[str, ...] = ("tenant-a",),
) -> ContextToken:
    return builder.mint_root(
        user_ctx={},
        permissions=(Permissions.WORKER_TRACE_ARTIFACT_ARCHIVE,),
        allowed_tenants=allowed_tenants,
        project_binding=ProjectBound("project-a"),
        ttl_s=3600.0,
    )


__all__ = [
    "FakeS3",
    "_ACCESS_KEY",
    "_PLATFORM_SECRET",
    "_SECRET_KEY",
    "archive_envelope",
    "archive_profile",
    "archive_token",
    "archive_with_fake",
    "archive_worker_config",
    "assert_archive_error_is_redacted",
]
