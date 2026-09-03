"""Worker trace-artifact RPCs through the canonical in-process server."""

from __future__ import annotations

from collections.abc import Iterator

import boto3
import pytest
from contextunity.core import TokenBuilder, WorkerClient
from contextunity.core.authz.context import reset_auth_context
from contextunity.core.config import reset_core_config
from contextunity.core.exceptions import PlatformServiceError
from contextunity.core.sdk.identity import reset_project_identity, set_project_identity
from contextunity.core.signing import HmacBackend, reset_signing_backend, set_signing_backend
from contextunity.worker.config import WorkerConfig, reset_config

from services.worker.tests.trace_artifact_archive_support import (
    _PLATFORM_SECRET,
    FakeS3,
    archive_envelope,
    archive_token,
    archive_worker_config,
)

pytestmark = [pytest.mark.integration, pytest.mark.inproc]


@pytest.fixture
def archive_token_builder(monkeypatch: pytest.MonkeyPatch) -> Iterator[TokenBuilder]:
    """Install public HMAC authority for the Worker gRPC interceptor."""
    reset_auth_context()
    reset_config()
    reset_core_config()
    monkeypatch.setenv("CU_PLATFORM_SECRET", _PLATFORM_SECRET)
    monkeypatch.setenv("CU_PROJECT_SECRET", "")
    set_project_identity(project_id="project-a", allowed_tenants=("tenant-a",))
    set_signing_backend(HmacBackend("project-a", _PLATFORM_SECRET))
    try:
        yield TokenBuilder()
    finally:
        reset_auth_context()
        reset_signing_backend()
        reset_project_identity()
        reset_config()
        reset_core_config()


@pytest.fixture
def worker_service_config(monkeypatch: pytest.MonkeyPatch) -> WorkerConfig:
    """Provide the archive profile through the canonical Worker fixture hook."""
    return archive_worker_config(monkeypatch)


@pytest.mark.asyncio
async def test_worker_rpcs_call_archive_backend_without_exposing_location(
    monkeypatch: pytest.MonkeyPatch,
    archive_token_builder: TokenBuilder,
    worker_grpc_addr: str,
) -> None:
    fake = FakeS3()

    def client(*_args: object, **_kwargs: object) -> FakeS3:
        return fake

    monkeypatch.setattr(boto3, "client", client)
    envelope = archive_envelope()
    worker = WorkerClient(host=worker_grpc_addr, token=archive_token(archive_token_builder))
    try:
        archived = await worker.archive_execution_trace_artifact(
            envelope,
            offload_profile_id="cold-a",
            source_revision=2,
        )
        restored = await worker.restore_execution_trace_artifact(archived)
        await worker.purge_execution_trace_artifact_archive(archived)
    finally:
        await worker.channel.close()

    assert archived.content_digest == envelope.content_digest
    assert restored == envelope
    assert "objects.example" not in archived.model_dump_json()
    assert "trace-artifacts" not in archived.model_dump_json()
    assert "objects.example" not in restored.model_dump_json()
    assert fake.objects == {}


@pytest.mark.asyncio
async def test_worker_archive_rpc_denies_foreign_tenant_before_artifact_mutation(
    monkeypatch: pytest.MonkeyPatch,
    archive_token_builder: TokenBuilder,
    worker_grpc_addr: str,
) -> None:
    fake = FakeS3()

    def client(*_args: object, **_kwargs: object) -> FakeS3:
        return fake

    monkeypatch.setattr(boto3, "client", client)
    persisted_before = dict(fake.objects)
    worker = WorkerClient(
        host=worker_grpc_addr,
        token=archive_token(archive_token_builder, allowed_tenants=("tenant-b",)),
    )
    try:
        with pytest.raises(PlatformServiceError) as denial:
            await worker.archive_execution_trace_artifact(
                archive_envelope(),
                offload_profile_id="cold-a",
                source_revision=2,
            )
    finally:
        await worker.channel.close()

    assert "PERMISSION_DENIED" in str(denial.value)
    assert fake.objects == persisted_before
