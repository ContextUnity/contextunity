"""Real grpc.aio trace-artifact archive, restore, purge, and CAS contracts."""

from __future__ import annotations

import grpc
import pytest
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


async def test_trace_artifact_reserve_and_finalize_return_a_hot_reference() -> None:
    async with trace_artifact_harness(DeterministicArchive()) as harness, harness.stub() as stub:
        write = artifact_metadata(harness, *OWNER_WRITE)
        reserved = await stub.ReserveExecutionTraceArtifact(request(reserve_payload()), metadata=write)
        finalized = await stub.FinalizeExecutionTraceArtifact(request(finalize_payload()), metadata=write)

    assert response_payload(reserved)["outcome"] == "created"
    assert response_payload(finalized)["artifact_ref"] == {
        "artifact_id": str(ARTIFACT_ID),
        "identity": identity(),
        "capture_state": "captured",
        "storage_state": "hot",
        "content_digest": "hmac-sha256:" + "b" * 64,
        "request_bytes": 14,
        "response_bytes": 15,
    }


async def test_trace_artifact_archive_replay_is_idempotent_and_cold_reads_are_redacted() -> None:
    async with trace_artifact_harness(DeterministicArchive()) as harness, harness.stub() as stub:
        write = artifact_metadata(harness, *OWNER_WRITE)
        read = artifact_metadata(harness, *OWNER_READ)
        await finalize_hot_artifact(harness, stub)
        archived = await stub.ArchiveExecutionTraceArtifact(request(lifecycle_payload(2)), metadata=write)
        replayed = await stub.ArchiveExecutionTraceArtifact(request(lifecycle_payload(2)), metadata=write)
        cold = response_payload(await stub.GetExecutionTraceArtifact(request(read_payload()), metadata=read))

    assert response_payload(archived)["storage_state"] == "cold"
    assert response_payload(archived)["revision"] == 4
    assert response_payload(replayed) == {"artifact_id": str(ARTIFACT_ID), "storage_state": "cold", "revision": 4}
    assert cold["storage_state"] == "cold"
    assert cold["revision"] == 4
    assert cold["content_digest"] == "hmac-sha256:" + "b" * 64
    assert "content" not in cold
    assert "protected_envelope" not in cold
    assert "archive_receipt" not in cold
    assert "secret" not in str(cold)


async def test_trace_artifact_lifecycle_replay_cas_and_redacted_tombstone() -> None:
    archive = DeterministicArchive()
    async with trace_artifact_harness(archive) as harness, harness.stub() as stub:
        write = artifact_metadata(harness, *OWNER_WRITE)
        read = artifact_metadata(harness, *OWNER_READ)
        await finalize_hot_artifact(harness, stub)
        await stub.ArchiveExecutionTraceArtifact(request(lifecycle_payload(2)), metadata=write)
        # Restore and purge must survive a replayed archive and a cold read.
        await stub.ArchiveExecutionTraceArtifact(request(lifecycle_payload(2)), metadata=write)
        await stub.GetExecutionTraceArtifact(request(read_payload()), metadata=read)
        restored = await stub.RestoreExecutionTraceArtifact(request(lifecycle_payload(4)), metadata=write)
        detail = response_payload(await stub.GetExecutionTraceArtifact(request(read_payload()), metadata=read))
        purged = await stub.PurgeExecutionTraceArtifact(request(lifecycle_payload(7)), metadata=write)
        replayed = await stub.PurgeExecutionTraceArtifact(request(lifecycle_payload(7)), metadata=write)
        tombstone = response_payload(await stub.GetExecutionTraceArtifact(request(read_payload()), metadata=read))

    assert response_payload(restored)["storage_state"] == "hot"
    assert detail["content"] == {
        "content_schema": "contextunity.model-io-content/v1",
        "request_parts": [part(0, "user", "secret request")],
        "response_parts": [part(0, "assistant", "secret response")],
        "provider_status": "succeeded",
    }
    assert response_payload(purged)["storage_state"] == "purged"
    assert response_payload(replayed) == {"artifact_id": str(ARTIFACT_ID), "storage_state": "purged", "revision": 9}
    assert archive.purged == {ARTIFACT_ID}
    assert tombstone["storage_state"] == "purged"
    assert tombstone["purged_at"]
    assert tombstone["tenant_id"] == "tenant-a"
    assert tombstone["project_id"] == "project-a"
    assert "secret" not in str(tombstone)
    assert not {"content", "protected_envelope", "archive_receipt"} & tombstone.keys()


async def test_trace_artifact_archive_failure_is_atomic_and_retryable() -> None:
    archive = DeterministicArchive(fail_archive=True)
    async with trace_artifact_harness(archive) as harness, harness.stub() as stub:
        write = artifact_metadata(harness, *OWNER_WRITE)
        await finalize_hot_artifact(harness, stub)
        with pytest.raises(grpc.aio.AioRpcError) as archive_failed:
            await stub.ArchiveExecutionTraceArtifact(request(lifecycle_payload(2)), metadata=write)
        failed_row = await stored_artifact(harness)
        failed_envelopes = dict(archive.envelopes)
        archive.fail_archive = False
        archived = await stub.ArchiveExecutionTraceArtifact(request(lifecycle_payload(2)), metadata=write)
        cold = await stored_artifact(harness)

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
    assert cold is not None
    assert (cold["storage_state"], cold["revision"]) == ("cold", 4)
    assert archive.purged == set()


async def test_trace_artifact_stale_restore_leaves_the_cold_row_unchanged() -> None:
    archive = DeterministicArchive()
    async with trace_artifact_harness(archive) as harness, harness.stub() as stub:
        write = artifact_metadata(harness, *OWNER_WRITE)
        await finalize_hot_artifact(harness, stub)
        await stub.ArchiveExecutionTraceArtifact(request(lifecycle_payload(2)), metadata=write)
        with pytest.raises(grpc.aio.AioRpcError) as stale_restore:
            await stub.RestoreExecutionTraceArtifact(request(lifecycle_payload(3)), metadata=write)
        cold = await stored_artifact(harness)

    assert stale_restore.value.code() is grpc.StatusCode.INVALID_ARGUMENT
    assert "restore CAS conflict" in (stale_restore.value.details() or "")
    assert cold is not None
    assert cold["storage_state"] == "cold"
    assert cold["revision"] == 4
    assert archive.purged == set()
