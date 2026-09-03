"""Real grpc.aio trace-artifact handler contracts."""

from __future__ import annotations

from base64 import b64encode
from contextlib import asynccontextmanager
from dataclasses import dataclass, field
from pathlib import Path
from typing import AsyncGenerator, Generator
from uuid import UUID, uuid4

import grpc
import pytest
from contextunity.brain.core.config import (
    BrainConfig,
    EmbeddingProviderConfig,
    PostgresConfig,
    reset_core_config,
    set_core_config,
)
from contextunity.brain.service.brain_service import BrainService
from contextunity.brain.service.interceptors import BrainPermissionInterceptor
from contextunity.brain.storage.sqlite import SqliteBrainStore
from contextunity.core import ContextToken, ContextUnit, brain_pb2_grpc, contextunit_pb2
from contextunity.core.config import SharedSecurityConfig
from contextunity.core.config.models import RedisConfig
from contextunity.core.permissions import Permissions
from contextunity.core.sdk.execution_trace_artifacts import (
    ExecutionTraceArtifactArchiveReceipt,
    ExecutionTraceArtifactLifecycleProfile,
    ProtectedExecutionTraceArtifactEnvelope,
    ProtectedModelIOSettings,
    ProtectExecutionTraceArtifactRequest,
    UnprotectedExecutionTraceArtifact,
    UnprotectExecutionTraceArtifactRequest,
)
from contextunity.core.sdk.types import GrpcMetadata
from contextunity.core.signing import HmacBackend
from contextunity.core.tokens import ProjectBound, TokenBuilder
from contextunity.core.types import is_json_dict

pytestmark = [pytest.mark.integration, pytest.mark.inproc]

PLATFORM_SECRET = "trace-artifact-inproc-platform-secret-0123456789"
ARTIFACT_ID = UUID("11111111-1111-4111-8111-111111111111")


class DeterministicProtector:
    """Protocol-backed protector retaining plaintext only inside the test port."""

    def __init__(self) -> None:
        self._plaintext: dict[UUID, str] = {}

    async def protect(self, request: ProtectExecutionTraceArtifactRequest) -> ProtectedExecutionTraceArtifactEnvelope:
        digest_suffix = "a" if request.artifact_id not in self._plaintext else "b"
        self._plaintext[request.artifact_id] = request.plaintext_b64
        return ProtectedExecutionTraceArtifactEnvelope(
            purpose=request.purpose,
            identity=request.identity,
            artifact_id=request.artifact_id,
            ciphertext_b64=b64encode(request.artifact_id.bytes).decode(),
            content_digest="hmac-sha256:" + digest_suffix * 64,
            algorithm="fernet-v1",
            key_epoch="inproc-test",
        )

    async def unprotect(self, request: UnprotectExecutionTraceArtifactRequest) -> UnprotectedExecutionTraceArtifact:
        envelope = request.envelope
        return UnprotectedExecutionTraceArtifact(
            purpose=envelope.purpose,
            identity=envelope.identity,
            artifact_id=envelope.artifact_id,
            plaintext_b64=self._plaintext[envelope.artifact_id],
            content_digest=envelope.content_digest,
        )


@dataclass
class DeterministicArchive:
    """Protocol-backed archive retaining an opaque envelope for restore."""

    envelopes: dict[UUID, ProtectedExecutionTraceArtifactEnvelope] = field(default_factory=dict)
    purged: set[UUID] = field(default_factory=set)
    fail_archive: bool = False

    async def archive(
        self,
        envelope: ProtectedExecutionTraceArtifactEnvelope,
        *,
        offload_profile_id: str,
        source_revision: int,
    ) -> ExecutionTraceArtifactArchiveReceipt:
        if self.fail_archive:
            raise RuntimeError("archive backend unavailable")
        self.envelopes[envelope.artifact_id] = envelope
        return ExecutionTraceArtifactArchiveReceipt(
            artifact_id=envelope.artifact_id,
            identity=envelope.identity,
            content_digest=envelope.content_digest,
            offload_profile_id=offload_profile_id,
            archive_generation=uuid4(),
            source_revision=source_revision,
        )

    async def restore(self, receipt: ExecutionTraceArtifactArchiveReceipt) -> ProtectedExecutionTraceArtifactEnvelope:
        return self.envelopes[receipt.artifact_id]

    async def purge(self, receipt: ExecutionTraceArtifactArchiveReceipt) -> None:
        self.purged.add(receipt.artifact_id)


