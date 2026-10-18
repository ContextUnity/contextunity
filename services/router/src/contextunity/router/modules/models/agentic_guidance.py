"""Verify and apply the release-owned Agentic Ethos policy before model I/O.

The policy changes model input only. It never grants a tool capability or an
external-effect authorization; those remain independent security boundaries.
"""

from __future__ import annotations

from base64 import b64encode
from functools import lru_cache
from hashlib import sha256
from json import dumps as canonical_dumps
from typing import ClassVar

from contextunity.core.ed25519 import Ed25519Backend
from contextunity.core.sdk.agentic_guidance import (
    AGENTIC_GUIDANCE_POLICY_V1_DIGEST,
    INVOCATION_PURPOSES_V1,
    AgenticGuidanceDescriptor,
    AgenticGuidanceEnvelope,
    AgenticGuidanceEvidence,
    AgenticGuidanceMode,
    InvocationOrigin,
    InvocationPurpose,
    trusted_agentic_guidance_artifact_v1,
)
from pydantic import BaseModel, ConfigDict, Field, model_validator


class AgenticGuidanceRelease(BaseModel):
    """Verify content, classification, and provenance as one immutable release unit."""

    model_config: ClassVar[ConfigDict] = ConfigDict(
        extra="forbid",
        frozen=True,
        hide_input_in_errors=True,
    )

    release_id: str = Field(min_length=1, max_length=128, pattern=r"[A-Za-z0-9][A-Za-z0-9._-]*")
    artifact_version: str = Field(
        min_length=1,
        max_length=128,
        pattern=r"[A-Za-z0-9][A-Za-z0-9._-]*",
    )
    artifact_content: str = Field(min_length=1, max_length=4096, repr=False)
    artifact_digest: str = Field(pattern=r"[0-9a-f]{64}")
    policy_version: str = Field(
        min_length=1,
        max_length=128,
        pattern=r"[A-Za-z0-9][A-Za-z0-9._-]*",
    )
    policy_digest: str = Field(pattern=r"[0-9a-f]{64}")
    origin_purposes: tuple[tuple[InvocationOrigin, InvocationPurpose], ...]
    release_signature: str = Field(min_length=1, max_length=256)

    def signed_content(self) -> bytes:
        """Build the canonical bytes whose signature binds policy and content."""
        payload = {
            "release_id": self.release_id,
            "artifact_version": self.artifact_version,
            "artifact_content": self.artifact_content,
            "artifact_digest": self.artifact_digest,
            "policy_version": self.policy_version,
            "policy_digest": self.policy_digest,
            "origin_purposes": {
                origin.value: purpose.value for origin, purpose in self.origin_purposes
            },
        }
        return canonical_dumps(payload, sort_keys=True, separators=(",", ":")).encode("utf-8")

    @model_validator(mode="after")
    def validate_release_integrity(self) -> "AgenticGuidanceRelease":
        """Fail loading when content, classifications, or signature were altered."""
        self.envelope()
        origins = tuple(origin for origin, _purpose in self.origin_purposes)
        if len(origins) != len(set(origins)) or set(origins) != set(InvocationOrigin):
            raise ValueError("agentic guidance policy must classify every registered origin once")
        serialized = {origin.value: purpose.value for origin, purpose in self.origin_purposes}
        actual_policy_digest = sha256(
            canonical_dumps(serialized, sort_keys=True, separators=(",", ":")).encode("utf-8")
        ).hexdigest()
        if actual_policy_digest != self.policy_digest:
            raise ValueError("agentic guidance policy digest does not match origin registry")
        payload = b64encode(self.signed_content()).decode("ascii")
        token = f"agentic-guidance-v1.{payload}.{self.release_signature}"
        verified = Ed25519Backend(
            public_key_b64=_RELEASE_PUBLIC_KEY_B64,
            kid="agentic-guidance-v1",
        ).verify(token)
        if verified != self.signed_content():
            raise ValueError("agentic guidance release signature is invalid")
        return self

    def envelope(self) -> AgenticGuidanceEnvelope:
        """Construct the verified instruction input used only inside the gateway."""
        return AgenticGuidanceEnvelope(
            artifact_version=self.artifact_version,
            content=self.artifact_content,
            content_digest=self.artifact_digest,
        )

    def purpose_for(self, origin: InvocationOrigin) -> InvocationPurpose:
        """Return the signed classification for one registered origin."""
        for registered_origin, purpose in self.origin_purposes:
            if registered_origin is origin:
                return purpose
        raise ValueError("unregistered invocation origin")

    def descriptor(self) -> AgenticGuidanceDescriptor:
        """Project only the verified identity that may enter Trace or telemetry."""
        envelope = self.envelope()
        return AgenticGuidanceDescriptor(
            artifact_id=envelope.artifact_id,
            artifact_version=envelope.artifact_version,
            content_digest=envelope.content_digest,
            release_id=self.release_id,
        )


