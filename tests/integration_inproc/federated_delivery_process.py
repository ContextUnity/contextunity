#!/usr/bin/env python3
"""Isolated child process for the federated-delivery reconnect proof."""

from __future__ import annotations

import json
import queue
import sys
import threading
from collections.abc import Iterator, Mapping
from concurrent.futures import ThreadPoolExecutor
from uuid import UUID

import grpc
from contextunity.core import ContextUnit, contextunit_pb2
from contextunity.core.sdk.payload import wire_payload_from_field
from contextunity.core.sdk.streaming import StreamLoopControl, run_stream_loop
from contextunity.core.sdk.streaming.bidi import FederatedToolCallContext
from contextunity.core.sdk.streaming.delivery import (
    DeliveryRequest,
    DeliveryStatusRequest,
    ExecutorReady,
    FinalDeliveryReceipt,
    parse_delivery_message,
)
from contextunity.core.sdk.types import ToolHandler
from contextunity.core.signing.hmac import HmacBackend
from contextunity.core.types import ContextUnitPayload, JsonDict, is_json_dict
from google.protobuf.json_format import MessageToDict

_DEADLINE_SECONDS = 5.0


def _context_payload(payload: Mapping[str, object]) -> ContextUnitPayload:
    return {key: value for key, value in payload.items()}


class DeliveryRouter:
    """Public gRPC test seam that delivers one command per executor session."""

    def __init__(self) -> None:
        self.commands: queue.Queue[JsonDict | None] = queue.Queue()
        self.receipts: queue.Queue[FinalDeliveryReceipt] = queue.Queue()
        self.executor_ids: queue.Queue[UUID] = queue.Queue()

    def submit(self, command: JsonDict) -> None:
        self.commands.put(command)

    def ToolExecutorStream(
        self,
        request_iterator: Iterator[contextunit_pb2.ContextUnit],
        context: grpc.ServicerContext,
    ) -> Iterator[contextunit_pb2.ContextUnit]:
        _ = context
        requests = iter(request_iterator)
        ready_wire = next(requests)
        ready_payload = wire_payload_from_field(ready_wire.payload)
        ready_message = parse_delivery_message(ready_payload)
        if not isinstance(ready_message, ExecutorReady):
            raise AssertionError("executor stream must begin with ExecutorReady")
        self.executor_ids.put(ready_message.executor_instance_id)
        command = self.commands.get()
        if command is None:
            return
        yield ContextUnit(payload=_context_payload(command)).to_protobuf(contextunit_pb2)
        for wire in requests:
            payload = wire_payload_from_field(wire.payload)
            message = parse_delivery_message(payload)
            if isinstance(message, FinalDeliveryReceipt):
                self.receipts.put(message)
                return


def main() -> None:
    """Run the public executor stream loop against a local typed gRPC seam."""
    router = DeliveryRouter()
    server = grpc.server(ThreadPoolExecutor(max_workers=1))
    grpc_handler = grpc.stream_stream_rpc_method_handler(
        router.ToolExecutorStream,
        request_deserializer=contextunit_pb2.ContextUnit.FromString,
        response_serializer=contextunit_pb2.ContextUnit.SerializeToString,
    )
    service = grpc.method_handlers_generic_handler(
        "contextunity.router.RouterService",
        {"ToolExecutorStream": grpc_handler},
    )
    server.add_generic_rpc_handlers((service,))
    port = server.add_insecure_port("127.0.0.1:0")
    if port == 0:
        raise AssertionError("child router test seam did not bind a port")
    server.start()
    effects = 0
    control = StreamLoopControl()

    def handler(
        tool_name: str,
        args: ContextUnitPayload,
        auth_ctx: FederatedToolCallContext,
    ) -> ContextUnitPayload:
        nonlocal effects
        _ = tool_name, args, auth_ctx
        effects += 1
        return {"status": "stored"}

    tool_handler: ToolHandler = handler
    stream = threading.Thread(
        target=run_stream_loop,
        args=(f"127.0.0.1:{port}", "project-1", ["write"], tool_handler),
        kwargs={
            "allowed_tenants": ("tenant-1",),
            "backend": HmacBackend("project-1", "test-stream-secret"),
            "max_cache_entries": 16,
            "control": control,
        },
        daemon=True,
    )
    stream_started = False
    try:
        stream.start()
        stream_started = True
        executor_id = router.executor_ids.get(timeout=_DEADLINE_SECONDS)
        print(json.dumps({"executor_id": str(executor_id)}), flush=True)
        for line in sys.stdin:
            command: object = json.loads(line)
            if command is None:
                return
            if not is_json_dict(command):
                raise AssertionError(f"unexpected command: {type(command).__name__}")
            message = parse_delivery_message(command)
            if not isinstance(message, (DeliveryRequest, DeliveryStatusRequest)):
                raise AssertionError(f"unexpected message: {type(message).__name__}")
            router.submit(command)
            receipt = router.receipts.get(timeout=_DEADLINE_SECONDS)
            wire = ContextUnit(payload=_context_payload(receipt.to_payload())).to_protobuf(contextunit_pb2)
            print(
                json.dumps({"effects": effects, "messages": [MessageToDict(wire.payload)]}),
                flush=True,
            )
    finally:
        control.cancel()
        router.commands.put(None)
        try:
            if stream_started:
                stream.join(timeout=_DEADLINE_SECONDS)
                if stream.is_alive():
                    raise AssertionError("executor stream did not stop before deadline")
        finally:
            stopped = server.stop(0)
            if not stopped.wait(timeout=_DEADLINE_SECONDS):
                raise AssertionError("child router server did not stop before deadline")


if __name__ == "__main__":
    main()