class DeterministicEmbedder:
    def embed(self, text: str) -> list[float]:
        del text
        return [0.0] * 8

    async def embed_async(self, text: str) -> list[float]:
        return self.embed(text)

    async def embed_query_async(self, text: str) -> list[float]:
        return self.embed(text)

    async def embed_document_async(self, text: str) -> list[float]:
        return self.embed(text)


@dataclass(frozen=True)
class GeneratedTraceArtifactStub:
    """Typed calls for the generated BrainService unary RPC bindings."""

    ReserveExecutionTraceArtifact: grpc.aio.UnaryUnaryMultiCallable[
        contextunit_pb2.ContextUnit, contextunit_pb2.ContextUnit
    ]
    FinalizeExecutionTraceArtifact: grpc.aio.UnaryUnaryMultiCallable[
        contextunit_pb2.ContextUnit, contextunit_pb2.ContextUnit
    ]
    GetExecutionTraceArtifact: grpc.aio.UnaryUnaryMultiCallable[
        contextunit_pb2.ContextUnit, contextunit_pb2.ContextUnit
    ]
    ArchiveExecutionTraceArtifact: grpc.aio.UnaryUnaryMultiCallable[
        contextunit_pb2.ContextUnit, contextunit_pb2.ContextUnit
    ]
    RestoreExecutionTraceArtifact: grpc.aio.UnaryUnaryMultiCallable[
        contextunit_pb2.ContextUnit, contextunit_pb2.ContextUnit
    ]
    PurgeExecutionTraceArtifact: grpc.aio.UnaryUnaryMultiCallable[
        contextunit_pb2.ContextUnit, contextunit_pb2.ContextUnit
    ]


def generated_trace_artifact_stub(
    channel: grpc.aio.Channel,
) -> GeneratedTraceArtifactStub:
    """Bind the generated service's trace-artifact RPC paths with aio types."""
    generated = brain_pb2_grpc.BrainServiceStub(channel)
    for rpc in (
        generated.ReserveExecutionTraceArtifact,
        generated.FinalizeExecutionTraceArtifact,
        generated.GetExecutionTraceArtifact,
        generated.ArchiveExecutionTraceArtifact,
        generated.RestoreExecutionTraceArtifact,
        generated.PurgeExecutionTraceArtifact,
    ):
        if not callable(rpc):
            raise TypeError("generated BrainService trace-artifact binding is not callable")
    return GeneratedTraceArtifactStub(
        ReserveExecutionTraceArtifact=channel.unary_unary(
            "/contextunity.brain.BrainService/ReserveExecutionTraceArtifact",
            request_serializer=serialize_context_unit,
            response_deserializer=deserialize_context_unit,
        ),
        FinalizeExecutionTraceArtifact=channel.unary_unary(
            "/contextunity.brain.BrainService/FinalizeExecutionTraceArtifact",
            request_serializer=serialize_context_unit,
            response_deserializer=deserialize_context_unit,
        ),
        GetExecutionTraceArtifact=channel.unary_unary(
            "/contextunity.brain.BrainService/GetExecutionTraceArtifact",
            request_serializer=serialize_context_unit,
            response_deserializer=deserialize_context_unit,
        ),
        ArchiveExecutionTraceArtifact=channel.unary_unary(
            "/contextunity.brain.BrainService/ArchiveExecutionTraceArtifact",
            request_serializer=serialize_context_unit,
            response_deserializer=deserialize_context_unit,
        ),
        RestoreExecutionTraceArtifact=channel.unary_unary(
            "/contextunity.brain.BrainService/RestoreExecutionTraceArtifact",
            request_serializer=serialize_context_unit,
            response_deserializer=deserialize_context_unit,
        ),
        PurgeExecutionTraceArtifact=channel.unary_unary(
            "/contextunity.brain.BrainService/PurgeExecutionTraceArtifact",
            request_serializer=serialize_context_unit,
            response_deserializer=deserialize_context_unit,
        ),
    )


def serialize_context_unit(unit: contextunit_pb2.ContextUnit) -> bytes:
    return unit.SerializeToString()


