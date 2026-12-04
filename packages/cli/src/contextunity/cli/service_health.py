"""Service-health source shared by ``contextunity status`` and the TUI health panel.

Registry rows come from Core ``ServiceHealthReader.read``. A local stack without
a configured registry has no registered runtime identity, so its configured
endpoints are probed directly and reported as ``LocalServiceProbe`` rows.
"""

from __future__ import annotations

import asyncio
from typing import ClassVar, Literal, Protocol

from contextunity.cli.config import CliConfig
from contextunity.cli.local.env import is_forge_available, redact_endpoint_for_display
from contextunity.core.service_health.models import (
    GRPC_HEALTH_SERVICE_NAMES,
    ServiceHealthTarget,
    ServiceHealthView,
    ServiceLivenessState,
    ServiceName,
)
from pydantic import BaseModel, ConfigDict


class LocalServiceProbe(BaseModel):
    """Transport liveness of one configured local endpoint that has no registry identity.

    Degradation is published only through the registry, so it is always
    ``unknown`` for a direct probe.
    """

    model_config: ClassVar[ConfigDict] = ConfigDict(extra="forbid", frozen=True)

    source: Literal["local_direct_probe"] = "local_direct_probe"
    service: ServiceName
    endpoint: str  # redacted for display; never the raw configured value
    liveness: ServiceLivenessState
    degradation: Literal["unknown"] = "unknown"


HealthRow = ServiceHealthView | LocalServiceProbe
HEALTH_UNAVAILABLE_MESSAGE = "Service health unavailable: no typed live registry rows."


class HealthReader(Protocol):
    """Reader subset consumed by the CLI health surfaces."""

    async def read(self) -> tuple[ServiceHealthView, ...]: ...

    async def probe_endpoint(self, endpoint: str, target: ServiceHealthTarget) -> ServiceLivenessState: ...

    async def aclose(self) -> None: ...


def _local_stack_targets(config: CliConfig) -> list[tuple[ServiceName, str, ServiceHealthTarget]]:
    """Return the endpoints the CLI itself uses for the local stack, with their closed health targets."""
    grpc_endpoints: tuple[tuple[ServiceName, str], ...] = (
        ("brain", config.brain_url),
        ("router", config.router_url),
        ("worker", config.worker_url),
    )
    targets: list[tuple[ServiceName, str, ServiceHealthTarget]] = [
        (service, endpoint, ServiceHealthTarget(transport="grpc", health_service=GRPC_HEALTH_SERVICE_NAMES[service]))
        for service, endpoint in grpc_endpoints
    ]
    if is_forge_available():
        targets.append(
            (
                "forge",
                f"127.0.0.1:{config.forge.http_port}",
                ServiceHealthTarget(transport="http", health_path="/healthz"),
            )
        )
    return targets


async def read_service_health(reader: HealthReader, config: CliConfig) -> tuple[HealthRow, ...]:
    """Return registry views, or direct probes of the local stack when no registry is configured.

    An empty result means health cannot be determined: the registry has no
    typed live rows, or no registry is configured for a non-local target.
    """
    if config.redis.enabled and config.redis.url:
        return await reader.read()
    if config.cli.default_target != "local":
        return ()
    targets = _local_stack_targets(config)
    states = await asyncio.gather(*(reader.probe_endpoint(endpoint, target) for _, endpoint, target in targets))
    return tuple(
        LocalServiceProbe(service=service, endpoint=redact_endpoint_for_display(endpoint), liveness=liveness)
        for (service, endpoint, _), liveness in zip(targets, states, strict=True)
    )


def health_is_determined_and_serving(rows: tuple[HealthRow, ...]) -> bool:
    """Return whether rows exist and every directly probed local service is serving."""
    return bool(rows) and all(row.liveness == "serving" for row in rows if isinstance(row, LocalServiceProbe))


def describe_health_row(row: HealthRow) -> str:
    """Render one row as plain text with liveness and degradation kept distinct."""
    if isinstance(row, LocalServiceProbe):
        return (
            f"{row.service} {row.endpoint}: liveness={row.liveness} "
            f"degradation={row.degradation} (direct probe, registry not configured)"
        )
    identity = row.identity
    name = f"{identity.service}/{identity.instance}" if identity is not None else "unidentified"
    return f"{name}: liveness={row.liveness} degradation={row.degradation}"


__all__ = [
    "HEALTH_UNAVAILABLE_MESSAGE",
    "HealthReader",
    "HealthRow",
    "LocalServiceProbe",
    "describe_health_row",
    "health_is_determined_and_serving",
    "read_service_health",
]
