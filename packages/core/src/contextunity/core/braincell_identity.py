"""Canonical BrainCell content-hash policy and closed identity inputs."""

from __future__ import annotations

from hashlib import sha256

from pydantic import Field, model_validator

from .parsing import json_dumps
from .sdk.types import StrictPayloadModel
from .types import JsonDict


class BrainCellIdentityInput(StrictPayloadModel):
    """Closed producer-selected input to the canonical BrainCell hash policy."""

    source_type: str | None = Field(default=None, min_length=1, max_length=128)
    fact_key: str | None = Field(default=None, min_length=1, max_length=256)

    @model_validator(mode="after")
    def validate_source_policy(self) -> "BrainCellIdentityInput":
        if self.source_type == "synthesis" and self.fact_key is None:
            raise ValueError("synthesis BrainCell identity requires fact_key")
        if self.source_type != "synthesis" and self.fact_key is not None:
            raise ValueError("fact_key is valid only for synthesis BrainCell identity")
        return self


def normalize_braincell_content(content: str) -> str:
    """Normalize insignificant whitespace without changing semantic casing."""
    return " ".join(content.split())


def exact_content_fingerprint(*, tenant_id: str, user_id: str | None, cell_kind: str, content: str) -> str:
    """Build a producer-neutral fingerprint for exact duplicate detection."""
    fingerprint: JsonDict = {
        "tenant_id": tenant_id.strip(),
        "user_id": user_id.strip() if user_id is not None else None,
        "cell_kind": cell_kind.strip(),
        "content": normalize_braincell_content(content),
    }
    body = json_dumps(fingerprint, sort_keys=True).encode("utf-8")
    return "sha256:" + sha256(body).hexdigest()


def braincell_identity_input(
    *,
    source_type: str | None,
    metadata: JsonDict | None = None,
) -> BrainCellIdentityInput:
    """Build the closed hash input; only synthesis consumes metadata.fact_key."""
    fact_key: str | None = None
    if source_type == "synthesis":
        raw_fact_key = (metadata or {}).get("fact_key")
        if isinstance(raw_fact_key, str) and raw_fact_key.strip():
            fact_key = raw_fact_key.strip()
    return BrainCellIdentityInput(source_type=source_type, fact_key=fact_key)


def _source_owned_content_hash(
    *,
    producer: str,
    tenant_id: str,
    user_id: str | None,
    cell_kind: str,
    content: str,
    producer_key: str | None = None,
) -> str:
    """Build an idempotency hash whose ownership stays with one producer."""
    fingerprint: JsonDict = {
        "producer": producer.strip(),
        "content_fingerprint": exact_content_fingerprint(
            tenant_id=tenant_id,
            user_id=user_id,
            cell_kind=cell_kind,
            content=content,
        ),
    }
    if producer_key is not None:
        fingerprint["producer_key"] = producer_key.strip()
    body = json_dumps(fingerprint, sort_keys=True).encode("utf-8")
    return "sha256:" + sha256(body).hexdigest()


def canonical_braincell_content_hash(
    *,
    identity: BrainCellIdentityInput,
    tenant_id: str,
    user_id: str | None,
    cell_kind: str,
    content: str,
) -> str:
    """Return the sole canonical content hash for a producer-owned BrainCell."""
    if identity.source_type == "documentation":
        return "sha256:" + sha256(content.encode("utf-8")).hexdigest()
    return _source_owned_content_hash(
        producer=identity.source_type or "manual",
        tenant_id=tenant_id,
        user_id=user_id,
        cell_kind=cell_kind,
        content=content,
        producer_key=identity.fact_key,
    )


__all__ = [
    "BrainCellIdentityInput",
    "braincell_identity_input",
    "canonical_braincell_content_hash",
    "exact_content_fingerprint",
    "normalize_braincell_content",
]
