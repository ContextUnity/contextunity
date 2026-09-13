"""Private shared gRPC transport for Brain clients."""

from __future__ import annotations

from typing import TYPE_CHECKING

from contextunity.core.brain_pb2_grpc import BrainServiceStub

if TYPE_CHECKING:
    import grpc.aio
    from contextunity.core.brain_pb2_grpc import BrainServiceAsyncStub


class BrainGrpcTransport:
    """Own one resolved Brain target, channel, and generated async stub."""

    target: str
    channel: grpc.aio.Channel
    stub: BrainServiceAsyncStub

    def __init__(self, target: str) -> None:
        """Create one shared Brain transport for an already resolved target."""
        from contextunity.core.grpc_utils import create_channel

        self.target = target
        self.channel = create_channel(target)
        self.stub = BrainServiceStub(self.channel)
        self._closed = False

    async def close(self) -> None:
        """Close the owned channel at most once."""
        if self._closed:
            return
        self._closed = True
        await self.channel.close()
