"""Reconciled operator reader: registry identity, transport health, then snapshot."""

from __future__ import annotations

import asyncio
import ipaddress
import math
import socket
import time
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass
from functools import partial
from typing import Literal, Protocol, runtime_checkable
from urllib.parse import urlsplit

import grpc
import httpx
from contextunity.core.config import SharedConfig
from contextunity.core.discovery import ServiceInfo, discover_services
from contextunity.core.exceptions import ContextUnityError
from contextunity.core.grpc_utils import create_channel
from contextunity.core.logging import get_contextunit_logger
from contextunity.core.parsing import json_loads
from grpc_health.v1 import health_pb2, health_pb2_grpc
from pydantic import BaseModel, ConfigDict, Field, TypeAdapter, ValidationError

from .config import ResolvedServiceDegradationConfig, resolve_service_degradation_config
from .models import (
    ServiceHealthTarget,
    ServiceHealthView,
    ServiceLivenessState,
    ServiceName,
    ServiceRuntimeIdentity,
)
from .redis import SnapshotReadResult, create_redis_degradation_store

logger = get_contextunit_logger(__name__)


_SERVICE_NAME_ADAPTER: TypeAdapter[ServiceName] = TypeAdapter(ServiceName)
ServiceHealthReaderTimeoutPhase = Literal["read", "dns", "discovery", "probe"]


class ServiceHealthReaderTimeouts(BaseModel):
    """Validated deadlines for one service-health reader instance."""

    model_config = ConfigDict(allow_inf_nan=False, extra="forbid", frozen=True, validate_default=True)

    read_seconds: float = Field(default=5.0, gt=0.0, le=60.0)
    dns_seconds: float = Field(default=1.0, gt=0.0, le=30.0)
    discovery_seconds: float = Field(default=2.0, gt=0.0, le=30.0)
    probe_seconds: float = Field(default=1.0, gt=0.0, le=30.0)


class ServiceHealthReaderTimeoutError(ContextUnityError):
    """A bounded reader operation exceeded its configured deadline."""

    code = "DEADLINE_EXCEEDED"

    def __init__(self, phase: ServiceHealthReaderTimeoutPhase, timeout_seconds: float) -> None:
        if not math.isfinite(timeout_seconds) or timeout_seconds <= 0:
            raise ValueError("timeout_seconds must be finite and positive")
        self.phase = phase
        self.timeout_seconds = timeout_seconds
        super().__init__(message=f"Service-health {phase} timed out", phase=phase, timeout_seconds=timeout_seconds)


def _log_timeout(error: ServiceHealthReaderTimeoutError) -> None:
    """Emit only the safe, typed timeout diagnostic."""
    logger.warning(
        "Service-health timeout: code=%s phase=%s timeout_seconds=%s", error.code, error.phase, error.timeout_seconds
    )


@dataclass(frozen=True, slots=True)
class _ResolvedEndpoint:
    host: str
    port: int
    address: str

    @property
    def grpc_target(self) -> str:
        return f"[{self.address}]:{self.port}" if ":" in self.address else f"{self.address}:{self.port}"


_RESOLVER_EXECUTOR = ThreadPoolExecutor(max_workers=4, thread_name_prefix="service-health-dns")


