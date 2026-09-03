"""Tests for Worker-owned encrypted artifact cold offload components."""

from __future__ import annotations

import json

import pytest
from contextunity.worker.config import TraceArtifactOffloadProfile, WorkerConfig
from contextunity.worker.trace_artifact_archive import (
    S3TraceArtifactArchive,
    TraceArtifactArchiveError,
)
from pydantic import SecretStr, ValidationError

from .trace_artifact_archive_support import (
    _ACCESS_KEY,
    _SECRET_KEY,
    FakeS3,
    archive_envelope,
    archive_profile,
    archive_with_fake,
    assert_archive_error_is_redacted,
)


@pytest.mark.asyncio
async def test_archive_replay_restore_and_purge_are_identity_bound(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    fake = FakeS3()
    archive = archive_with_fake(monkeypatch, fake)
    envelope = archive_envelope()

    receipt = await archive.archive(envelope, source_revision=2)
    replay = await archive.archive(envelope, source_revision=2)
    assert replay == receipt
    assert await archive.restore(receipt) == envelope
    dumped = receipt.model_dump(mode="json")
    dumped_json = receipt.model_dump_json()
    assert "object_uri" not in dumped
    assert "objects.example" not in dumped_json
    assert "trace-artifacts" not in dumped_json

    await archive.purge(receipt)
    with pytest.raises(TraceArtifactArchiveError, match="read failed"):
        await archive.restore(receipt)


@pytest.mark.asyncio
async def test_archive_rejects_replay_readback_and_postwrite_mismatches(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    fake = FakeS3()
    archive = archive_with_fake(monkeypatch, fake)
    envelope = archive_envelope()
    await archive.archive(envelope, source_revision=2)

    # A duplicate key is a replay only when its backend bytes are exact.
    for readback in (None, b"tampered"):
        fake.readback = readback
        with pytest.raises(TraceArtifactArchiveError, match="replay conflict") as replay_exc:
            await archive.archive(envelope, source_revision=2)
        assert_archive_error_is_redacted(replay_exc.value)

    fake.readback = envelope.model_copy(update={"key_epoch": "epoch-b"}).model_dump_json().encode()
    with pytest.raises(TraceArtifactArchiveError, match="readback mismatch") as mismatch_exc:
        await archive.archive(envelope, source_revision=3)
    assert_archive_error_is_redacted(mismatch_exc.value)


@pytest.mark.asyncio
async def test_restore_rejects_malformed_backend_bytes_and_non_json(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    fake = FakeS3()
    archive = archive_with_fake(monkeypatch, fake)
    receipt = await archive.archive(archive_envelope(), source_revision=2)

    fake.readback = None
    with pytest.raises(TraceArtifactArchiveError, match="read is malformed") as malformed_exc:
        await archive.restore(receipt)
    assert_archive_error_is_redacted(malformed_exc.value)

    fake.readback = b"\xff"
    with pytest.raises(UnicodeDecodeError) as bytes_exc:
        await archive.restore(receipt)
    assert_archive_error_is_redacted(bytes_exc.value)

    fake.readback = b"not-json"
    with pytest.raises(ValidationError) as json_exc:
        await archive.restore(receipt)
    assert_archive_error_is_redacted(json_exc.value)


@pytest.mark.asyncio
async def test_purge_backend_failure_is_redacted_and_non_mutating(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    fake = FakeS3()
    archive = archive_with_fake(monkeypatch, fake)
    envelope = archive_envelope()
    receipt = await archive.archive(envelope, source_revision=2)
    fake.delete_error = RuntimeError(
        f"delete failed for https://objects.example/trace-artifacts with {_ACCESS_KEY}/{_SECRET_KEY}"
    )

    with pytest.raises(TraceArtifactArchiveError, match="purge failed") as purge_exc:
        await archive.purge(receipt)
    assert_archive_error_is_redacted(purge_exc.value)
    assert await archive.restore(receipt) == envelope


@pytest.mark.asyncio
async def test_offload_profile_is_closed_https_and_credentials_are_hidden(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    profile = archive_profile()
    dumped = json.dumps(profile.model_dump(mode="json"))
    assert _ACCESS_KEY not in repr(profile)
    assert _SECRET_KEY not in repr(profile)
    assert _ACCESS_KEY not in dumped
    assert _SECRET_KEY not in dumped
    with pytest.raises(ValidationError, match="credential-free HTTPS") as http_exc:
        TraceArtifactOffloadProfile(
            profile_id="cold-a",
            endpoint="http://objects.example",
            bucket="trace-artifacts",
            access_key_id=SecretStr(_ACCESS_KEY),
            secret_access_key=SecretStr(_SECRET_KEY),
        )
    assert _ACCESS_KEY not in str(http_exc.value)
    assert _SECRET_KEY not in str(http_exc.value)
    with pytest.raises(ValidationError, match="profile ids must be unique") as dup_exc:
        WorkerConfig(trace_artifact_offload_profiles=(profile, profile))
    assert _ACCESS_KEY not in str(dup_exc.value)
    assert _SECRET_KEY not in str(dup_exc.value)

    boto_kwargs: dict[str, object] = {}

    def client(*_args: object, **kwargs: object) -> FakeS3:
        boto_kwargs.update(kwargs)
        return FakeS3()

    monkeypatch.setattr("boto3.client", client)
    await S3TraceArtifactArchive(profile).archive(archive_envelope(), source_revision=2)
    assert boto_kwargs["aws_access_key_id"] == _ACCESS_KEY
    assert boto_kwargs["aws_secret_access_key"] == _SECRET_KEY
    assert boto_kwargs["endpoint_url"] == "https://objects.example"
