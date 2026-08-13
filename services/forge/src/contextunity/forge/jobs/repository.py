"""Public compatibility facade for the decomposed Forge jobs repository."""

from __future__ import annotations

from .repository_admission import RepositoryAdmissionMixin
from .repository_claims import RepositoryClaimsMixin
from .repository_contract import (
    MAX_ACTIVE_JOBS,
    MAX_CONSUMER_KEY_CHARS,
    MAX_EVENT_LIMIT,
    MAX_EVENTS,
    MAX_LEASE_SECONDS,
    MAX_PAYLOAD_BYTES,
    MAX_PROGRESS_ITEMS,
    MAX_SUBSCRIPTION_SECONDS,
    MAX_SUBSCRIPTIONS,
    MAX_TERMINAL_JOBS,
    MAX_TEXT_CHARS,
    EnqueuePolicy,
)
from .repository_receipts import RepositoryReceiptsMixin
from .repository_schema import RepositorySchemaMixin
from .repository_subscriptions import RepositorySubscriptionsMixin


class ForgeJobRepository(
    RepositorySchemaMixin,
    RepositoryAdmissionMixin,
    RepositoryClaimsMixin,
    RepositorySubscriptionsMixin,
    RepositoryReceiptsMixin,
):
    """One workspace-scoped durable queue with fenced claims and subscriptions."""


__all__ = [
    "ForgeJobRepository",
    "EnqueuePolicy",
    "MAX_ACTIVE_JOBS",
    "MAX_CONSUMER_KEY_CHARS",
    "MAX_EVENTS",
    "MAX_EVENT_LIMIT",
    "MAX_LEASE_SECONDS",
    "MAX_PAYLOAD_BYTES",
    "MAX_PROGRESS_ITEMS",
    "MAX_SUBSCRIPTIONS",
    "MAX_SUBSCRIPTION_SECONDS",
    "MAX_TERMINAL_JOBS",
    "MAX_TEXT_CHARS",
]