async def _resolve_safe_endpoint(endpoint: str, *, timeout_seconds: float) -> tuple[_ResolvedEndpoint, ...]:
    """Resolve ``host:port`` to every address, rejecting the endpoint if any is outside the private network."""
    if "://" in endpoint or "/" in endpoint or "@" in endpoint:
        raise ValueError("service endpoint must be host:port only")
    try:
        parsed = urlsplit(f"//{endpoint}")
        host = parsed.hostname
        port = parsed.port
    except ValueError as exc:
        raise ValueError("service endpoint has an invalid port") from exc
    if parsed.query or parsed.fragment or parsed.path:
        raise ValueError("service endpoint cannot contain path, query, or fragment")
    if not host or port is None or not 1 <= port <= 65_535:
        raise ValueError("service endpoint requires a bounded host and port")
    loop = asyncio.get_running_loop()
    try:
        infos = await asyncio.wait_for(
            loop.run_in_executor(
                _RESOLVER_EXECUTOR,
                partial(socket.getaddrinfo, host, port, type=socket.SOCK_STREAM),
            ),
            timeout=timeout_seconds,
        )
    except asyncio.TimeoutError as exc:
        raise ServiceHealthReaderTimeoutError("dns", timeout_seconds) from exc
    if not infos:
        raise ValueError("service endpoint did not resolve")
    addresses: list[str] = []
    for info in infos:
        sockaddr = info[4]
        address_text = str(sockaddr[0]).split("%", maxsplit=1)[0]
        address = ipaddress.ip_address(address_text)
        # Loopback is checked first: ``::1`` also lies in the IPv6 reserved block.
        if not address.is_loopback and (
            address.is_global
            or address.is_multicast
            or address.is_unspecified
            or address.is_reserved
            or address.is_link_local
            or not address.is_private
        ):
            raise ValueError("service endpoint resolves outside the private service network")
        if address_text not in addresses:
            addresses.append(address_text)
    return tuple(_ResolvedEndpoint(host=host, port=port, address=address) for address in addresses)


@runtime_checkable
class _HealthStub(Protocol):
    async def Check(
        self,
        request: health_pb2.HealthCheckRequest,
        *,
        timeout: float,
    ) -> health_pb2.HealthCheckResponse: ...


class _SnapshotStore(Protocol):
    async def read_snapshot(self, identity: ServiceRuntimeIdentity) -> object: ...

    async def close(self) -> None: ...


_MAX_CONCURRENT_PROBES = 16


