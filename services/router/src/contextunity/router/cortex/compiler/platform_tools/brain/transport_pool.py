"""Router-owned lifecycle for shared Brain gRPC transports."""

from __future__ import annotations

import asyncio
import hashlib
from collections.abc import AsyncGenerator
from contextlib import asynccontextmanager
from dataclasses import dataclass
from pathlib import Path
from typing import Literal

from contextunity.core import ContextToken
from contextunity.core.config import SharedConfig
from contextunity.core.discovery import resolve_service_endpoint
from contextunity.core.sdk.clients.brain.transport import BrainGrpcTransport

from .client import BrainClientProtocol, get_brain_client_from_transport

_DEFAULT_BRAIN_HOST = "localhost:50051"
_PoolState = Literal["OPEN", "CLOSING", "CLOSED"]


@dataclass(frozen=True)
class BrainChannelIdentity:
    """TLS inputs that determine the client channel credentials at startup."""

    tls_enabled: bool
    ca_cert_fingerprint: str | None
    client_cert_fingerprint: str | None
    client_key_fingerprint: str | None


@dataclass(frozen=True)
class BrainTransportKey:
    """Identity of one shareable resolved Brain channel and TLS context."""

    target: str
    channel: BrainChannelIdentity


def _channel_identity(config: SharedConfig) -> BrainChannelIdentity:
    """Return the TLS identity used by ``create_channel`` for this config."""
    if not config.tls_enabled:
        return BrainChannelIdentity(
            tls_enabled=False,
            ca_cert_fingerprint=None,
            client_cert_fingerprint=None,
            client_key_fingerprint=None,
        )

    def fingerprint(path: str | None) -> str | None:
        if path is None:
            return None
        return hashlib.sha256(Path(path).read_bytes()).hexdigest()

    return BrainChannelIdentity(
        tls_enabled=True,
        ca_cert_fingerprint=fingerprint(config.tls_ca_cert),
        client_cert_fingerprint=fingerprint(config.tls_client_cert),
        client_key_fingerprint=fingerprint(config.tls_client_key),
    )


class BrainTransportPool:
    """Share target-specific Brain transports while binding each client per read."""

    def __init__(
        self,
        *,
        channel_config: SharedConfig,
        configured_brain_host: str,
        resolved_brain_host: str,
    ) -> None:
        """Capture the process startup endpoint and effective client TLS identity."""
        self._configured_brain_host = (
            configured_brain_host
            if configured_brain_host and configured_brain_host != _DEFAULT_BRAIN_HOST
            else None
        )
        self._resolved_brain_host = resolved_brain_host or _DEFAULT_BRAIN_HOST
        self._channel_identity = _channel_identity(channel_config)
        self._transports: dict[BrainTransportKey, BrainGrpcTransport] = {}
        self._lock = asyncio.Lock()
        self._close_lock = asyncio.Lock()
        self._active_leases = 0
        self._leases_drained = asyncio.Event()
        self._leases_drained.set()
        self._state: _PoolState = "OPEN"

    def _resolve_target(self, tenant_id: str) -> str:
        """Resolve the tenant-specific Brain endpoint before choosing a pool key."""
        if self._configured_brain_host is not None:
            return self._configured_brain_host
        target = resolve_service_endpoint(
            "brain",
            configured_host="",
            default_host=self._resolved_brain_host,
            tenant_id=tenant_id,
        )
        if not target:
            raise RuntimeError("Brain endpoint resolution returned an empty target")
        return target

    def _is_closing(self) -> bool:
        """Return whether shutdown has fenced new and active leases."""
        return self._state == "CLOSING"

    @asynccontextmanager
    async def acquire(
        self,
        tenant_id: str,
        access_token: ContextToken,
    ) -> AsyncGenerator[BrainClientProtocol, None]:
        """Lease a fresh tenant/token-bound client over a shared transport."""
        async with self._lock:
            if self._state != "OPEN":
                raise RuntimeError(f"Brain transport pool is {self._state.lower()}")

        target = self._resolve_target(tenant_id)
        key = BrainTransportKey(target=target, channel=self._channel_identity)
        async with self._lock:
            if self._state != "OPEN":
                raise RuntimeError(f"Brain transport pool is {self._state.lower()}")
            transport = self._transports.get(key)
            if transport is None:
                # Construction is synchronous and happens under the lock: concurrent
                # cache misses create one channel, while exceptions leave no entry.
                transport = BrainGrpcTransport(target)
                self._transports[key] = transport
            client = get_brain_client_from_transport(tenant_id, access_token, transport)
            self._active_leases += 1
            self._leases_drained.clear()

        try:
            yield client
        finally:
            async with self._lock:
                self._active_leases -= 1
                if self._is_closing() and self._active_leases == 0:
                    self._leases_drained.set()

    async def begin_shutdown(self) -> None:
        """Reject new client leases while existing Router work drains."""
        async with self._lock:
            if self._state == "OPEN":
                self._state = "CLOSING"
            if self._active_leases == 0:
                self._leases_drained.set()

    async def close(self) -> None:
        """Wait for active leases, then close each pool-owned transport once."""
        await self.begin_shutdown()
        await self._leases_drained.wait()
        async with self._close_lock:
            if self._state == "CLOSED":
                return
            async with self._lock:
                transports = tuple(self._transports.values())
                self._transports.clear()
            try:
                results = await asyncio.gather(
                    *(transport.close() for transport in transports),
                    return_exceptions=True,
                )
            finally:
                async with self._lock:
                    self._state = "CLOSED"
            errors = [result for result in results if isinstance(result, Exception)]
            if errors:
                raise ExceptionGroup("Failed to close Brain transports", errors)


_brain_transport_pool: BrainTransportPool | None = None


def install_brain_transport_pool(pool: BrainTransportPool) -> None:
    """Publish the Router process's startup-snapshot Brain transport pool."""
    global _brain_transport_pool
    _brain_transport_pool = pool


def get_brain_transport_pool() -> BrainTransportPool | None:
    """Return the installed process pool, or ``None`` before server startup."""
    return _brain_transport_pool
