"""Real grpc.aio trace-artifact authorization and isolation contracts."""

from __future__ import annotations

import grpc
import pytest
from contextunity.core import contextunit_pb2
from contextunity.core.permissions import Permissions
from contextunity.core.sdk.types import GrpcMetadata
from contextunity.core.types import is_json_dict

from tests.integration_inproc.brain.trace_artifact_support import (
    ARTIFACT_ID,
    OWNER_READ,
    OWNER_WRITE,
    DeterministicArchive,
    artifact_metadata,
    finalize_hot_artifact,
    finalize_payload,
    identity,
    lifecycle_payload,
    part,
    read_payload,
    request,
    reserve_payload,
    response_payload,
    stored_artifact,
    trace_artifact_harness,
)

pytestmark = [pytest.mark.integration, pytest.mark.inproc]

type _Rpc = grpc.aio.UnaryUnaryMultiCallable[contextunit_pb2.ContextUnit, contextunit_pb2.ContextUnit]


async def _rejection(rpc: _Rpc, payload: dict[str, object], metadata: GrpcMetadata) -> grpc.aio.AioRpcError:
    """Return the gRPC error of a call that must not succeed."""
    with pytest.raises(grpc.aio.AioRpcError) as error:
        await rpc(request(payload), metadata=metadata)
    return error.value


async def test_trace_artifact_reserve_denials_and_malformed_request() -> None:
    async with trace_artifact_harness(DeterministicArchive()) as harness, harness.stub() as stub:
        reserve = stub.ReserveExecutionTraceArtifact
        write = artifact_metadata(harness, Permissions.TRACE_WRITE)
        foreign_tenant = artifact_metadata(harness, Permissions.TRACE_WRITE, tenant_id="tenant-b")
        foreign_project = {**reserve_payload(), "identity": identity(project_id="project-b")}

        reserve_denied = await _rejection(reserve, reserve_payload(), artifact_metadata(harness))
        tenant_denied = await _rejection(reserve, reserve_payload(), foreign_tenant)
        binding_denied = await _rejection(reserve, foreign_project, write)
        malformed = await _rejection(reserve, {"artifact_id": str(ARTIFACT_ID)}, write)
        assert await stored_artifact(harness) is None
        reserved = await reserve(request(reserve_payload()), metadata=write)
        row = await stored_artifact(harness)

    assert response_payload(reserved)["revision"] == 1
    assert row is not None
    assert row["revision"] == 1
    assert reserve_denied.code() is grpc.StatusCode.PERMISSION_DENIED
    assert tenant_denied.code() is grpc.StatusCode.PERMISSION_DENIED
    assert binding_denied.code() is grpc.StatusCode.PERMISSION_DENIED
    assert malformed.code() is grpc.StatusCode.INVALID_ARGUMENT
    tenant_details = tenant_denied.details() or ""
    assert "tenant-a" not in tenant_details
    assert "tenant-b" not in tenant_details


async def test_trace_artifact_auth_matrix_and_denials_leave_no_mutation() -> None:
    async with trace_artifact_harness(DeterministicArchive()) as harness, harness.stub() as stub:
        write = artifact_metadata(harness, Permissions.TRACE_WRITE)
        reserved = await stub.ReserveExecutionTraceArtifact(request(reserve_payload()), metadata=write)
        assert response_payload(reserved)["revision"] == 1

        finalize = {
            **reserve_payload(),
            "expected_revision": 1,
            "provider_status": "succeeded",
            "response_parts": [part(0, "assistant", "secret response")],
        }
        trace_read = artifact_metadata(harness, Permissions.TRACE_READ)
        lifecycle = artifact_metadata(harness, Permissions.TRACE_ARTIFACT_LIFECYCLE)
        denials = {
            "protected-read": await _rejection(stub.GetExecutionTraceArtifact, read_payload(), trace_read),
            "finalize": await _rejection(stub.FinalizeExecutionTraceArtifact, finalize, lifecycle),
            "lifecycle": await _rejection(stub.ArchiveExecutionTraceArtifact, lifecycle_payload(1), write),
        }
        row = await stored_artifact(harness)

    for name, error in denials.items():
        assert error.code() is grpc.StatusCode.PERMISSION_DENIED, name
    assert row is not None
    assert row["revision"] == 1


