"""Shield-owned purpose-bound protection for hot Execution Trace artifacts."""

from __future__ import annotations

from base64 import b64decode
from binascii import Error as BinasciiError

from contextunity.core.parsing import json_dumps, json_loads
from contextunity.core.sdk.execution_trace_artifacts import (
    ProtectedExecutionTraceArtifactEnvelope,
    ProtectExecutionTraceArtifactRequest,
    UnprotectedExecutionTraceArtifact,
    UnprotectExecutionTraceArtifactRequest,
)
from contextunity.core.signing.hmac import HmacBackend
from contextunity.core.types import is_object_dict
from cryptography.fernet import Fernet, InvalidToken

from .exceptions import ShieldValidationError

_KEY_EPOCH = "shield-master-v1"


class TraceArtifactProtector:
    """Keep artifact encryption and keyed-digest authority inside Shield."""

    def __init__(self, master_key: str) -> None:
        if not master_key:
            raise ShieldValidationError("trace artifact protection key is unavailable")
        try:
            self._fernet = Fernet(master_key.encode("ascii"))
        except (TypeError, ValueError) as exc:
            raise ShieldValidationError("trace artifact protection key is invalid") from exc
        self._digest_signer = HmacBackend(
            project_id="trace-artifact",
            project_secret=master_key,
            kid=_KEY_EPOCH,
        )

    def _digest(self, canonical: bytes) -> str:
        signature = self._digest_signer.sign(canonical).signature
        try:
            digest = b64decode(signature, validate=True).hex()
        except (BinasciiError, ValueError) as exc:
            raise ShieldValidationError("trace artifact digest generation failed") from exc
        return f"hmac-sha256:{digest}"

    def protect(
        self,
        request: ProtectExecutionTraceArtifactRequest,
    ) -> ProtectedExecutionTraceArtifactEnvelope:
        """Protect exact content with identity/purpose bound inside ciphertext."""
        canonical = json_dumps(
            request.model_dump(mode="json"),
            sort_keys=True,
            ensure_ascii=False,
        ).encode("utf-8")
        return ProtectedExecutionTraceArtifactEnvelope(
            purpose=request.purpose,
            identity=request.identity,
            artifact_id=request.artifact_id,
            ciphertext_b64=self._fernet.encrypt(canonical).decode("ascii"),
            content_digest=self._digest(canonical),
            algorithm="fernet-v1",
            key_epoch=_KEY_EPOCH,
        )

    def unprotect(
        self,
        request: UnprotectExecutionTraceArtifactRequest,
    ) -> UnprotectedExecutionTraceArtifact:
        """Recover content only when ciphertext, identity and keyed digest agree."""
        envelope = request.envelope
        try:
            canonical = self._fernet.decrypt(envelope.ciphertext_b64.encode("ascii"))
        except (InvalidToken, UnicodeEncodeError) as exc:
            raise ShieldValidationError("trace artifact ciphertext is invalid") from exc
        if self._digest(canonical) != envelope.content_digest:
            raise ShieldValidationError("trace artifact content digest mismatch")
        if envelope.key_epoch != _KEY_EPOCH:
            raise ShieldValidationError("trace artifact protection key epoch mismatch")
        decoded = json_loads(canonical)
        if not is_object_dict(decoded):
            raise ShieldValidationError("trace artifact protected envelope is malformed")
        try:
            protected_request = ProtectExecutionTraceArtifactRequest.model_validate(decoded)
        except ValueError as exc:
            raise ShieldValidationError("trace artifact protected envelope is malformed") from exc
        if (
            protected_request.purpose != envelope.purpose
            or protected_request.identity != envelope.identity
            or protected_request.artifact_id != envelope.artifact_id
        ):
            raise ShieldValidationError("trace artifact protection binding mismatch")
        return UnprotectedExecutionTraceArtifact(
            purpose=protected_request.purpose,
            identity=protected_request.identity,
            artifact_id=protected_request.artifact_id,
            plaintext_b64=protected_request.plaintext_b64,
            content_digest=envelope.content_digest,
        )


__all__ = ["TraceArtifactProtector"]