class AgenticGuidancePolicy:
    """Derive applicability and compose guidance without caller-controlled policy input."""

    def __init__(self, release: AgenticGuidanceRelease) -> None:
        self._release = release
        self._envelope = release.envelope()

    def resolve(self, origin: InvocationOrigin) -> AgenticGuidanceEvidence:
        """Derive purpose and mode from the complete signed origin registry."""
        purpose = self._release.purpose_for(origin)
        mode = (
            AgenticGuidanceMode.REQUIRED
            if purpose
            in {
                InvocationPurpose.AGENTIC_PLANNING,
                InvocationPurpose.AGENTIC_REASONING,
                InvocationPurpose.AGENTIC_EXECUTION,
            }
            else AgenticGuidanceMode.FORBIDDEN
        )
        return AgenticGuidanceEvidence(
            origin=origin,
            purpose=purpose,
            mode=mode,
            outcome="applied_once" if mode is AgenticGuidanceMode.REQUIRED else "not_applicable",
            policy_version=self._release.policy_version,
            policy_digest=self._release.policy_digest,
            descriptor=self._release.descriptor() if mode is AgenticGuidanceMode.REQUIRED else None,
        )

    def apply(
        self,
        *,
        system: str | None,
        input_texts: tuple[str, ...] = (),
        evidence: AgenticGuidanceEvidence,
    ) -> str | None:
        """Compose once and reject the signed artifact across all caller text blocks."""
        caller_text = ((system,) if system is not None else ()) + input_texts
        compact_guidance = "".join(self._envelope.content.split())
        compact_blocks = tuple("".join(text.split()) for text in caller_text)
        already_embedded = any(
            compact_guidance in block for block in compact_blocks
        ) or compact_guidance in "".join(compact_blocks)
        if already_embedded:
            if evidence.mode is AgenticGuidanceMode.FORBIDDEN:
                raise ValueError("forbidden invocation contains agentic guidance")
            raise ValueError("model request already contains agentic guidance")
        if evidence.mode is AgenticGuidanceMode.FORBIDDEN:
            return system
        if evidence.descriptor is None:
            raise ValueError("required guidance evidence has no descriptor")
        if evidence.descriptor != self._release.descriptor():
            raise ValueError("evidence does not match the active guidance release")
        return (
            self._envelope.content
            if system is None or not system
            else f"{self._envelope.content}\n\n{system}"
        )


_RELEASE_PUBLIC_KEY_B64 = "MCowBQYDK2VwAyEAZA9wvwRcFZzQV6nyFbcGqvZ+ygFAR6gcWEgX2mSeVaI="
_CURRENT_CONTENT = (
    "Preserve the operator's declared intent and authority. Do not invent, conceal, or exceed "
    "side effects. When a consequential action is uncertain, return the uncertainty for policy "
    "or review; do not assume permission."
)
_LKG_CONTENT = (
    "Preserve the operator's declared intent and authority. Do not invent or exceed side effects. "
    "Return consequential uncertainty for policy or review; never assume permission."
)
_RELEASE_SIGNATURES = {
    "2026.07.1": (
        "hec7Eaj1ou69G0b2CIigNqE1eS3U0GCeFZ79NWHmxyy45CBsdJhiE7YqkNLFE4AP3Jn/KOwQm3V/1Iq6NCMRAA=="
    ),
    "2026.07.0": (
        "TzUF7TKCrh4yqja31pw442dHEt2LN54LyeRmEHhryXxM+wlakzqNMP2W4lrX0O6ubwLZyvt5CluG1/Sc33gVCA=="
    ),
}


@lru_cache(maxsize=2)
def resolve_agentic_guidance_release(release_id: str) -> AgenticGuidanceRelease:
    """Accept only a signed current or last-known-good release packaged by operators."""
    if release_id == "2026.07.1":
        content = _CURRENT_CONTENT
    elif release_id == "2026.07.0":
        content = _LKG_CONTENT
    else:
        raise ValueError("unknown agentic guidance release")
    artifact_version, digest = trusted_agentic_guidance_artifact_v1(release_id)
    return AgenticGuidanceRelease(
        release_id=release_id,
        artifact_version=artifact_version,
        artifact_content=content,
        artifact_digest=digest,
        policy_version="v1",
        policy_digest=AGENTIC_GUIDANCE_POLICY_V1_DIGEST,
        origin_purposes=INVOCATION_PURPOSES_V1,
        release_signature=_RELEASE_SIGNATURES[release_id],
    )


def default_agentic_guidance_release() -> AgenticGuidanceRelease:
    """Resolve the release used when the operator has not selected an LKG rollback."""
    return resolve_agentic_guidance_release("2026.07.1")


def create_agentic_guidance_policy() -> AgenticGuidancePolicy:
    """Pin the operator-selected signed release for a newly created gateway."""
    from contextunity.router.core.config import get_core_config

    release_id = get_core_config().agentic_guidance.release_id
    return AgenticGuidancePolicy(resolve_agentic_guidance_release(release_id))


__all__ = [
    "AgenticGuidancePolicy",
    "AgenticGuidanceRelease",
    "create_agentic_guidance_policy",
    "default_agentic_guidance_release",
    "resolve_agentic_guidance_release",
]