def deserialize_context_unit(raw: bytes) -> contextunit_pb2.ContextUnit:
    return contextunit_pb2.ContextUnit.FromString(raw)


@pytest.fixture
def trace_artifact_config() -> Generator[BrainConfig, None, None]:
    config = BrainConfig(
        debug=True,
        local_mode=True,
        redis=RedisConfig(enabled=False),
        shield_url="",
        security=SharedSecurityConfig(platform_secret=PLATFORM_SECRET),
        postgres=PostgresConfig(vector_dim=8),
        embeddings=EmbeddingProviderConfig(provider="deterministic", dimension=8, space_id="trace-artifact-inproc-v1"),
    )
    set_core_config(config)
    try:
        yield config
    finally:
        reset_core_config()


def artifact_settings() -> ProtectedModelIOSettings:
    return ProtectedModelIOSettings(
        protector="shield_rpc",
        lifecycle_profiles=(
            ExecutionTraceArtifactLifecycleProfile(
                profile_id="trace-artifacts-standard",
                hot_for_days=7,
                archive_after_days=7,
                purge_after_days=365,
                offload_profile_id="cold-a",
            ),
        ),
    )


def service(tmp_path: Path) -> tuple[BrainService, SqliteBrainStore, DeterministicArchive]:
    store = SqliteBrainStore(db_path=str(tmp_path / "trace-artifacts.sqlite3"), vector_dim=8)
    archive = DeterministicArchive()
    return (
        BrainService(
            storage=store,
            embedder=DeterministicEmbedder(),
            trace_artifact_protector=DeterministicProtector(),
            trace_artifact_archive=archive,
            trace_artifact_settings=artifact_settings(),
        ),
        store,
        archive,
    )


@asynccontextmanager
async def server(service: BrainService, config: BrainConfig) -> AsyncGenerator[GeneratedTraceArtifactStub, None]:
    grpc_server = grpc.aio.server(interceptors=[BrainPermissionInterceptor(shield_url="", config=config)])
    brain_pb2_grpc.add_BrainServiceServicer_to_server(service, grpc_server)
    port = grpc_server.add_insecure_port("127.0.0.1:0")
    await grpc_server.start()
    channel = grpc.aio.insecure_channel(f"127.0.0.1:{port}")
    try:
        yield generated_trace_artifact_stub(channel)
    finally:
        await channel.close()
        await grpc_server.stop(0)


def metadata(*permissions: str, tenant_id: str = "tenant-a", user_id: str = "user-a") -> GrpcMetadata:
    token: ContextToken = TokenBuilder().mint_root(
        user_ctx={},
        permissions=permissions,
        ttl_s=60,
        project_binding=ProjectBound("project-a"),
        allowed_tenants=(tenant_id,),
        user_id=user_id,
        agent_id="trace-artifact-inproc",
    )
    return HmacBackend("project-a", project_secret=PLATFORM_SECRET).create_grpc_metadata(token)


def identity(*, tenant_id: str = "tenant-a", project_id: str = "project-a", user_id: str = "user-a") -> dict[str, str]:
    return {
        "tenant_id": tenant_id,
        "project_id": project_id,
        "user_id": user_id,
        "trace_id": "22222222-2222-4222-8222-222222222222",
        "graph_run_id": "33333333-3333-4333-8333-333333333333",
        "invocation_id": "44444444-4444-4444-8444-444444444444",
        "provider_attempt_id": "55555555-5555-4555-8555-455555555555",
        "artifact_kind": "model_io",
    }


def part(sequence: int, channel: str, content: str) -> dict[str, object]:
    return {
        "sequence": sequence,
        "channel": channel,
        "content_kind": "text",
        "mime_type": "text/plain",
        "content": content,
        "byte_count": len(content.encode()),
    }


def request(payload: dict[str, object]) -> contextunit_pb2.ContextUnit:
    return ContextUnit(payload=payload).to_protobuf(contextunit_pb2)


def response_payload(response: contextunit_pb2.ContextUnit) -> dict[str, object]:
    return dict(ContextUnit.from_protobuf(response).payload)


def reserve_payload(*, artifact_id: str = str(ARTIFACT_ID)) -> dict[str, object]:
    return {
        "identity": identity(),
        "artifact_id": artifact_id,
        "lifecycle_profile_id": "trace-artifacts-standard",
        "capture_policy_version": "contextunity.model-io-capture/v1",
        "request_parts": [part(0, "user", "secret request")],
    }


