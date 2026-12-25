"""Typed external-boundary doubles for Router Shield-check component tests."""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass, field

import grpc.aio
from contextunity.core import contextunit_pb2
from contextunity.core.grpc_utils import create_channel as _production_create_channel
from contextunity.core.sdk import ContextUnit

from contextunity.router.core.config.main import RouterConfig


class UnavailableShieldClient:
    """Fail construction at the generated-client boundary."""

    def __init__(self, channel: grpc.aio.Channel) -> None:
        _ = channel
        raise RuntimeError("Shield transport unavailable")


@dataclass
class ShieldChannelRecorder:
    """Record channels built by Core ``create_channel`` without starting a server."""

    targets: list[str] = field(default_factory=list)
    channels: list[grpc.aio.Channel] = field(default_factory=list)

    def create_channel(
        self,
        target: str,
        config: RouterConfig | None = None,
        *,
        tls_server_name_override: str | None = None,
    ) -> grpc.aio.Channel:
        self.targets.append(target)
        channel = _production_create_channel(
            target, config, tls_server_name_override=tls_server_name_override
        )
        self.channels.append(channel)
        return channel

    async def close(self) -> None:
        for channel in self.channels:
            await channel.close()

    def target_for(self, channel: grpc.aio.Channel) -> str:
        for target, known_channel in zip(self.targets, self.channels, strict=True):
            if channel is known_channel:
                return target
        raise AssertionError("Scan used an unrecorded Shield channel")


class SuccessfulShieldClient:
    """Generated-client shaped double that returns a typed clean response."""

    def __init__(
        self,
        channel: grpc.aio.Channel,
        *,
        target_for: Callable[[grpc.aio.Channel], str],
        scan_targets: list[str],
    ) -> None:
        self._channel = channel
        self._target_for = target_for
        self._scan_targets = scan_targets

    async def Scan(self, *_args: object, **_kwargs: object) -> contextunit_pb2.ContextUnit:
        self._scan_targets.append(self._target_for(self._channel))
        return ContextUnit(payload={"blocked": False}).to_protobuf(contextunit_pb2)
