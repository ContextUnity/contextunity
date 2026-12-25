"""Unauthenticated ToolExecutorStream rejection over the generated gRPC service."""

from __future__ import annotations

import grpc
import pytest
from contextunity.core import (
    router_pb2_grpc,
)
from contextunity.router.service.dispatcher_service import DispatcherService
from contextunity.router.service.stream_executors import StreamExecutorManager

from services.router.tests.unit.stream_iterator_test_support import _AsyncIterator
from tests.integration_inproc.loopback import open_channel, serve_loopback

pytestmark = [pytest.mark.integration, pytest.mark.inproc]


@pytest.mark.asyncio
@pytest.mark.inproc
async def test_tool_executor_stream_aborts_unauthenticated_over_generated_grpc_service(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    # The rejected call leaves its stream tracked (DEF-011); keep it out of the global manager.
    manager = StreamExecutorManager()
    monkeypatch.setattr("contextunity.router.service.mixins.stream.get_stream_executor_manager", lambda: manager)
    async with serve_loopback(
        lambda server: router_pb2_grpc.add_RouterServiceServicer_to_server(DispatcherService(), server)
    ) as address:
        assert not address.endswith(":0")
        async with open_channel(address) as channel:
            stream = router_pb2_grpc.RouterServiceStub(channel).ToolExecutorStream(_AsyncIterator([]))
            with pytest.raises(grpc.aio.AioRpcError) as raised:
                async for _response in stream:
                    raise AssertionError("unauthenticated stream yielded a response")
            assert raised.value.code() is grpc.StatusCode.UNAUTHENTICATED
