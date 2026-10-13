"""C0-selected S3-compatible cold storage for opaque Shield artifact envelopes."""

from __future__ import annotations

import asyncio
from importlib import import_module
from uuid import NAMESPACE_URL, UUID, uuid5

from contextunity.core.narrowing import object_attr
from contextunity.core.parsing import json_dumps, json_loads
from contextunity.core.sdk.execution_trace_artifacts import (
    ExecutionTraceArtifactArchiveReceipt,
    ExecutionTraceArtifactIdentity,
    ProtectedExecutionTraceArtifactEnvelope,
)
from contextunity.core.types import is_json_dict
from pydantic import TypeAdapter

from .config import TraceArtifactOffloadProfile


class TraceArtifactArchiveError(RuntimeError):
    """Bounded archive failure that never includes provider/object-store detail."""


def _call(client: object, method_name: str, **kwargs: object) -> object:
    method = object_attr(client, method_name)
    if not callable(method):
        raise TraceArtifactArchiveError("trace artifact archive client is invalid")
    return method(**kwargs)


def _client(profile: TraceArtifactOffloadProfile) -> object:
    boto3_module: object = import_module("boto3")
    factory = object_attr(boto3_module, "client")
    if not callable(factory):
        raise TraceArtifactArchiveError("trace artifact archive client is unavailable")
    raw = factory(
        "s3",
        endpoint_url=profile.endpoint,
        region_name=profile.region,
        aws_access_key_id=profile.access_key_id.get_secret_value(),
        aws_secret_access_key=profile.secret_access_key.get_secret_value(),
    )
    return TypeAdapter(object).validate_python(raw)


def _generation(
    envelope: ProtectedExecutionTraceArtifactEnvelope,
    source_revision: int,
) -> UUID:
    return uuid5(
        NAMESPACE_URL,
        "/".join(
            (
                envelope.identity.tenant_id,
                envelope.identity.project_id,
                str(envelope.identity.graph_run_id),
                str(envelope.identity.provider_attempt_id),
                str(envelope.artifact_id),
                str(source_revision),
                envelope.content_digest,
            )
        ),
    )


def _key(identity: ExecutionTraceArtifactIdentity, artifact_id: UUID, generation: UUID) -> str:
    return "/".join(
        (
            "execution-trace-artifacts",
            identity.tenant_id,
            identity.project_id,
            str(identity.graph_run_id),
            str(identity.provider_attempt_id),
            str(artifact_id),
            f"{generation}.json",
        )
    )


class S3TraceArtifactArchive:
    """Store and restore ciphertext under exact attempt identity without deduplication."""

    def __init__(self, profile: TraceArtifactOffloadProfile) -> None:
        self._profile = profile
        self._client = _client(profile)

    async def archive(
        self,
        envelope: ProtectedExecutionTraceArtifactEnvelope,
        *,
        source_revision: int,
    ) -> ExecutionTraceArtifactArchiveReceipt:
        generation = _generation(envelope, source_revision)
        key = _key(envelope.identity, envelope.artifact_id, generation)
        body = json_dumps(
            envelope.model_dump(mode="json"),
            sort_keys=True,
            ensure_ascii=False,
        ).encode("utf-8")

        def _put() -> None:
            try:
                _call(
                    self._client,
                    "put_object",
                    Bucket=self._profile.bucket,
                    Key=key,
                    Body=body,
                    ContentType="application/json",
                    IfNoneMatch="*",
                    Metadata={"content-digest": envelope.content_digest},
                )
            except Exception as exc:
                # Same-key replay is admitted only after exact readback.
                try:
                    response = _call(
                        self._client,
                        "get_object",
                        Bucket=self._profile.bucket,
                        Key=key,
                    )
                    response_dict = object_attr(response, "get")
                    raw_body = response_dict("Body") if callable(response_dict) else None
                    reader = object_attr(raw_body, "read")
                    existing = reader() if callable(reader) else None
                except Exception as read_exc:
                    raise TraceArtifactArchiveError("trace artifact archive write failed") from read_exc
                if existing != body:
                    raise TraceArtifactArchiveError("trace artifact archive replay conflict") from exc

        await asyncio.to_thread(_put)
        receipt = ExecutionTraceArtifactArchiveReceipt(
            artifact_id=envelope.artifact_id,
            identity=envelope.identity,
            content_digest=envelope.content_digest,
            offload_profile_id=self._profile.profile_id,
            archive_generation=generation,
            source_revision=source_revision,
        )
        restored = await self.restore(receipt)
        if restored != envelope:
            raise TraceArtifactArchiveError("trace artifact archive readback mismatch")
        return receipt

    async def restore(
        self,
        receipt: ExecutionTraceArtifactArchiveReceipt,
    ) -> ProtectedExecutionTraceArtifactEnvelope:
        key = _key(receipt.identity, receipt.artifact_id, receipt.archive_generation)

        def _get() -> bytes:
            try:
                response = _call(
                    self._client,
                    "get_object",
                    Bucket=self._profile.bucket,
                    Key=key,
                )
                getter = object_attr(response, "get")
                raw_body = getter("Body") if callable(getter) else None
                reader = object_attr(raw_body, "read")
                value = reader() if callable(reader) else None
            except Exception as exc:
                raise TraceArtifactArchiveError("trace artifact archive read failed") from exc
            if not isinstance(value, bytes):
                raise TraceArtifactArchiveError("trace artifact archive read is malformed")
            return value

        raw = await asyncio.to_thread(_get)
        parsed = json_loads(raw.decode("utf-8"))
        if not is_json_dict(parsed):
            raise TraceArtifactArchiveError("trace artifact archive content is malformed")
        envelope = ProtectedExecutionTraceArtifactEnvelope.model_validate(parsed)
        if (
            envelope.identity != receipt.identity
            or envelope.artifact_id != receipt.artifact_id
            or envelope.content_digest != receipt.content_digest
        ):
            raise TraceArtifactArchiveError("trace artifact archive binding mismatch")
        return envelope

    async def purge(self, receipt: ExecutionTraceArtifactArchiveReceipt) -> None:
        key = _key(receipt.identity, receipt.artifact_id, receipt.archive_generation)

        def _delete() -> None:
            try:
                _call(
                    self._client,
                    "delete_object",
                    Bucket=self._profile.bucket,
                    Key=key,
                )
            except Exception as exc:
                raise TraceArtifactArchiveError("trace artifact archive purge failed") from exc

        await asyncio.to_thread(_delete)


__all__ = ["S3TraceArtifactArchive", "TraceArtifactArchiveError"]