async def test_trace_artifact_foreign_user_cannot_claim_a_reservation() -> None:
    archive = DeterministicArchive()
    async with trace_artifact_harness(archive) as harness, harness.stub() as stub:
        owner = artifact_metadata(harness, *OWNER_WRITE)
        foreign = artifact_metadata(harness, *OWNER_WRITE, *OWNER_READ, user_id="user-b")
        reserved = await stub.ReserveExecutionTraceArtifact(request(reserve_payload()), metadata=owner)
        assert response_payload(reserved)["revision"] == 1

        claimed_reserve = await _rejection(stub.ReserveExecutionTraceArtifact, reserve_payload(), foreign)
        claimed_finalize = await _rejection(stub.FinalizeExecutionTraceArtifact, finalize_payload(), foreign)
        finalized = await stub.FinalizeExecutionTraceArtifact(request(finalize_payload()), metadata=owner)
        owner_read = artifact_metadata(harness, *OWNER_READ)
        owner_detail = await stub.GetExecutionTraceArtifact(request(read_payload()), metadata=owner_read)
        row = await stored_artifact(harness)

    assert claimed_reserve.code() is grpc.StatusCode.PERMISSION_DENIED
    assert claimed_finalize.code() is grpc.StatusCode.PERMISSION_DENIED
    assert response_payload(finalized)["revision"] == 2
    assert response_payload(owner_detail)["storage_state"] == "hot"
    assert row is not None
    assert (row["revision"], row["storage_state"], row["archive_receipt"]) == (2, "hot", None)
    envelope = row["protected_envelope"]
    assert is_json_dict(envelope) and is_json_dict(envelope["identity"])
    assert envelope["identity"]["user_id"] == "user-a"
    assert archive.purged == set()


@pytest.mark.parametrize("foreign_tenant", [False, True], ids=["foreign-user", "foreign-tenant"])
async def test_trace_artifact_cross_user_denial_leaves_no_mutation(foreign_tenant: bool) -> None:
    archive = DeterministicArchive()
    async with trace_artifact_harness(archive) as harness, harness.stub() as stub:
        await finalize_hot_artifact(harness, stub)
        tenant_id = "tenant-b" if foreign_tenant else "tenant-a"
        foreign = artifact_metadata(harness, *OWNER_WRITE, *OWNER_READ, tenant_id=tenant_id, user_id="user-b")
        # A foreign user is denied both when claiming the owner's identity and when naming its own.
        errors: list[grpc.aio.AioRpcError] = []
        for user_id in ("user-a",) if foreign_tenant else ("user-a", "user-b"):
            for rpc, payload in (
                (stub.GetExecutionTraceArtifact, read_payload(user_id=user_id)),
                (stub.ArchiveExecutionTraceArtifact, lifecycle_payload(2, user_id=user_id)),
                (stub.RestoreExecutionTraceArtifact, lifecycle_payload(4, user_id=user_id)),
                (stub.PurgeExecutionTraceArtifact, lifecycle_payload(2, user_id=user_id)),
            ):
                errors.append(await _rejection(rpc, payload, foreign))
        owner_read = artifact_metadata(harness, *OWNER_READ)
        owner_detail = await stub.GetExecutionTraceArtifact(request(read_payload()), metadata=owner_read)
        row = await stored_artifact(harness)

    assert [error.code() for error in errors] == [grpc.StatusCode.PERMISSION_DENIED] * (4 if foreign_tenant else 8)
    if foreign_tenant:
        for details in (error.details() or "" for error in errors):
            assert "[SECURITY_ERROR]" in details
            assert not [leak for leak in ("tenant-a", "tenant-b", "user-a", str(ARTIFACT_ID)) if leak in details]
    assert response_payload(owner_detail)["storage_state"] == "hot"
    assert row is not None
    assert (row["revision"], row["storage_state"], row["archive_receipt"]) == (2, "hot", None)
    envelope = row["protected_envelope"]
    assert is_json_dict(envelope) and is_json_dict(envelope["identity"])
    assert envelope["identity"]["user_id"] == "user-a"
    assert archive.purged == set()