def read_payload(
    *, tenant_id: str = "tenant-a", project_id: str = "project-a", user_id: str = "user-a"
) -> dict[str, object]:
    return {
        "tenant_id": tenant_id,
        "project_id": project_id,
        "user_id": user_id,
        "artifact_id": str(ARTIFACT_ID),
    }


def lifecycle_payload(expected_revision: int) -> dict[str, object]:
    return {
        **read_payload(),
        "expected_revision": expected_revision,
        "lifecycle_profile_id": "trace-artifacts-standard",
    }


@pytest.mark.asyncio
async def test_trace_artifact_auth_matrix_and_denials_leave_no_mutation(
    tmp_path: Path, trace_artifact_config: BrainConfig
) -> None:
    brain, store, _archive = service(tmp_path)
    async with server(brain, trace_artifact_config) as stub:
        with pytest.raises(grpc.aio.AioRpcError) as reserve_denied:
            await stub.ReserveExecutionTraceArtifact(request(reserve_payload()), metadata=metadata())
        with pytest.raises(grpc.aio.AioRpcError) as tenant_denied:
            await stub.ReserveExecutionTraceArtifact(
                request(reserve_payload()),
                metadata=metadata(Permissions.TRACE_WRITE, tenant_id="tenant-b"),
            )
        tenant_details = tenant_denied.value.details() or ""
        assert "tenant-a" not in tenant_details
        assert "tenant-b" not in tenant_details
        assert tenant_denied.value.code() is grpc.StatusCode.PERMISSION_DENIED
        with pytest.raises(grpc.aio.AioRpcError) as binding_denied:
            await stub.ReserveExecutionTraceArtifact(
                request({**reserve_payload(), "identity": identity(project_id="project-b")}),
                metadata=metadata(Permissions.TRACE_WRITE),
            )
        with pytest.raises(grpc.aio.AioRpcError) as malformed:
            await stub.ReserveExecutionTraceArtifact(
                request({"artifact_id": str(ARTIFACT_ID)}),
                metadata=metadata(Permissions.TRACE_WRITE),
            )

        reserved = await stub.ReserveExecutionTraceArtifact(
            request(reserve_payload()), metadata=metadata(Permissions.TRACE_WRITE)
        )
        assert response_payload(reserved)["revision"] == 1
        with pytest.raises(grpc.aio.AioRpcError) as protected_read_denied:
            await stub.GetExecutionTraceArtifact(request(read_payload()), metadata=metadata(Permissions.TRACE_READ))
        with pytest.raises(grpc.aio.AioRpcError) as finalize_denied:
            await stub.FinalizeExecutionTraceArtifact(
                request(
                    {
                        **reserve_payload(),
                        "expected_revision": 1,
                        "provider_status": "succeeded",
                        "response_parts": [part(0, "assistant", "secret response")],
                    }
                ),
                metadata=metadata(Permissions.TRACE_ARTIFACT_LIFECYCLE),
            )
        with pytest.raises(grpc.aio.AioRpcError) as lifecycle_denied:
            await stub.ArchiveExecutionTraceArtifact(
                request(lifecycle_payload(1)), metadata=metadata(Permissions.TRACE_WRITE)
            )

    assert all(
        error.value.code() is grpc.StatusCode.PERMISSION_DENIED
        for error in (
            reserve_denied,
            tenant_denied,
            binding_denied,
            protected_read_denied,
            finalize_denied,
            lifecycle_denied,
        )
    )
    assert malformed.value.code() is grpc.StatusCode.INVALID_ARGUMENT
    row = await store.get_execution_trace_artifact(
        tenant_id="tenant-a",
        project_id="project-a",
        user_id="user-a",
        artifact_id=str(ARTIFACT_ID),
    )
    assert row is not None
    assert row["revision"] == 1


