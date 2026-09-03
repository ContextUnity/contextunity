"""Typed test adapters for public embedding-queue receipts."""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass


def _required_string(receipt: Mapping[str, object], field: str) -> str:
    value = receipt.get(field)
    assert isinstance(value, str), f"embedding queue receipt {field!r} must be a string"
    return value


def _required_bool(receipt: Mapping[str, object], field: str) -> bool:
    value = receipt.get(field)
    assert isinstance(value, bool), f"embedding queue receipt {field!r} must be a bool"
    return value


@dataclass(frozen=True)
class EmbeddingEnqueueReceipt:
    """Validated public enqueue response used only by Brain queue tests."""

    job_id: str
    status: str
    accepted: bool
    idempotency_key: str
    requeued: bool

    @classmethod
    def from_json(cls, receipt: Mapping[str, object]) -> EmbeddingEnqueueReceipt:
        requeued = receipt.get("requeued", False)
        assert isinstance(requeued, bool), "embedding queue receipt 'requeued' must be a bool"
        return cls(
            job_id=_required_string(receipt, "job_id"),
            status=_required_string(receipt, "status"),
            accepted=_required_bool(receipt, "accepted"),
            idempotency_key=_required_string(receipt, "idempotency_key"),
            requeued=requeued,
        )


@dataclass(frozen=True)
class EmbeddingJobLease:
    """Validated public claim response used only by Brain queue tests."""

    job_id: str
    lease_id: str

    @classmethod
    def from_json(cls, receipt: Mapping[str, object]) -> EmbeddingJobLease:
        return cls(
            job_id=_required_string(receipt, "job_id"),
            lease_id=_required_string(receipt, "lease_id"),
        )