class ServiceHealthReader:
    """Build bounded views without allowing degradation to govern liveness."""

    def __init__(self, config: SharedConfig, *, timeouts: ServiceHealthReaderTimeouts | None = None) -> None:
        self._config = config
        self._timeouts = timeouts or ServiceHealthReaderTimeouts()
        self._previous_active: dict[tuple[str, str, str], float] = {}
        self._store: _SnapshotStore | None = None
        self._store_lock = asyncio.Lock()

    async def read(self) -> tuple[ServiceHealthView, ...]:
        config = self._config
        redis_config = config.redis
        if not redis_config.enabled or not redis_config.url:
            return ()
        try:
            rows = sorted(
                await asyncio.wait_for(
                    asyncio.to_thread(
                        discover_services,
                        redis_url=redis_config.url,
                        max_results=128,
                    ),
                    timeout=self._timeouts.discovery_seconds,
                ),
                key=lambda row: (row.service, row.instance),
            )
        except asyncio.TimeoutError:
            _log_timeout(ServiceHealthReaderTimeoutError("discovery", self._timeouts.discovery_seconds))
            return ()
        except Exception as exc:
            logger.warning("Service-health discovery unavailable: %s", type(exc).__name__)
            return ()
        projection = resolve_service_degradation_config(config)
        environment = (
            projection.environment if projection is not None else ("local" if config.local_mode else "default")
        )
        history_ttl_seconds = projection.snapshot_ttl_seconds if projection is not None else 300
        now = time.monotonic()
        self._previous_active = {
            key: observed_at
            for key, observed_at in self._previous_active.items()
            if now - observed_at <= history_ttl_seconds
        }
        valid_rows: list[tuple[ServiceInfo, ServiceRuntimeIdentity, tuple[str, str, str]]] = []
        for row in rows:
            if row.runtime_id is None or row.health_target is None:
                continue
            if row.service not in {"brain", "forge", "router", "shield", "worker"}:
                continue
            try:
                identity = ServiceRuntimeIdentity(
                    environment=environment,
                    service=_SERVICE_NAME_ADAPTER.validate_python(row.service),
                    instance=row.instance,
                    runtime_id=row.runtime_id,
                    target=row.health_target,
                )
            except (ValidationError, ValueError) as exc:
                logger.warning("Ignoring invalid service-health registry row: %s", type(exc).__name__)
                continue
            valid_rows.append((row, identity, (row.service, row.instance, str(row.runtime_id))))
        if not valid_rows:
            return ()
        store = await self._get_store(projection) if projection is not None else None
        semaphore = asyncio.Semaphore(_MAX_CONCURRENT_PROBES)
        store_failed = [False]
        tasks = [
            asyncio.create_task(self._read_row(row, identity, key, store, semaphore, store_failed))
            for row, identity, key in valid_rows
        ]
        done, pending = await asyncio.wait(tasks, timeout=self._timeouts.read_seconds)
        for task in pending:
            task.cancel()
        if pending:
            await asyncio.gather(*pending, return_exceptions=True)
            logger.warning("Service-health read timed out for %d peer(s)", len(pending))
            _log_timeout(ServiceHealthReaderTimeoutError("read", self._timeouts.read_seconds))
        views = [task.result() for task in done if not task.cancelled()]
        if store is not None and store_failed[0]:
            await self._discard_store(store)
        return tuple(
            sorted(
                views,
                key=lambda view: (
                    view.identity.service if view.identity is not None else "",
                    view.identity.instance if view.identity is not None else "",
                ),
            )
        )

    async def aclose(self) -> None:
        """Close the reader-owned degradation store exactly once."""
        async with self._store_lock:
            store = self._store
            self._store = None
        if store is not None:
            try:
                await store.close()
            except Exception as exc:
                logger.warning("Service degradation store cleanup failed: %s", type(exc).__name__)

    async def _get_store(self, projection: ResolvedServiceDegradationConfig) -> _SnapshotStore | None:
        async with self._store_lock:
            if self._store is not None:
                return self._store
            try:
                self._store = await create_redis_degradation_store(projection)
            except Exception as exc:
                logger.warning("Service degradation store unavailable: %s", type(exc).__name__)
            return self._store

    async def _discard_store(self, store: _SnapshotStore) -> None:
        async with self._store_lock:
            if self._store is not store:
                return
            self._store = None
        try:
            await store.close()
        except Exception as exc:
            logger.warning("Service degradation store cleanup failed: %s", type(exc).__name__)

    async def _read_row(
        self,
        row: ServiceInfo,
        identity: ServiceRuntimeIdentity,
        previous_key: tuple[str, str, str],
        store: _SnapshotStore | None,
        semaphore: asyncio.Semaphore,
        store_failed: list[bool],
    ) -> ServiceHealthView:
        async with semaphore:
            liveness = await self.probe_endpoint(row.endpoint, identity.target)
            degradation = "unknown"
            signals = ()
            if store is not None:
                try:
                    result = await store.read_snapshot(identity)
                except Exception as exc:
                    logger.warning("Service degradation read unavailable: %s", type(exc).__name__)
                    store_failed[0] = True
                    result = SnapshotReadResult.invalid()
                if not isinstance(result, SnapshotReadResult):
                    logger.warning("Service degradation store returned an invalid result")
                    result = SnapshotReadResult.invalid()
                if result.state == "valid" and result.snapshot is not None:
                    if result.snapshot.signals:
                        degradation = "active"
                        signals = result.snapshot.signals
                        self._previous_active[previous_key] = time.monotonic()
                    elif previous_key in self._previous_active:
                        degradation = "recovered"
                        del self._previous_active[previous_key]
            return ServiceHealthView(
                identity=identity,
                liveness=liveness,
                degradation=degradation,
                signals=signals,
            )

    async def probe_endpoint(self, endpoint: str, target: ServiceHealthTarget) -> ServiceLivenessState:
        """Probe one ``host:port`` through its closed health target without registry identity.

        The endpoint must resolve only to private or loopback addresses. Each
        resolved address is tried in resolver order until one answers. Returns
        ``unavailable`` when the endpoint is rejected, unresolvable, or the
        probe fails unexpectedly; this method does not raise.
        """
        try:
            candidates = await _resolve_safe_endpoint(endpoint, timeout_seconds=self._timeouts.dns_seconds)
            liveness: ServiceLivenessState = "unreachable"
            for candidate in candidates:
                liveness = await self._probe_address(candidate, target)
                if liveness != "unreachable":
                    break
            return liveness
        except ServiceHealthReaderTimeoutError as exc:
            _log_timeout(exc)
            return "unavailable"
        except Exception as exc:
            logger.warning("Service-health probe unavailable: %s", type(exc).__name__)
            return "unavailable"

    async def _probe_address(self, endpoint: _ResolvedEndpoint, target: ServiceHealthTarget) -> ServiceLivenessState:
        if target.transport == "grpc":
            channel = None
            try:
                channel = create_channel(
                    endpoint.grpc_target,
                    config=self._config,
                    tls_server_name_override=endpoint.host,
                )
                stub_candidate: object = health_pb2_grpc.HealthStub(channel)
                if not isinstance(stub_candidate, _HealthStub):
                    raise TypeError("official gRPC health stub does not satisfy Check contract")
                response = await stub_candidate.Check(
                    health_pb2.HealthCheckRequest(service=target.health_service),
                    timeout=self._timeouts.probe_seconds,
                )
                return "serving" if response.status == health_pb2.HealthCheckResponse.SERVING else "not_serving"
            except grpc.RpcError as exc:
                if exc.code() == grpc.StatusCode.DEADLINE_EXCEEDED:
                    _log_timeout(ServiceHealthReaderTimeoutError("probe", self._timeouts.probe_seconds))
                return "unreachable"
            except Exception as exc:
                logger.warning("Service-health gRPC probe unavailable: %s", type(exc).__name__)
                return "unavailable"
            finally:
                if channel is not None:
                    try:
                        await channel.close()
                    except Exception as exc:
                        logger.warning("Service-health gRPC channel cleanup failed: %s", type(exc).__name__)
        try:
            return await self._probe_http(endpoint, target.health_path, self._timeouts.probe_seconds)
        except ServiceHealthReaderTimeoutError as exc:
            _log_timeout(exc)
            return "unreachable"

    @staticmethod
    async def _probe_http(
        endpoint: _ResolvedEndpoint, path: str | None, timeout_seconds: float
    ) -> ServiceLivenessState:
        host = f"[{endpoint.host}]" if ":" in endpoint.host else endpoint.host
        address = f"[{endpoint.address}]" if ":" in endpoint.address else endpoint.address
        url = f"http://{address}:{endpoint.port}{path or '/healthz'}"
        try:
            async with httpx.AsyncClient(
                timeout=httpx.Timeout(timeout_seconds), trust_env=False, follow_redirects=False
            ) as client:
                async with client.stream("GET", url, headers={"Host": f"{host}:{endpoint.port}"}) as response:
                    if response.status_code != 200:
                        return "not_serving"
                    body = bytearray()
                    async for chunk in response.aiter_raw(chunk_size=1_025):
                        body.extend(chunk)
                        if len(body) > 1_024:
                            return "not_serving"
            payload = json_loads(bytes(body))
            return "serving" if payload == {"status": "ok"} else "not_serving"
        except httpx.TimeoutException as exc:
            raise ServiceHealthReaderTimeoutError("probe", timeout_seconds) from exc
        except httpx.HTTPError:
            return "unreachable"


__all__ = [
    "ServiceHealthReader",
    "ServiceHealthReaderTimeoutError",
    "ServiceHealthReaderTimeoutPhase",
    "ServiceHealthReaderTimeouts",
]