@pytest.mark.asyncio
async def test_trace_artifact_lifecycle_replay_cas_and_redacted_tombstone(
    tmp_path: Path, trace_artifact_config: BrainConfig
) -> None:
    brain, _store, archive = service(tmp_path)
    write = metadata(Permissions.TRACE_WRITE, Permissions.TRACE_ARTIFACT_LIFECYCLE)
    read = metadata(Permissions.TRACE_READ, Permissions.TRACE_ARTIFACT_READ)
    async with server(brain, trace_artifact_config) as stub:
        reserved = await stub.ReserveExecutionTraceArtifact(request(reserve_payload()), metadata=write)
        assert response_payload(reserved)["outcome"] == "created"
        finalized = await stub.FinalizeExecutionTraceArtifact(
            request(
                {
                    "identity": identity(),
                    "artifact_id": str(ARTIFACT_ID),
                    "expected_revision": 1,
                    "provider_status": "succeeded",
                    "response_parts": [part(0, "assistant", "secret response")],
                }
            ),
            metadata=write,
        )
        assert response_payload(finalized)["artifact_ref"] == {
            "artifact_id": str(ARTIFACT_ID),
            "identity": identity(),
            "capture_state": "captured",
            "storage_state": "hot",
            "content_digest": "hmac-sha256:" + "b" * 64,
            "request_bytes": 14,
            "response_bytes": 15,
        }
        archive_expected = 2
        archived = await stub.ArchiveExecutionTraceArtifact(
            request(lifecycle_payload(archive_expected)), metadata=write
        )
        replayed_archive = await stub.ArchiveExecutionTraceArtifact(
            request(lifecycle_payload(archive_expected)), metadata=write
        )
        archived_payload = response_payload(archived)
        public_cold_revision = archive_expected + 2
        assert archived_payload["storage_state"] == "cold"
        assert archived_payload["revision"] == public_cold_revision
        assert response_payload(replayed_archive) == {
            "artifact_id": str(ARTIFACT_ID),
            "storage_state": "cold",
            "revision": public_cold_revision,
        }
        cold = response_payload(await stub.GetExecutionTraceArtifact(request(read_payload()), metadata=read))
        assert cold["storage_state"] == "cold"
        assert cold["revision"] == public_cold_revision
        assert cold["content_digest"] == "hmac-sha256:" + "b" * 64
        assert "content" not in cold
        assert "protected_envelope" not in cold
        assert "archive_receipt" not in cold
        assert "secret" not in str(cold)

        restored = await stub.RestoreExecutionTraceArtifact(request(lifecycle_payload(4)), metadata=write)
        assert response_payload(restored)["storage_state"] == "hot"
        detail = response_payload(await stub.GetExecutionTraceArtifact(request(read_payload()), metadata=read))
        assert detail["content"] == {
            "content_schema": "contextunity.model-io-content/v1",
            "request_parts": [part(0, "user", "secret request")],
            "response_parts": [part(0, "assistant", "secret response")],
            "provider_status": "succeeded",
        }
        purged = await stub.PurgeExecutionTraceArtifact(request(lifecycle_payload(7)), metadata=write)
        replayed_purge = await stub.PurgeExecutionTraceArtifact(request(lifecycle_payload(7)), metadata=write)
        tombstone = response_payload(await stub.GetExecutionTraceArtifact(request(read_payload()), metadata=read))

    assert response_payload(purged)["storage_state"] == "purged"
    assert response_payload(replayed_purge) == {
        "artifact_id": str(ARTIFACT_ID),
        "storage_state": "purged",
        "revision": 9,
    }
    assert archive.purged == {ARTIFACT_ID}
    assert tombstone["storage_state"] == "purged"
    assert tombstone["purged_at"]
    assert tombstone["tenant_id"] == "tenant-a"
    assert tombstone["project_id"] == "project-a"
    assert "content" not in tombstone
    assert "secret" not in str(tombstone)
    assert "protected_envelope" not in tombstone
    assert "archive_receipt" not in tombstone


