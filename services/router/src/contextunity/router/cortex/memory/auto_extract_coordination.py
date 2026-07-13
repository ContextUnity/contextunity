"""Cross-runtime coordination boundary for auto-extraction."""

from __future__ import annotations

import asyncio
import time
from dataclasses import dataclass
from hashlib import sha256
from secrets import token_urlsafe
from typing import Protocol

from contextunity.core.exceptions import ConfigurationError
from contextunity.core.parsing import json_dumps

from contextunity.router.core.config.main import get_core_config
from contextunity.router.modules.providers.redis import RedisProvider

from .auto_extract_contracts import AutoExtractTrigger

_DONE = "done"


class AtomicCoordinationStore(Protocol):
    """Minimal atomic key operations required from deployed coordination."""

    async def set_if_absent(self, key: str, value: str, *, ttl_seconds: int) -> bool: ...

    async def get_required(self, key: str) -> str | None: ...

    async def compare_and_delete(self, key: str, expected: str) -> bool: ...

    async def compare_and_set(
        self,
        key: str,
        expected: str,
        value: str,
        *,
        ttl_seconds: int | None,
    ) -> bool: ...


@dataclass(frozen=True)
class ExtractionLease:
    """Ownership token plus success transition for one extraction attempt."""

    key: str
    token: str
    success_ttl_seconds: int | None
    retain_success: bool


@dataclass(frozen=True)
class CoordinationDecision:
    """Either an acquired lease or a stable skip reason."""

    lease: ExtractionLease | None = None
    reason: str | None = None


class ExtractionCoordinator(Protocol):
    """Runtime-independent extraction lease contract."""

    async def acquire(
        self,
        *,
        trigger: AutoExtractTrigger,
        tenant_id: str,
        user_id: str,
        conversation_hash: str,
        hash_dedup: bool,
        cooldown_seconds: int,
        lease_seconds: int,
    ) -> CoordinationDecision: ...

    async def complete(self, lease: ExtractionLease, *, success: bool) -> bool: ...


def _coordination_key(
    *, trigger: AutoExtractTrigger, tenant_id: str, user_id: str, identity: str
) -> str:
    fingerprint = json_dumps(
        {
            "trigger": trigger,
            "tenant_id": tenant_id,
            "user_id": user_id,
            "identity": identity,
        },
        sort_keys=True,
    ).encode("utf-8")
    return "router:auto-extract:" + sha256(fingerprint).hexdigest()


def _lease_for(
    *,
    trigger: AutoExtractTrigger,
    tenant_id: str,
    user_id: str,
    conversation_hash: str,
    hash_dedup: bool,
    cooldown_seconds: int,
) -> ExtractionLease:
    user_turn = trigger == "user_message"
    identity = "user-cooldown" if user_turn else conversation_hash
    return ExtractionLease(
        key=_coordination_key(
            trigger=trigger,
            tenant_id=tenant_id,
            user_id=user_id,
            identity=identity,
        ),
        token=token_urlsafe(24),
        success_ttl_seconds=cooldown_seconds if user_turn and cooldown_seconds > 0 else None,
        retain_success=(user_turn and cooldown_seconds > 0) or hash_dedup,
    )


def _busy_reason(trigger: AutoExtractTrigger, value: str) -> str:
    if value != _DONE:
        return "extraction_in_progress"
    return "cooldown_active" if trigger == "user_message" else "hash_dedup"


@dataclass
class _MemoryEntry:
    value: str
    expires_at: float | None


