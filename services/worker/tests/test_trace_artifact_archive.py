"""Tests for Worker-owned encrypted artifact cold offload."""

from __future__ import annotations

from io import BytesIO
from uuid import UUID

import boto3
import pytest
from contextunity.core import ContextUnit, contextunit_pb2
from contextunity.core.sdk.execution_trace_artifacts import (
    ExecutionTraceArtifactIdentity,
    ProtectedExecutionTraceArtifactEnvelope,
)
from contextunity.worker import service as service_module
from contextunity.worker.config import TraceArtifactOffloadProfile, WorkerConfig
from contextunity.worker.trace_artifact_archive import (
    S3TraceArtifactArchive,
    TraceArtifactArchiveError,
)
from pydantic import SecretStr, ValidationError


class _FakeS3:
    def __init__(self) -> None:
        self.objects: dict[tuple[str, str], bytes] = {}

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
        return {"Body": BytesIO(self.objects[(bucket, key)])}

    def delete_object(self, **kwargs: object) -> None:
        bucket = kwargs["Bucket"]
        key = kwargs["Key"]
        assert isinstance(bucket, str) and isinstance(key, str)
        self.objects.pop((bucket, key), None)


def _profile() -> TraceArtifactOffloadProfile:
    return TraceArtifactOffloadProfile(
        profile_id="cold-a",
        endpoint="https://objects.example",
        bucket="trace-artifacts",
        region="auto",
        access_key_id=SecretStr("access"),
        secret_access_key=SecretStr("secret"),
    )


def _envelope() -> ProtectedExecutionTraceArtifactEnvelope:
    return ProtectedExecutionTraceArtifactEnvelope(
        purpose="execution_trace_artifact/model_io",
        identity=ExecutionTraceArtifactIdentity(
            tenant_id="tenant-a",
            project_id="project-a",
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


@pytest.mark.asyncio
async def test_archive_replay_restore_and_purge_are_identity_bound(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    fake = _FakeS3()
    monkeypatch.setattr(boto3, "client", lambda *_args, **_kwargs: fake)
    archive = S3TraceArtifactArchive(_profile())
    envelope = _envelope()

    receipt = await archive.archive(envelope, source_revision=2)
    replay = await archive.archive(envelope, source_revision=2)
    assert replay == receipt
    assert await archive.restore(receipt) == envelope
    assert "objects.example" not in receipt.model_dump_json()
    assert "trace-artifacts" not in receipt.model_dump_json()

    await archive.purge(receipt)
    with pytest.raises(TraceArtifactArchiveError, match="read failed"):
        await archive.restore(receipt)


@pytest.mark.asyncio
async def test_worker_rpcs_call_archive_backend_without_exposing_location(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    fake = _FakeS3()
    monkeypatch.setattr(boto3, "client", lambda *_args, **_kwargs: fake)
    archive = S3TraceArtifactArchive(_profile())
    monkeypatch.setattr(service_module, "_artifact_archive", lambda _profile_id: archive)
    monkeypatch.setattr(service_module, "_get_verified_token", lambda _context: object())
    monkeypatch.setattr(service_module, "_resolve_tenant_id", lambda *_args: "tenant-a")
    monkeypatch.setattr(service_module, "_authorize_worker", lambda *_args, **_kwargs: None)
    monkeypatch.setattr(service_module, "_authorize_artifact_project", lambda *_args: None)
    service = service_module.WorkerService.__new__(service_module.WorkerService)
    envelope = _envelope()
    request = ContextUnit(
        payload={
            "offload_profile_id": "cold-a",
            "source_revision": 2,
            "envelope": envelope.model_dump(mode="json"),
        }
    )

    archived = ContextUnit.from_protobuf(
        await service.ArchiveExecutionTraceArtifact(request.to_protobuf(contextunit_pb2), object())
    ).payload
    assert "object_uri" not in archived
    restore = ContextUnit(payload={"receipt": archived})
    restored = ContextUnit.from_protobuf(
        await service.RestoreExecutionTraceArtifact(restore.to_protobuf(contextunit_pb2), object())
    ).payload
    assert restored["content_digest"] == envelope.content_digest
    purged = ContextUnit.from_protobuf(
        await service.PurgeExecutionTraceArtifactArchive(restore.to_protobuf(contextunit_pb2), object())
    ).payload
    assert purged["outcome"] == "purged"


def test_offload_profile_is_closed_https_and_credentials_are_hidden() -> None:
    profile = _profile()
    assert "access" not in repr(profile)
    assert "secret" not in repr(profile)
    with pytest.raises(ValidationError, match="credential-free HTTPS"):
        TraceArtifactOffloadProfile(
            profile_id="cold-a",
            endpoint="http://objects.example",
            bucket="trace-artifacts",
            access_key_id=SecretStr("access"),
            secret_access_key=SecretStr("secret"),
        )
    with pytest.raises(ValidationError, match="profile ids must be unique"):
        WorkerConfig(trace_artifact_offload_profiles=(profile, profile))