@pytest.mark.asyncio
async def test_trace_artifact_cross_user_denial_leaves_no_mutation(
    tmp_path: Path, trace_artifact_config: BrainConfig
) -> None:
    brain, store, archive = service(tmp_path)
    owner = metadata(Permissions.TRACE_WRITE, Permissions.TRACE_ARTIFACT_LIFECYCLE)
    owner_read = metadata(Permissions.TRACE_READ, Permissions.TRACE_ARTIFACT_READ)
    foreign = metadata(
        Permissions.TRACE_WRITE,
        Permissions.TRACE_ARTIFACT_LIFECYCLE,
        Permissions.TRACE_READ,
        Permissions.TRACE_ARTIFACT_READ,
        user_id="user-b",
    )
    foreign_tenant = metadata(
        Permissions.TRACE_WRITE,
        Permissions.TRACE_ARTIFACT_LIFECYCLE,
        Permissions.TRACE_READ,
        Permissions.TRACE_ARTIFACT_READ,
        tenant_id="tenant-b",
        user_id="user-b",
    )
    async with server(brain, trace_artifact_config) as stub:
        reserved = await stub.ReserveExecutionTraceArtifact(request(reserve_payload()), metadata=owner)
        assert response_payload(reserved)["revision"] == 1
        with pytest.raises(grpc.aio.AioRpcError) as claimed_reserve:
            await stub.ReserveExecutionTraceArtifact(request(reserve_payload()), metadata=foreign)
        with pytest.raises(grpc.aio.AioRpcError) as claimed_finalize:
            await stub.FinalizeExecutionTraceArtifact(
                request(
                    {
                        "identity": identity(),
                        "artifact_id": str(ARTIFACT_ID),
                        "expected_revision": 1,
                        "provider_status": "succeeded",
                        "response_parts": [part(0, "assistant", "secret response")],
                    }
                ),
                metadata=foreign,
            )
        finalized = await stub.FinalizeExecutionTraceArtifact(
            request(
                {
                    "identity": identity(),
                    "artifact_id": str(ARTIFACT_ID),
                    "expected_revision": 1,
                    "provider_status": "succeeded",
                    "response_parts": [part(0, "assistant", "secret response")],
                }
            ),
            metadata=owner,
        )
        assert response_payload(finalized)["revision"] == 2
        with pytest.raises(grpc.aio.AioRpcError) as claimed_get:
            await stub.GetExecutionTraceArtifact(request(read_payload()), metadata=foreign)
        with pytest.raises(grpc.aio.AioRpcError) as bound_get:
            await stub.GetExecutionTraceArtifact(request(read_payload(user_id="user-b")), metadata=foreign)
        with pytest.raises(grpc.aio.AioRpcError) as claimed_archive:
            await stub.ArchiveExecutionTraceArtifact(request(lifecycle_payload(2)), metadata=foreign)
        with pytest.raises(grpc.aio.AioRpcError) as bound_archive:
            await stub.ArchiveExecutionTraceArtifact(
                request({**lifecycle_payload(2), "user_id": "user-b"}), metadata=foreign
            )
        with pytest.raises(grpc.aio.AioRpcError) as claimed_restore:
            await stub.RestoreExecutionTraceArtifact(request(lifecycle_payload(4)), metadata=foreign)
        with pytest.raises(grpc.aio.AioRpcError) as bound_restore:
            await stub.RestoreExecutionTraceArtifact(
                request({**lifecycle_payload(4), "user_id": "user-b"}), metadata=foreign
            )
        with pytest.raises(grpc.aio.AioRpcError) as claimed_purge:
            await stub.PurgeExecutionTraceArtifact(request(lifecycle_payload(2)), metadata=foreign)
        with pytest.raises(grpc.aio.AioRpcError) as bound_purge:
            await stub.PurgeExecutionTraceArtifact(
                request({**lifecycle_payload(2), "user_id": "user-b"}), metadata=foreign
            )
        with pytest.raises(grpc.aio.AioRpcError) as tenant_get:
            await stub.GetExecutionTraceArtifact(request(read_payload()), metadata=foreign_tenant)
        with pytest.raises(grpc.aio.AioRpcError) as tenant_archive:
            await stub.ArchiveExecutionTraceArtifact(request(lifecycle_payload(2)), metadata=foreign_tenant)
        with pytest.raises(grpc.aio.AioRpcError) as tenant_restore:
            await stub.RestoreExecutionTraceArtifact(request(lifecycle_payload(4)), metadata=foreign_tenant)
        with pytest.raises(grpc.aio.AioRpcError) as tenant_purge:
            await stub.PurgeExecutionTraceArtifact(request(lifecycle_payload(2)), metadata=foreign_tenant)
        owner_detail = response_payload(
            await stub.GetExecutionTraceArtifact(request(read_payload()), metadata=owner_read)
        )

    assert all(
        error.value.code() is grpc.StatusCode.PERMISSION_DENIED
        for error in (
            claimed_reserve,
            claimed_finalize,
            claimed_get,
            bound_get,
            claimed_archive,
            bound_archive,
            claimed_restore,
            bound_restore,
            claimed_purge,
            bound_purge,
            tenant_get,
            tenant_archive,
            tenant_restore,
            tenant_purge,
        )
    )
    for error in (tenant_get, tenant_archive, tenant_restore, tenant_purge):
        details = error.value.details() or ""
        assert error.value.code() is grpc.StatusCode.PERMISSION_DENIED
        assert "tenant-a" not in details
        assert "tenant-b" not in details
        assert "user-a" not in details
        assert str(ARTIFACT_ID) not in details
        assert "[SECURITY_ERROR]" in details
    assert owner_detail["storage_state"] == "hot"
    row = await store.get_execution_trace_artifact(
        tenant_id="tenant-a",
        project_id="project-a",
        user_id="user-a",
        artifact_id=str(ARTIFACT_ID),
    )
    assert row is not None
    assert row["revision"] == 2
    assert row["storage_state"] == "hot"
    protected_envelope = row["protected_envelope"]
    assert is_json_dict(protected_envelope)
    envelope_identity = protected_envelope["identity"]
    assert is_json_dict(envelope_identity)
    assert envelope_identity["user_id"] == "user-a"
    assert row["archive_receipt"] is None
    assert archive.purged == set()