class InMemoryExtractionCoordinator:
    """Single-process coordinator for local CLI and tests."""

    def __init__(self) -> None:
        self._entries: dict[str, _MemoryEntry] = {}
        self._lock = asyncio.Lock()

    def reset(self) -> None:
        """Clear local state between local runtime sessions or tests."""
        self._entries.clear()

    async def acquire(
        self,
        *,
        trigger: AutoExtractTrigger,
        tenant_id: str,
        user_id: str,
        conversation_hash: str,
        hash_dedup: bool,
        cooldown_seconds: int,
        lease_seconds: int,
    ) -> CoordinationDecision:
        lease = _lease_for(
            trigger=trigger,
            tenant_id=tenant_id,
            user_id=user_id,
            conversation_hash=conversation_hash,
            hash_dedup=hash_dedup,
            cooldown_seconds=cooldown_seconds,
        )
        now = time.monotonic()
        async with self._lock:
            existing = self._entries.get(lease.key)
            if existing is not None and (existing.expires_at is None or existing.expires_at > now):
                return CoordinationDecision(reason=_busy_reason(trigger, existing.value))
            self._entries[lease.key] = _MemoryEntry(
                value=lease.token,
                expires_at=now + lease_seconds,
            )
        return CoordinationDecision(lease=lease)

    async def complete(self, lease: ExtractionLease, *, success: bool) -> bool:
        async with self._lock:
            current = self._entries.get(lease.key)
            if current is None or current.value != lease.token:
                return False
            if not success or not lease.retain_success:
                del self._entries[lease.key]
                return True
            expires_at = (
                time.monotonic() + lease.success_ttl_seconds
                if lease.success_ttl_seconds is not None
                else None
            )
            self._entries[lease.key] = _MemoryEntry(value=_DONE, expires_at=expires_at)
            return True


class RedisExtractionCoordinator:
    """Atomic multi-replica coordinator backed by Redis."""

    def __init__(self, store: AtomicCoordinationStore) -> None:
        self._store = store

    async def acquire(
        self,
        *,
        trigger: AutoExtractTrigger,
        tenant_id: str,
        user_id: str,
        conversation_hash: str,
        hash_dedup: bool,
        cooldown_seconds: int,
        lease_seconds: int,
    ) -> CoordinationDecision:
        lease = _lease_for(
            trigger=trigger,
            tenant_id=tenant_id,
            user_id=user_id,
            conversation_hash=conversation_hash,
            hash_dedup=hash_dedup,
            cooldown_seconds=cooldown_seconds,
        )
        acquired = await self._store.set_if_absent(
            lease.key, lease.token, ttl_seconds=lease_seconds
        )
        if not acquired:
            existing = await self._store.get_required(lease.key)
            return CoordinationDecision(reason=_busy_reason(trigger, existing or "active"))
        return CoordinationDecision(lease=lease)

    async def complete(self, lease: ExtractionLease, *, success: bool) -> bool:
        if not success or not lease.retain_success:
            return await self._store.compare_and_delete(lease.key, lease.token)
        return await self._store.compare_and_set(
            lease.key,
            lease.token,
            _DONE,
            ttl_seconds=lease.success_ttl_seconds,
        )


_coordinator: ExtractionCoordinator | None = None
_coordinator_signature: tuple[bool, bool, str] | None = None


def get_auto_extract_coordinator() -> ExtractionCoordinator:
    """Resolve the coordinator once from effective Router infrastructure config."""
    global _coordinator, _coordinator_signature
    config = get_core_config()
    signature = (config.local_mode, config.redis.enabled, config.redis.url)
    if _coordinator is not None and _coordinator_signature == signature:
        return _coordinator
    if config.local_mode:
        coordinator: ExtractionCoordinator = InMemoryExtractionCoordinator()
    else:
        if not config.redis.enabled or not config.redis.url:
            raise ConfigurationError("auto-extract requires Redis outside explicit local_mode")
        coordinator = RedisExtractionCoordinator(RedisProvider.from_url(config.redis.url))
    _coordinator = coordinator
    _coordinator_signature = signature
    return coordinator


def reset_auto_extract_coordinator() -> None:
    """Reset config-derived coordinator state for local runtimes and tests."""
    global _coordinator, _coordinator_signature
    if isinstance(_coordinator, InMemoryExtractionCoordinator):
        _coordinator.reset()
    _coordinator = None
    _coordinator_signature = None


__all__ = [
    "AtomicCoordinationStore",
    "CoordinationDecision",
    "ExtractionCoordinator",
    "ExtractionLease",
    "InMemoryExtractionCoordinator",
    "RedisExtractionCoordinator",
    "get_auto_extract_coordinator",
    "reset_auto_extract_coordinator",
]
