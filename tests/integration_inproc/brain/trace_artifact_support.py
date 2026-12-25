"""Shared harness, protocol-faithful ports, and payload builders for trace-artifact transport tests."""

from __future__ import annotations

from base64 import b64encode
from dataclasses import dataclass, field
from typing import TYPE_CHECKING
from uuid import UUID, uuid4

from contextunity.brain.service.brain_service import BrainService
from contextunity.brain.storage.sqlite import SqliteBrainStore
from contextunity.core import ContextUnit, contextunit_pb2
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
from contextunity.core.types import JsonDict

from tests.integration_inproc.brain.harness import BrainHarness

if TYPE_CHECKING:
    from contextunity.core.brain_pb2_grpc import BrainServiceAsyncStub

ARTIFACT_ID = UUID("11111111-1111-4111-8111-111111111111")
OWNER_WRITE = (Permissions.TRACE_WRITE, Permissions.TRACE_ARTIFACT_LIFECYCLE)
OWNER_READ = (Permissions.TRACE_READ, Permissions.TRACE_ARTIFACT_READ)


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


def trace_artifact_harness(archive: DeterministicArchive) -> BrainHarness:
    """Build a Brain harness whose service owns protected artifacts and one cold archive."""
    settings = ProtectedModelIOSettings(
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

    def build_service(storage: SqliteBrainStore) -> BrainService:
        return BrainService(
            storage=storage,
            trace_artifact_protector=DeterministicProtector(),
            trace_artifact_archive=archive,
            trace_artifact_settings=settings,
        )

    return BrainHarness(service_factory=build_service)


def artifact_metadata(
    harness: BrainHarness, *permissions: str, tenant_id: str = "tenant-a", user_id: str = "user-a"
) -> GrpcMetadata:
    """Sign raw-stub metadata for one project-a principal."""
    return harness.metadata(
        harness.token(tenant=tenant_id, permissions=permissions, project_id="project-a", user_id=user_id)
    )


def identity(*, project_id: str = "project-a") -> dict[str, str]:
    return {
        "tenant_id": "tenant-a",
        "project_id": project_id,
        "user_id": "user-a",
        "trace_id": "22222222-2222-4222-8222-222222222222",
        "graph_run_id": "33333333-3333-4333-8333-333333333333",
        "invocation_id": "44444444-4444-4444-8444-444444444444",
        "provider_attempt_id": "55555555-5555-4555-8555-555555555555",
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


def reserve_payload() -> dict[str, object]:
    return {
        "identity": identity(),
        "artifact_id": str(ARTIFACT_ID),
        "lifecycle_profile_id": "trace-artifacts-standard",
        "capture_policy_version": "contextunity.model-io-capture/v1",
        "request_parts": [part(0, "user", "secret request")],
    }


def finalize_payload() -> dict[str, object]:
    return {
        "identity": identity(),
        "artifact_id": str(ARTIFACT_ID),
        "expected_revision": 1,
        "provider_status": "succeeded",
        "response_parts": [part(0, "assistant", "secret response")],
    }


def read_payload(*, user_id: str = "user-a") -> dict[str, object]:
    return {
        "tenant_id": "tenant-a",
        "project_id": "project-a",
        "user_id": user_id,
        "artifact_id": str(ARTIFACT_ID),
    }


def lifecycle_payload(expected_revision: int, *, user_id: str = "user-a") -> dict[str, object]:
    return {
        **read_payload(user_id=user_id),
        "expected_revision": expected_revision,
        "lifecycle_profile_id": "trace-artifacts-standard",
    }


async def finalize_hot_artifact(harness: BrainHarness, stub: BrainServiceAsyncStub) -> None:
    """Reserve and finalize the canonical artifact, leaving it hot at revision 2."""
    write = artifact_metadata(harness, *OWNER_WRITE)
    await stub.ReserveExecutionTraceArtifact(request(reserve_payload()), metadata=write)
    await stub.FinalizeExecutionTraceArtifact(request(finalize_payload()), metadata=write)


async def stored_artifact(harness: BrainHarness) -> JsonDict | None:
    """Read the owner's canonical artifact row directly from storage."""
    return await harness.storage.get_execution_trace_artifact(
        tenant_id="tenant-a", project_id="project-a", user_id="user-a", artifact_id=str(ARTIFACT_ID)
    )