async def _finalize_hot_artifact(stub: GeneratedTraceArtifactStub) -> None:
    write = metadata(Permissions.TRACE_WRITE, Permissions.TRACE_ARTIFACT_LIFECYCLE)
    await stub.ReserveExecutionTraceArtifact(request(reserve_payload()), metadata=write)
    await stub.FinalizeExecutionTraceArtifact(
        request(
            {
                "identity": identity(),
                "artifact_id": str(ARTIFACT_ID),
                "expected_revision": 1,
                "provider_status": "succeeded",
                "response_parts": [part(0, "assistant", "secret response")],
            }
        ),
        metadata=write,
    )


@pytest.mark.asyncio
async def test_trace_artifact_stale_restore_and_archive_failure_are_atomic(
    tmp_path: Path, trace_artifact_config: BrainConfig
) -> None:
    brain, store, archive = service(tmp_path)
    write = metadata(Permissions.TRACE_WRITE, Permissions.TRACE_ARTIFACT_LIFECYCLE)
    archive.fail_archive = True
    async with server(brain, trace_artifact_config) as stub:
        await _finalize_hot_artifact(stub)
        with pytest.raises(grpc.aio.AioRpcError) as archive_failed:
            await stub.ArchiveExecutionTraceArtifact(request(lifecycle_payload(2)), metadata=write)
        failed_row = await store.get_execution_trace_artifact(
            tenant_id="tenant-a",
            project_id="project-a",
            user_id="user-a",
            artifact_id=str(ARTIFACT_ID),
        )
        failed_envelopes = dict(archive.envelopes)
        archive.fail_archive = False
        archived = await stub.ArchiveExecutionTraceArtifact(request(lifecycle_payload(2)), metadata=write)
        with pytest.raises(grpc.aio.AioRpcError) as stale_restore:
            await stub.RestoreExecutionTraceArtifact(request(lifecycle_payload(3)), metadata=write)
        cold = await store.get_execution_trace_artifact(
            tenant_id="tenant-a",
            project_id="project-a",
            user_id="user-a",
            artifact_id=str(ARTIFACT_ID),
        )

    assert archive_failed.value.code() is grpc.StatusCode.INTERNAL
    assert "secret" not in (archive_failed.value.details() or "")
    assert failed_row is not None
    assert failed_row["storage_state"] == "hot"
    assert failed_row["revision"] == 2
    assert failed_row["archive_receipt"] is None
    failed_envelope = failed_row["protected_envelope"]
    assert is_json_dict(failed_envelope)
    assert failed_envelope["content_digest"] == "hmac-sha256:" + "b" * 64
    assert failed_envelopes == {}
    assert response_payload(archived)["storage_state"] == "cold"
    assert response_payload(archived)["revision"] == 4
    assert stale_restore.value.code() is grpc.StatusCode.INVALID_ARGUMENT
    assert "restore CAS conflict" in (stale_restore.value.details() or "")
    assert cold is not None
    assert cold["storage_state"] == "cold"
    assert cold["revision"] == 4
    assert archive.purged == set()
